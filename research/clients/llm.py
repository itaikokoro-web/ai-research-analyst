"""Work with the AI API: the only place where Claude is called."""

import logging
from dataclasses import dataclass
from threading import Event
from typing import Literal, TypeVar

import anthropic
from pydantic import BaseModel, ValidationError

from research.config import (
    HAIKU_LONG_PROMPT_PRICE,
    HAIKU_LONG_PROMPT_TOKENS,
    MODEL_PRICES,
    Settings,
)
from research.errors import BudgetExceededError, ConfigError, LLMError, StoppedError

logger = logging.getLogger(__name__)

# T means "the type that was passed in": ask for ResearchPlan, get ResearchPlan.
T = TypeVar("T", bound=BaseModel)
Effort = Literal["low", "medium", "high"]


class _BadFormatError(LLMError):
    """The answer does not fit the format: worth asking once more."""


@dataclass(frozen=True)
class LLMCall:
    """Record of one call for cost tracking."""

    step: str
    model: str
    input_tokens: int
    output_tokens: int
    cost_usd: float


def calculate_cost(model: str, input_tokens: int, output_tokens: int) -> float:
    """Price of a call in dollars. The project does not use prompt caching yet."""
    price = MODEL_PRICES[model]
    if model == "claude-haiku-5-5" and input_tokens > HAIKU_LONG_PROMPT_TOKENS:
        price = HAIKU_LONG_PROMPT_PRICE
    return (input_tokens * price.input + output_tokens * price.output) / 1_000_000


class LLMClient:
    """One client per research run: adds up the cost and watches the limit."""

    def __init__(
        self,
        settings: Settings,
        client: anthropic.Anthropic | None = None,
        stop: Event | None = None,
    ):
        # Tests need the client parameter: they pass a stub instead of the network.
        if client is None:
            if not settings.anthropic_api_key:
                raise ConfigError("Не задан ANTHROPIC_API_KEY. Добавьте его в файл .env.")
            # The SDK retries temporary failures itself (max_retries), so no loop of our own.
            client = anthropic.Anthropic(
                api_key=settings.anthropic_api_key, timeout=180, max_retries=2
            )
        self._client = client
        self._max_cost_usd = settings.max_cost_usd
        self._stop = stop or Event()
        self.calls: list[LLMCall] = []

    @property
    def total_cost_usd(self) -> float:
        return sum(call.cost_usd for call in self.calls)

    def ask(
        self,
        *,
        step: str,
        model: str,
        system: str,
        prompt: str,
        output_type: type[T],
        effort: Effort = "medium",
        max_tokens: int = 16_000,
    ) -> T:
        """Ask a question and get the answer as an `output_type` object.

        If the answer does not fit the format, we try once more. A refusal or a lack of tokens
        would happen again, so we do not pay for those twice.
        """
        request = dict(
            step=step, model=model, system=system, prompt=prompt,
            output_type=output_type, effort=effort, max_tokens=max_tokens,
        )
        try:
            return self._ask_once(**request)
        except _BadFormatError:
            logger.info("Шаг %s: повторяем запрос из-за формата ответа", step)
            return self._ask_once(**request)

    def _ask_once(
        self,
        *,
        step: str,
        model: str,
        system: str,
        prompt: str,
        output_type: type[T],
        effort: Effort,
        max_tokens: int,
    ) -> T:
        # Checked before every request: after a stop no new money is spent.
        if self._stop.is_set():
            raise StoppedError()
        # The price of a call is known only after the answer, so calls already started may slightly
        # exceed the limit. The next one will not start.
        if self.total_cost_usd >= self._max_cost_usd:
            raise BudgetExceededError(
                f"Достигнут лимит расходов на исследование: ${self._max_cost_usd:.2f}."
            )

        response = self._send(
            model=model,
            max_tokens=max_tokens,
            system=system,
            messages=[{"role": "user", "content": prompt}],
            output_config={
                "effort": effort,
                # The schema makes the model return JSON with the required fields.
                "format": {
                    "type": "json_schema",
                    "schema": anthropic.transform_schema(output_type),
                },
            },
        )

        # Record the cost first, then check the answer: an unusable answer is paid for too.
        self._record(step, model, response.usage)

        if response.stop_reason != "end_turn":
            logger.warning("Шаг %s: ответ остановлен, %s", step, response.stop_reason)
            reasons = {
                "max_tokens": "ответ не поместился в лимит токенов",
                "refusal": "модель отказалась отвечать на этот запрос",
                "schema_enforcement_failed": "ответ не соответствует формату",
            }
            reason = reasons.get(response.stop_reason, f"причина: {response.stop_reason}")
            bad_format = response.stop_reason == "schema_enforcement_failed"
            error_type = _BadFormatError if bad_format else LLMError
            raise error_type(f"Claude не дал пригодного ответа: {reason}.")

        # Besides text, an answer may contain thinking blocks: skip them.
        text = "".join(block.text for block in response.content if block.type == "text")
        try:
            return output_type.model_validate_json(text)
        except ValidationError as error:
            logger.warning("Шаг %s: ошибок формата в ответе: %d", step, error.error_count())
            raise _BadFormatError("Claude вернул данные в неожиданном формате.") from error

    def _send(self, **request) -> anthropic.types.Message:
        """Send a request and turn SDK errors into clear messages."""
        # The order matters: specific cases first, then general ones.
        try:
            response = self._client.messages.create(**request)
        except anthropic.AuthenticationError as error:
            raise LLMError("Claude API отклонил ключ. Проверьте ANTHROPIC_API_KEY.") from error
        except anthropic.RateLimitError as error:
            raise LLMError("Превышен лимит запросов Claude API. Повторите позже.") from error
        except anthropic.APIStatusError as error:
            logger.error("Claude API: код %s, %s", error.status_code, error.message)
            if "credit balance" in str(error.message).lower():
                raise LLMError(
                    "На счёте Claude API закончились деньги. Пополните его в Claude Console, "
                    "раздел Billing, и повторите исследование."
                ) from error
            raise LLMError(
                f"Claude API вернул ошибку {error.status_code}: {error.message}"
            ) from error
        except anthropic.APIConnectionError as error:  # includes timeouts
            raise LLMError("Нет связи с Claude API. Проверьте интернет.") from error
        except (anthropic.APIError, ValueError) as error:  # the answer could not be read
            logger.error("Claude API: нечитаемый ответ, %s", type(error).__name__)
            raise LLMError("Claude API прислал нечитаемый ответ. Повторите позже.") from error
        # A proxy or gateway may answer with an HTML page and code 200.
        if isinstance(response, str):
            logger.error("Claude API: вместо ответа пришёл посторонний текст")
            raise LLMError("Claude API прислал нечитаемый ответ. Повторите позже.")
        return response

    def _record(self, step: str, model: str, usage: anthropic.types.Usage) -> None:
        cost = calculate_cost(model, usage.input_tokens, usage.output_tokens)
        self.calls.append(LLMCall(step, model, usage.input_tokens, usage.output_tokens, cost))
        logger.info(
            "Claude: шаг=%s модель=%s вход=%d выход=%d цена=$%.4f",
            step, model, usage.input_tokens, usage.output_tokens, cost,
        )
