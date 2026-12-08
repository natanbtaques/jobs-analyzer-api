import pytest

from app.core.jsregex import js_re


def matches(source: str, text: str, flags: str = "i") -> bool:
    return js_re(source, flags).search(text) is not None


@pytest.mark.parametrize(
    ("source", "text", "expected"),
    [
        # JS \b is ASCII-only: an accented letter is not a word character
        (r"\b(bogotá)\b", "Bogotá, Colombia", False),
        (r"\b(bogotá)\b", "Bogotáx", True),
        (r"\b(maceió)\b", "Maceió", False),
        (r"\bpleno\b", "Desenvolvedor Pleno", True),
        (r"\bpleno\b", "plenos", False),
        (r"\bs[êe]nior\b", "Engenheiro Sênior", True),
        (r"\bcuiab[aá]", "Cuiabá, MT", True),
        # "é" is not a word char in JS, so \b sits between "é" and "x"
        (r"\bxy", "éxy", True),
        # Case-insensitive matching still folds accented letters
        (r"\bs[êe]nior\b", "SÊNIOR", True),
        (r"\bh[íi]brid[oa]\b", "HÍBRIDO", True),
        # JS \s includes NBSP
        (r"\bfront[\s-]?end\s+engineer", "front end engineer", True),
        (r"\b\d\s*x?\s*(dias?|vezes)\s+(na|por)\s+semana\b", "3 dias por semana", True),
        (r"\b\d\s*x?\s*(dias?|vezes)\s+(na|por)\s+semana\b", "3x por semana", False),
        # $ without the m flag is end of input only
        (r",\s*[A-Z]{2}$", "Austin, TX\n", False),
        (r",\s*[A-Z]{2}$", "Austin, TX", True),
        # Kelvin sign must not fold into [A-Za-z] inside \b
        (r"\bk", "K", False),
    ],
)
def test_js_semantics(source: str, text: str, expected: bool) -> None:
    assert matches(source, text) is expected


def test_case_sensitive_when_no_i_flag() -> None:
    assert matches(r",\s*[A-Z]{2}$", "Austin, TX", flags="")
    assert not matches(r",\s*[A-Z]{2}$", "Austin, tx", flags="")


def test_variable_length_lookbehind() -> None:
    years = r"(?<!\d\s*(-|–|a|to)\s*)\b([6-9]|1\d)\s*\+?\s*(anos|years)\s+(de\s+)?experi[êe]ncia"
    assert matches(years, "6 anos de experiência")
    assert not matches(years, "3 a 7 anos de experiência")
    assert not matches(years, "3-7 anos de experiência")


def test_rejects_unknown_flags() -> None:
    with pytest.raises(ValueError, match="Unsupported"):
        js_re("a", "g")
