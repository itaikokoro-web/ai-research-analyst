"""Checking quotes and numbers: the main protection against inventions."""

import pytest

from research.schemas import Claim
from research.steps.verify import verify_quotes
from research.text import clean_page, contains_quote, normalize, numbers_supported
from tests.helpers import make_source


def test_page_is_cleaned():
    raw = "![logo](x.png)  See [the **report**](https://e.com/a)\r\n\n\n  next\u200b line\x1b"
    assert clean_page(raw) == "See the **report**\nnext line"


@pytest.mark.parametrize(
    "page, quote",
    [
        ("Revenue grew by\n**15%** in 2025.", "Revenue grew by 15% in 2025."),
        ("Он сказал: «рынок растёт» — и ушёл", 'Он сказал: "рынок растёт" - и ушёл'),
        ("The firm’s market share fell", "The firm's market share fell"),
        ("Sales rose 15. Then fell", "Sales rose 15"),
    ],
)
def test_harmless_differences_are_ignored(page, quote):
    assert contains_quote(normalize(page), quote)


@pytest.mark.parametrize(
    "page, quote",
    [
        ("Revenue grew by 15% in 2025.", "Revenue grew by 16% in 2025."),
        ("Revenue grew by 150 million", "Revenue grew by 15"),
        ("Revenue grew by 15.5 million", "Revenue grew by 15"),
        ("Total of 2.5 billion dollars", "5 billion dollars"),
        ("First part. Middle. Last part.", "First part. ... Last part."),
        ("Revenue did not grow", "Revenue did grow"),
        ("any page", "  "),
    ],
)
def test_changed_or_cut_quotes_are_rejected(page, quote):
    assert not contains_quote(normalize(page), quote)


@pytest.mark.parametrize(
    "statement, quote, expected",
    [
        ("Рынок вырос на 1,5 %", "grew by 1.5%", True),
        ("Опрошено 12 000 компаний", "surveyed 12,000 companies", True),
        ("Объём 1 234,5 млн", "worth 1,234.5 million", True),
        ("Спрос растёт", "demand is growing", True),
        ("Рынок вырос на 25 %", "grew by 15%", False),
        ("Рынок вырос на 15 %", "grew by 1.5%", False),
        ("В 2025 году рост 15 %", "grew by 15%", False),
    ],
)
def test_numbers_are_compared_by_value(statement, quote, expected):
    assert numbers_supported(statement, quote) is expected


def test_only_real_quotes_survive():
    def claim(number, source_id, quote, statement="Рост 15 %"):
        return Claim(id=number, source_id=source_id, question_id="Q1",
                     statement=statement, quote=quote, type="fact")

    sources = [make_source("S1", "The market grew by 15% in 2025."), make_source("S2", "Other page")]
    real = "The market grew by 15%"
    result = verify_quotes(
        [
            claim("C1", "S1", real),
            claim("C2", "S1", "The market collapsed completely"),
            claim("C3", "S2", real),  # the quote is genuine but from another source
            claim("C4", "S9", real),  # there is no such source
            claim("C5", "S1", "15%"),  # too short
            claim("C6", "S1", real, statement="Рост 51 %"),
        ],
        sources,
    )
    assert [(c.id, c.quote_verified, c.numbers_verified) for c in result] == [
        ("C1", True, True), ("C6", True, False),
    ]


def test_figures_dates_and_organizations_must_be_in_the_quote():
    quote = "Eurostat: 32.5% of firms used AI in 2026"
    claim = Claim(id="C1", source_id="S1", question_id="Q1", statement="s", quote=quote,
                  type="fact", figures=["32.5%", "40%", "2.5%"], dates=["2026", "2025"],
                  organizations=["Eurostat", "OECD"])
    [checked] = verify_quotes([claim], [make_source(text=quote)])
    assert (checked.figures, checked.dates, checked.organizations) == (
        ["32.5%"], ["2026"], ["Eurostat"],
    )


@pytest.mark.parametrize(
    "statement, quote, expected",
    [
        ("HbA1c снизился на 0,35%", "Web portal v. telephone −0.35%", True),
        ("за 5 лет", "over five years", True),
        ("за 6 лет", "over five years", False),
        ("рост на 1%", "HbA1c changed", False),  # a digit from a name confirms nothing
    ],
)
def test_names_with_digits_and_numbers_in_words(statement, quote, expected):
    assert numbers_supported(statement, quote) is expected


@pytest.mark.parametrize(("statement", "quote", "expected"), [
    ("ДИ 1,36–3,55", "RR 2.19, 95%CI [1.36,3.55]", True),
    ("ДИ 1,36–3,56", "RR 2.19, 95%CI [1.36,3.55]", False),
    ("В STEP-1 вес снизился на 14,9%", "weight fell by 14.9%", True),
    ("В STEP-1 вес снизился на 15%", "weight fell by 14.9%", False),
    ("Диапазон 5-10%", "about 7%", False),
])
def test_intervals_and_names_with_a_hyphen(statement, quote, expected):
    assert numbers_supported(statement, quote) is expected
