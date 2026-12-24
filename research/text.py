"""Обработка текста страниц: очистка и сравнение с цитатой."""

import re
import secrets
import unicodedata

# Ссылка или картинка в markdown. От ссылки оставляем текст, адрес не нужен.
_IMAGE = re.compile(r"!\[[^\]]*\]\([^)]*\)")
_LINK = re.compile(r"\[([^\[\]]*)\]\([^)]*\)")

_SAME_CHARS = str.maketrans(
    dict.fromkeys("“”„«»", '"') | dict.fromkeys("‘’‚`", "'") | dict.fromkeys("‐‑‒–—−", "-")
)

# Число с пробелами между тысячами (12 000) либо обычное (12,000 или 1.5).
# Цифра сразу после буквы — часть названия (HbA1c, H2), а не число.
_NUMBER = re.compile(
    r"(?<![^\W_])\d{1,3}(?:[ \u00a0\u202f]\d{3})+(?!\d)(?:[.,]\d+)?|(?<![^\W_])\d+(?:[.,]\d+)*"
)

# Числа, которые в цитатах часто пишут словами: «over five years».
_NUMBER_WORDS = {
    word: number
    for number, word in enumerate(
        "two three four five six seven eight nine ten eleven twelve".split(), 2
    )
}


def one_line(text: str) -> str:
    """Ввод пользователя одной строкой, без невидимых и управляющих символов."""
    text = " ".join(text.split())
    return " ".join(
        "".join(c for c in text if not unicodedata.category(c).startswith("C")).split()
    )


def clean_page(text: str) -> str:
    """Убрать из текста страницы картинки, адреса ссылок и невидимые символы.

    Очищенный текст читает модель, и по нему же проверяются цитаты.
    """
    text = _LINK.sub(r"\1", _IMAGE.sub("", text))
    # Категории C*: управляющие и невидимые символы. Переносы строк сохраняем.
    text = "".join(
        char for char in text if char in "\n\t" or not unicodedata.category(char).startswith("C")
    )
    text = re.sub(r"[ \t]+", " ", text)
    return re.sub(r"\s*\n\s*", "\n", text).strip()


def isolate_page(title: str, text: str) -> str:
    """Обернуть страницу в тег со случайным именем.

    Страница не сможет «закрыть» такой тег и выдать свой текст за инструкции.
    """
    tag = f"page_{secrets.token_hex(8)}"
    return f"<{tag}>\n{title}\n\n{text}\n</{tag}>"


def normalize(text: str) -> str:
    """Привести к одному виду то, что не меняет смысла: пробелы, кавычки, тире, разметку."""
    text = unicodedata.normalize("NFKC", text).translate(_SAME_CHARS)
    text = re.sub(r"[*_#|\\]", " ", text)
    return " ".join(text.split())


def contains_quote(normalized_page: str, quote: str) -> bool:
    """Есть ли цитата в тексте, уже обработанном `normalize`."""
    quote = normalize(quote).strip("\"' ")
    if not quote:
        return False
    # Цитата не может обрываться посреди слова или числа: «выросло на 15» — это не
    # «выросло на 150» и не «выросло на 15,5».
    before = r"(?<!\w)(?<!\d[.,])" if quote[0].isalnum() else ""
    after = r"(?!\w)(?![.,]\d)" if quote[-1].isalnum() else ""
    return re.search(before + re.escape(quote) + after, normalized_page) is not None


def numbers_supported(statement: str, quote: str) -> bool:
    """Все ли числа утверждения есть в цитате. Запись 12,000 и 12 000 — одно число."""
    # «[1.36,3.55]» — границы интервала без пробела, а не одно число.
    quote = re.sub(r"(?<=\d)(\.\d+),(?=\d+\.\d)", r"\1 ; ", quote)
    # Цифра в названии — «STEP-1», «COVID-19» — не показатель.
    statement = re.sub(r"(?<=[^\W\d_]-)\d+(?![\d.,]*\d|\s*%)", "", statement)
    in_quote = [_number_values(token) for token in _NUMBER.findall(quote)]
    words = re.findall(r"[a-z]+", quote.lower())
    in_quote += [{float(_NUMBER_WORDS[word])} for word in words if word in _NUMBER_WORDS]
    return all(
        any(_number_values(token) & values for values in in_quote)
        for token in _NUMBER.findall(statement)
    )


def _number_values(token: str) -> set[float]:
    """Возможные значения записи: 1,234 — это и 1234, и 1.234, смотря в какой стране."""
    token = re.sub(r"\s", "", token)
    values = set()
    if re.fullmatch(r"\d+([.,]\d+)?", token):
        values.add(float(token.replace(",", ".")))
    if re.fullmatch(r"\d{1,3}([.,]\d{3})+", token):
        values.add(float(re.sub(r"[.,]", "", token)))
    if re.fullmatch(r"\d{1,3}(,\d{3})+\.\d+", token):
        values.add(float(token.replace(",", "")))
    if re.fullmatch(r"\d{1,3}(\.\d{3})+,\d+", token):
        values.add(float(token.replace(".", "").replace(",", ".")))
    # Остальное (версия 1.2.3, дата 01.02.2026) сравниваем как набор цифр.
    return values or {float(re.sub(r"\D", "", token))}
