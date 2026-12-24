"""Processing page text: cleaning and comparing with a quote."""

import re
import secrets
import unicodedata

# A link or an image in Markdown. The link text stays, the address is not needed.
_IMAGE = re.compile(r"!\[[^\]]*\]\([^)]*\)")
_LINK = re.compile(r"\[([^\[\]]*)\]\([^)]*\)")

_SAME_CHARS = str.maketrans(
    dict.fromkeys("“”„«»", '"') | dict.fromkeys("‘’‚`", "'") | dict.fromkeys("‐‑‒–—−", "-")
)

# A number with spaces between thousands (12 000) or an ordinary one (12,000 or 1.5). A digit right
# after a letter is part of a name (HbA1c, H2), not a number.
_NUMBER = re.compile(
    r"(?<![^\W_])\d{1,3}(?:[ \u00a0\u202f]\d{3})+(?!\d)(?:[.,]\d+)?|(?<![^\W_])\d+(?:[.,]\d+)*"
)

CONTEXT_CHARS = 450  # how much text before and after a quote the context check reads

# Numbers that quotes often spell out: "over five years".
_NUMBER_WORDS = {
    word: number
    for number, word in enumerate(
        "two three four five six seven eight nine ten eleven twelve".split(), 2
    )
}


def one_line(text: str) -> str:
    """User input as one line, without invisible and control characters."""
    text = " ".join(text.split())
    return " ".join(
        "".join(c for c in text if not unicodedata.category(c).startswith("C")).split()
    )


def clean_page(text: str) -> str:
    """Remove images, link addresses and invisible characters from the page text.

    The model reads the cleaned text, and quotes are checked against the same text.
    """
    text = _LINK.sub(r"\1", _IMAGE.sub("", text))
    # Categories C*: control and invisible characters. Line breaks are kept.
    text = "".join(
        char for char in text if char in "\n\t" or not unicodedata.category(char).startswith("C")
    )
    text = re.sub(r"[ \t]+", " ", text)
    return re.sub(r"\s*\n\s*", "\n", text).strip()


def isolate_page(title: str, text: str) -> str:
    """Wrap a page in a tag with a random name.

    The page cannot "close" such a tag and pass its own text off as instructions.
    """
    tag = f"page_{secrets.token_hex(8)}"
    return f"<{tag}>\n{title}\n\n{text}\n</{tag}>"


def normalize(text: str) -> str:
    """Unify what does not change the meaning: spaces, quotation marks, dashes, markup."""
    text = unicodedata.normalize("NFKC", text).translate(_SAME_CHARS)
    text = re.sub(r"[*_#|\\]", " ", text)
    return " ".join(text.split())


def contains_quote(normalized_page: str, quote: str) -> bool:
    """Whether the quote is in text already processed by `normalize`."""
    return _find_quote(normalized_page, quote) is not None


def quote_context(page: str, quote: str, radius: int = CONTEXT_CHARS) -> tuple[str, str] | None:
    """Page text before and after a quote, up to `radius` characters on each side.

    None if the quote is not on the page. Words at the edges are not cut.
    """
    page = normalize(page)
    found = _find_quote(page, quote)
    if found is None:
        return None
    before, after = page[: found.start()], page[found.end() :]
    if len(before) > radius:
        before = before[-radius:].split(" ", 1)[-1]
    if len(after) > radius:
        after = after[:radius].rsplit(" ", 1)[0]
    return before.strip(), after.strip()


def _find_quote(normalized_page: str, quote: str) -> re.Match | None:
    quote = normalize(quote).strip("\"' ")
    if not quote:
        return None
    # A quote cannot break off in the middle of a word or number: "rose by 15" is neither "rose by
    # 150" nor "rose by 15.5".
    before = r"(?<!\w)(?<!\d[.,])" if quote[0].isalnum() else ""
    after = r"(?!\w)(?![.,]\d)" if quote[-1].isalnum() else ""
    return re.search(before + re.escape(quote) + after, normalized_page)


def numbers_supported(statement: str, quote: str) -> bool:
    """Whether every number of the claim is in the quote. 12,000 and 12 000 are one number."""
    # "[1.36,3.55]" is an interval written without a space, not one number.
    quote = re.sub(r"(?<=\d)(\.\d+),(?=\d+\.\d)", r"\1 ; ", quote)
    # A digit in a name, as in "STEP-1" or "COVID-19", is not a metric.
    statement = re.sub(r"(?<=[^\W\d_]-)\d+(?![\d.,]*\d|\s*%)", "", statement)
    # On pages "type 2 diabetes" is often written as T2DM: it is the name of a disease.
    statement = re.sub(r"\d+(?=(?:-?го)? тип[ау]\b)|(?<=\btype )\d+", "", statement)
    in_quote = [_number_values(token) for token in _NUMBER.findall(quote)]
    words = re.findall(r"[a-z]+", quote.lower())
    in_quote += [{float(_NUMBER_WORDS[word])} for word in words if word in _NUMBER_WORDS]
    return all(
        any(_number_values(token) & values for values in in_quote)
        for token in _NUMBER.findall(statement)
    )


def _number_values(token: str) -> set[float]:
    """Possible values: 1,234 is either 1234 or 1.234, depending on the country."""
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
    # Everything else (version 1.2.3, date 01.02.2026) is compared as a set of digits.
    return values or {float(re.sub(r"\D", "", token))}
