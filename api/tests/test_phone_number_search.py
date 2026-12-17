"""A phone number typed in a search finds the stored numbers it designates, however both are written.

``phone_number_search_cases.json`` holds the cases the dashboard's ``PhoneNumberSearch`` follows too: what was typed,
the number stored, the business's country, and whether the number is found (null when what was typed is not read as a
phone number at all).
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from sqlalchemy import String, literal, select
from sqlalchemy.orm import Session

from services.phone_number_search import PhoneNumberQuery, PhoneNumberSearch

_CASES: list[tuple[str, str | None, str, bool | None]] = [
    (typed_text, stored_phone, country, is_found)
    for typed_text, stored_phone, country, is_found in json.loads(
        (Path(__file__).parent / "phone_number_search_cases.json").read_text(encoding="utf-8")
    )
]
_NUMBER_CASES: list[tuple[str, str | None, str, bool | None]] = [case for case in _CASES if case[3] is not None]
_WORDS: list[str] = [case[0] for case in _CASES if case[3] is None]


@pytest.mark.parametrize(
    ("typed_text", "stored_phone", "country", "is_found"),
    _NUMBER_CASES,
    ids=[f"{typed} in {stored!r} ({country})" for typed, stored, country, _ in _NUMBER_CASES],
)
def test_a_typed_number_finds_the_stored_numbers_it_designates(
    db: Session, typed_text: str, stored_phone: str | None, country: str, is_found: bool
) -> None:
    query: PhoneNumberQuery | None = PhoneNumberSearch.parse_query(typed_text)
    assert query is not None

    found = db.execute(
        select(PhoneNumberSearch.build_filter(query, literal(stored_phone, String), literal(country, String)))
    ).scalar()

    assert bool(found) is is_found


@pytest.mark.parametrize("typed_text", _WORDS)
def test_words_and_too_few_digits_are_not_read_as_a_number(typed_text: str) -> None:
    assert PhoneNumberSearch.parse_query(typed_text) is None
