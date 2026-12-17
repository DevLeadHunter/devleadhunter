"""Where a phone number typed in a search is looked for in the stored numbers."""

from enum import Enum


class PhoneNumberQueryAnchor(str, Enum):
    """Where the digits of a search sit in a stored number: after its trunk « 0 », after its dial code, anywhere."""

    NATIONAL_START = "national-start"
    INTERNATIONAL_START = "international-start"
    ANYWHERE = "anywhere"
