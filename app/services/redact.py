"""Hide emails and phone numbers before text is sent to the AI service."""
import re

EMAIL = re.compile(r"(?<![\w.+%'-])[\w.+%'-]+@[\w-]+(?:\.[\w-]+)+")

_SEP = r"(?: ?[.\-\u2010-\u2015] ?| )"
PHONE = re.compile(
    r"(?<![\d+])"
    r"(?:\(\+?\d{1,4}\)|\+\d+|\d+)"
    rf"(?:{_SEP}?\(\d{{1,5}}\)|{_SEP}\d+|(?<=\)){_SEP}?\d+)*"
    r"(?!\d)"
)
YEAR = re.compile(r"(?:19|20)\d\d")


def _phone(match: re.Match) -> str:
    text = match.group()
    groups = re.findall(r"\d+", text)
    digits = sum(map(len, groups))
    if text.startswith(("+", "(+")):
        return "[PHONE]" if digits >= 8 else text
    # "2019 - 2023" or "01.2019 - 03.2021" are dates, not phone numbers.
    dates = any(map(YEAR.fullmatch, groups)) and all(
        len(g) <= 2 or YEAR.fullmatch(g) for g in groups
    )
    return "[PHONE]" if digits >= 10 and not dates else text


def redact(text: str) -> str:
    return PHONE.sub(_phone, EMAIL.sub("[EMAIL]", text))
