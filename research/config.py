"""Configuration: reads settings from environment variables and the .env file."""

import os
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path

from dotenv import load_dotenv

from research.errors import ConfigError

PROJECT_ROOT = Path(__file__).resolve().parent.parent
LOG_LEVELS = ("DEBUG", "INFO", "WARNING", "ERROR")


@dataclass(frozen=True)
class ModelPrice:
    """Price in dollars per million tokens."""

    input: float
    output: float


# Checked on 23 December 2026: https://platform.claude.com/docs/en/about-claude/pricing
MODEL_PRICES = {
    "claude-haiku-5-5": ModelPrice(0.10, 0.50),
    "claude-sonnet-5-6": ModelPrice(2.00, 10.00),
    "claude-opus-5-6": ModelPrice(4.00, 20.00),
}

# Haiku 5.5 requests longer than 100,000 tokens cost more.
HAIKU_LONG_PROMPT_TOKENS = 100_000
HAIKU_LONG_PROMPT_PRICE = ModelPrice(0.50, 2.50)


@dataclass(frozen=True)
class Settings:
    """All settings in one place. `frozen` forbids changing them on the go."""

    # repr=False: the key will not reach a log or the screen even if Settings is printed.
    anthropic_api_key: str = field(default="", repr=False)
    tavily_api_key: str = field(default="", repr=False)
    analysis_model: str = "claude-sonnet-5-6"
    extraction_model: str = "claude-haiku-5-5"
    max_cost_usd: float = 0.50
    search_cache_days: int = 7
    log_level: str = "INFO"

    def missing_keys(self) -> list[str]:
        """Names of missing keys (the values themselves are not revealed)."""
        keys = {
            "ANTHROPIC_API_KEY": self.anthropic_api_key,
            "TAVILY_API_KEY": self.tavily_api_key,
        }
        return [name for name, value in keys.items() if not value]


def load_settings(env: Mapping[str, str] | None = None) -> Settings:
    """Collect and validate the settings.

    Tests pass their own `env` dictionary so as not to depend on the real .env.
    Missing keys are not an error here: the interface must open and explain what is missing.
    A key is required only when a client is created.
    """
    if env is None:
        # Variables already set in the system take priority over .env.
        load_dotenv(PROJECT_ROOT / ".env")
        env = os.environ

    def read(name: str, default: str = "") -> str:
        # An empty line in .env means "use the default".
        return env.get(name, "").strip() or default

    settings = Settings(
        anthropic_api_key=read("ANTHROPIC_API_KEY"),
        tavily_api_key=read("TAVILY_API_KEY"),
        analysis_model=read("ANALYSIS_MODEL", Settings.analysis_model),
        extraction_model=read("EXTRACTION_MODEL", Settings.extraction_model),
        max_cost_usd=_parse_cost(read("MAX_COST_USD", str(Settings.max_cost_usd))),
        search_cache_days=_parse_days(
            read("SEARCH_CACHE_DAYS", str(Settings.search_cache_days))
        ),
        log_level=read("LOG_LEVEL", Settings.log_level).upper(),
    )

    # Without a known price the spending limit cannot be kept, so a model missing from the table is
    # rejected at once.
    for model in (settings.analysis_model, settings.extraction_model):
        if model not in MODEL_PRICES:
            known = ", ".join(MODEL_PRICES)
            raise ConfigError(f"Неизвестная модель «{model}». Доступны: {known}.")
    if settings.log_level not in LOG_LEVELS:
        raise ConfigError(f"LOG_LEVEL должен быть одним из: {', '.join(LOG_LEVELS)}.")
    return settings


def _parse_days(value: str) -> int:
    if not value.isdecimal() or int(value) > 365:
        raise ConfigError("SEARCH_CACHE_DAYS должен быть целым числом от 0 до 365.")
    return int(value)


def _parse_cost(value: str) -> float:
    try:
        cost = float(value)
    except ValueError:
        raise ConfigError("MAX_COST_USD должен быть числом, например 0.50.") from None
    # Written this way it also rejects nan: any comparison with it is false.
    if not 0 < cost <= 20:
        raise ConfigError("MAX_COST_USD должен быть больше 0 и не больше 20.")
    return cost
