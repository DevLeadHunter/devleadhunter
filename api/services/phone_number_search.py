"""A phone number typed in a search, and the stored numbers it finds, whichever way both are written.

« 06 12 34 56 78 », « 0612345678 », « +33 6 12 34 56 78 », « 0033 6 12 » and « 34 56 78 » all find the number stored
« 06.12.34.56.78 » or « +33 6 12 34 56 78 »; a number stored without its dial code is read in its business's country.
The dashboard follows the same rules in the lists it filters itself (``web/app/utils/phoneNumberSearch.ts``), on the
cases of ``tests/phone_number_search_cases.json`` that its ``npm run lint`` replays; the modules search their own lists
with this one.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any, ClassVar

from sqlalchemy import ColumnElement, ColumnExpressionArgument, and_, false, func, not_, or_

from enums.phone_number_search import PhoneNumberQueryAnchor
from services.country_profiles import DEFAULT_COUNTRY_CODE, CountryProfiles
from services.french_overseas import FrenchOverseas

_COUNTRIES_DIALING_WITHOUT_TRUNK_ZERO: frozenset[str] = frozenset({"LU", "CA"})


@dataclass(frozen=True)
class PhoneDialPlan:
    """
    A dial code and the country its numbers belong to.

    Attributes:
        dial_code: The code, without « + » (« 33 », « 596 »).
        country: ISO code of the country (France for an overseas department).
        has_trunk_zero: Whether the country's national numbers start with a « 0 » that the dial code replaces.
        number_prefixes: The first three digits of an overseas department's numbers after their « 0 » (« 596 »,
            « 696 », « 697 »), empty for a country.
    """

    dial_code: str
    country: str
    has_trunk_zero: bool
    number_prefixes: tuple[str, ...] = ()


@dataclass(frozen=True)
class PhoneNumberQuery:
    """
    A search read as a phone number.

    Attributes:
        anchor: Where its digits sit in a stored number.
        digits: The digits typed, after the « + » or « 00 » of an international number.
        dial_code: The known dial code the digits start with, None when they start with none.
        subscriber_digits: The digits after the trunk « 0 » or the dial code, None without either.
    """

    anchor: PhoneNumberQueryAnchor
    digits: str
    dial_code: str | None
    subscriber_digits: str | None


class PhoneNumberSearch:
    """Reads a search as a phone number, and finds the stored numbers it designates."""

    _PHONE_NUMBER_CHARACTERS: ClassVar[re.Pattern[str]] = re.compile(r"[0-9+ \t\u00a0\u2009\u202f.\-/()]+")
    _SEPARATORS: ClassVar[tuple[str, ...]] = (" ", "\t", "\u00a0", "\u2009", "\u202f", ".", "-", "/", "(", ")")
    _WRITTEN_TRUNK_ZERO: ClassVar[str] = "(0)"
    _INTERNATIONAL_PREFIXES: ClassVar[tuple[str, ...]] = ("+", "00")
    _MINIMUM_DIGITS_ANYWHERE: ClassVar[int] = 3
    _MINIMUM_DIGITS_TO_READ_A_DIAL_CODE_WITHOUT_INTERNATIONAL_PREFIX: ClassVar[int] = 8

    @classmethod
    def parse_query(cls, text: str) -> PhoneNumberQuery | None:
        """
        Read a search as a phone number.

        Args:
            text: What was typed.

        Returns:
            The digits and where they sit in a stored number, or None for words or too few digits.
        """
        typed_text: str = text.strip()
        if cls._PHONE_NUMBER_CHARACTERS.fullmatch(typed_text) is None:
            return None
        compact_number: str = cls._remove_separators(typed_text)
        if compact_number.rfind("+") > 0:
            return None
        if compact_number.startswith(cls._INTERNATIONAL_PREFIXES):
            digits: str = cls._remove_international_prefix(compact_number)
            return cls._split_dial_code(PhoneNumberQueryAnchor.INTERNATIONAL_START, digits) if digits else None
        if compact_number.startswith("0"):
            if len(compact_number) == 1:
                return None
            return PhoneNumberQuery(
                anchor=PhoneNumberQueryAnchor.NATIONAL_START,
                digits=compact_number,
                dial_code=None,
                subscriber_digits=compact_number[1:],
            )
        if len(compact_number) < cls._MINIMUM_DIGITS_ANYWHERE:
            return None
        if len(compact_number) < cls._MINIMUM_DIGITS_TO_READ_A_DIAL_CODE_WITHOUT_INTERNATIONAL_PREFIX:
            return PhoneNumberQuery(
                anchor=PhoneNumberQueryAnchor.ANYWHERE, digits=compact_number, dial_code=None, subscriber_digits=None
            )
        return cls._split_dial_code(PhoneNumberQueryAnchor.ANYWHERE, compact_number)

    @classmethod
    def build_filter(
        cls, query: PhoneNumberQuery, phone: ColumnExpressionArgument[Any], country: ColumnExpressionArgument[Any]
    ) -> ColumnElement[bool]:
        """
        Build the query filter of the rows whose stored number is the one typed, or starts or holds it.

        Args:
            query: The search read as a phone number.
            phone: The stored numbers, in any format.
            country: The ISO code of each business's country, to read its national numbers (France when unknown).

        Returns:
            The filter.
        """
        compact_number: ColumnElement[Any] = func.replace(phone, cls._WRITTEN_TRUNK_ZERO, "")
        for separator in cls._SEPARATORS:
            compact_number = func.replace(compact_number, separator, "")
        is_international: ColumnElement[bool] = or_(
            *(compact_number.like(f"{prefix}%") for prefix in cls._INTERNATIONAL_PREFIXES)
        )
        return and_(
            compact_number != "",
            or_(
                and_(is_international, cls._build_international_number_filter(query, compact_number)),
                and_(
                    not_(is_international),
                    cls._build_national_number_filter(
                        query, compact_number, func.coalesce(country, DEFAULT_COUNTRY_CODE)
                    ),
                ),
            ),
        )

    @classmethod
    def _build_international_number_filter(
        cls, query: PhoneNumberQuery, compact_number: ColumnElement[Any]
    ) -> ColumnElement[bool]:
        """Filter the numbers stored with their dial code (« +33 6… », « 0041 79… ») that match."""
        if query.anchor == PhoneNumberQueryAnchor.NATIONAL_START:
            return or_(
                *(
                    cls._build_international_number_start_filter(compact_number, plan, query.subscriber_digits or "")
                    for plan in cls._list_dial_plans()
                    if plan.has_trunk_zero
                )
            )
        if query.anchor == PhoneNumberQueryAnchor.INTERNATIONAL_START:
            plan: PhoneDialPlan | None = cls._find_dial_plan(query.dial_code)
            if plan is None or query.subscriber_digits is None:
                return cls._build_international_digits_start_filter(compact_number, query.digits)
            return cls._build_international_number_start_filter(compact_number, plan, query.subscriber_digits)
        return compact_number.like(f"%{query.digits}%")

    @classmethod
    def _build_national_number_filter(
        cls, query: PhoneNumberQuery, compact_number: ColumnElement[Any], country: ColumnElement[Any]
    ) -> ColumnElement[bool]:
        """Filter the numbers stored without their dial code (« 06 12… », « 079 123… ») that match."""
        if query.anchor == PhoneNumberQueryAnchor.NATIONAL_START:
            return and_(
                country.not_in(sorted(_COUNTRIES_DIALING_WITHOUT_TRUNK_ZERO)),
                cls._build_national_number_start_filter(compact_number, query.subscriber_digits or ""),
            )
        is_number_of_typed_dial_code: ColumnElement[bool] = cls._build_national_number_of_dial_code_filter(
            query, compact_number, country
        )
        if query.anchor == PhoneNumberQueryAnchor.INTERNATIONAL_START:
            return is_number_of_typed_dial_code
        return or_(compact_number.like(f"%{query.digits}%"), is_number_of_typed_dial_code)

    @classmethod
    def _build_national_number_of_dial_code_filter(
        cls, query: PhoneNumberQuery, compact_number: ColumnElement[Any], country: ColumnElement[Any]
    ) -> ColumnElement[bool]:
        """
        Filter the national numbers of the typed dial code that start with the subscriber's digits.

        An overseas department's dial code finds its own numbers only: « +596 6 » finds « 0696… », never « 06 12… ».
        """
        plan: PhoneDialPlan | None = cls._find_dial_plan(query.dial_code)
        if plan is None or query.subscriber_digits is None:
            return false()
        filters: list[ColumnElement[bool]] = [
            country == plan.country,
            cls._build_national_number_start_filter(compact_number, query.subscriber_digits),
        ]
        if plan.number_prefixes:
            department_number_filters: list[ColumnElement[bool]] = [
                cls._build_national_number_start_filter(compact_number, prefix) for prefix in plan.number_prefixes
            ]
            filters.append(or_(*department_number_filters))
        return and_(*filters)

    @staticmethod
    def _build_national_number_start_filter(
        compact_number: ColumnElement[Any], subscriber_digits: str
    ) -> ColumnElement[bool]:
        """Filter the national numbers starting with a subscriber's digits, written after their « 0 » or without it."""
        return or_(
            compact_number.like(f"0{subscriber_digits}%"),
            and_(compact_number.not_like("0%"), compact_number.like(f"{subscriber_digits}%")),
        )

    @classmethod
    def _build_international_number_start_filter(
        cls, compact_number: ColumnElement[Any], plan: PhoneDialPlan, subscriber_digits: str
    ) -> ColumnElement[bool]:
        """Filter the numbers starting with a dial code then a subscriber's digits, « (0) » kept or not."""
        starts: list[str] = [f"{plan.dial_code}{subscriber_digits}"]
        if plan.has_trunk_zero:
            starts.append(f"{plan.dial_code}0{subscriber_digits}")
        return or_(*(cls._build_international_digits_start_filter(compact_number, start) for start in starts))

    @classmethod
    def _build_international_digits_start_filter(
        cls, compact_number: ColumnElement[Any], digits: str
    ) -> ColumnElement[bool]:
        """Filter the international numbers whose digits after their « + » or « 00 » start with some digits."""
        return or_(*(compact_number.like(f"{prefix}{digits}%") for prefix in cls._INTERNATIONAL_PREFIXES))

    @classmethod
    def _split_dial_code(cls, anchor: PhoneNumberQueryAnchor, digits: str) -> PhoneNumberQuery:
        """Split typed digits into the known dial code they start with and the subscriber's digits after it."""
        plan: PhoneDialPlan | None = next(
            (candidate for candidate in cls._list_dial_plans() if digits.startswith(candidate.dial_code)), None
        )
        if plan is None:
            return PhoneNumberQuery(anchor=anchor, digits=digits, dial_code=None, subscriber_digits=None)
        after_dial_code: str = digits[len(plan.dial_code) :]
        if plan.has_trunk_zero and after_dial_code.startswith("0"):
            after_dial_code = after_dial_code[1:]
        return PhoneNumberQuery(
            anchor=anchor, digits=digits, dial_code=plan.dial_code, subscriber_digits=after_dial_code
        )

    @classmethod
    def _find_dial_plan(cls, dial_code: str | None) -> PhoneDialPlan | None:
        """Find the plan of a dial code, None for an unknown or missing one."""
        return next((plan for plan in cls._list_dial_plans() if plan.dial_code == dial_code), None)

    @staticmethod
    def _list_dial_plans() -> list[PhoneDialPlan]:
        """List the dial codes of the countries the prospection meets, the French overseas departments' included."""
        plans: dict[str, PhoneDialPlan] = {}
        for profile in CountryProfiles.enabled():
            dial_code: str = profile.dial_code.removeprefix("+")
            plans[dial_code] = PhoneDialPlan(
                dial_code=dial_code,
                country=profile.code,
                has_trunk_zero=profile.code not in _COUNTRIES_DIALING_WITHOUT_TRUNK_ZERO,
            )
        for department in FrenchOverseas.DEPARTMENTS:
            dial_code = department.dial_code.removeprefix("+")
            prefixes_of_department_sharing_the_dial_code: tuple[str, ...] = (
                plans[dial_code].number_prefixes if dial_code in plans else ()
            )
            plans[dial_code] = PhoneDialPlan(
                dial_code=dial_code,
                country=DEFAULT_COUNTRY_CODE,
                has_trunk_zero=True,
                number_prefixes=(*prefixes_of_department_sharing_the_dial_code, *department.number_prefixes),
            )
        return list(plans.values())

    @classmethod
    def _remove_separators(cls, text: str) -> str:
        """Remove the separators written between the groups of a number, and the « (0) » of « +33 (0)6… »."""
        compact_number: str = text.replace(cls._WRITTEN_TRUNK_ZERO, "")
        for separator in cls._SEPARATORS:
            compact_number = compact_number.replace(separator, "")
        return compact_number

    @staticmethod
    def _remove_international_prefix(compact_number: str) -> str:
        """Remove the « + » or « 00 » of an international number."""
        return compact_number.removeprefix("+") if compact_number.startswith("+") else compact_number.removeprefix("00")
