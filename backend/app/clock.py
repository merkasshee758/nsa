"""Check-in and check-out times: 12-hour text such as "04:00 PM" becomes the 24-hour "16:00" the file uses.

A time that cannot be read exactly is left as it is, and the caller flags it.
"""

from __future__ import annotations

import re

HOUR_MINUTE = re.compile(r"^([01]\d|2[0-3]):[0-5]\d$")
TWELVE_HOUR = re.compile(r"^\s*(\d{1,2})(?::([0-5]\d))?\s*([ap])\.?\s*m\.?\s*$", re.IGNORECASE)

SAME = "same"
CONVERTED = "converted"
UNREADABLE = "unreadable"


def to_24h(value: object) -> tuple[object, str]:
    """Returns (the time to use, what happened: same, converted or unreadable)."""
    if value is None or str(value).strip() == "":
        return value, SAME
    text = str(value)
    if HOUR_MINUTE.match(text):
        return text, SAME
    match = TWELVE_HOUR.match(text)
    if match is None:
        return text, UNREADABLE
    hour = int(match.group(1))
    if not 1 <= hour <= 12:
        return text, UNREADABLE
    minutes = match.group(2) or "00"
    hour24 = hour % 12 + (12 if match.group(3).lower() == "p" else 0)
    return f"{hour24:02d}:{minutes}", CONVERTED
