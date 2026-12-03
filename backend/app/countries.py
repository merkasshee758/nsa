"""Country names from older files, mapped to the 2-letter codes the team uses.

This list is editable. A name that is not here is kept as given, and the import logs a note.
"""

from __future__ import annotations

COUNTRY_CODES: dict[str, str] = {
    "anguilla": "AI",
    "antigua and barbuda": "AG",
    "aruba": "AW",
    "bahamas": "BS",
    "barbados": "BB",
    "bonaire": "BQ",
    "british virgin islands": "VG",
    "cayman islands": "KY",
    "cuba": "CU",
    "curacao": "CW",
    "curaçao": "CW",
    "dominica": "DM",
    "dominican republic": "DO",
    "grenada": "GD",
    "guadeloupe": "GP",
    "haiti": "HT",
    "jamaica": "JM",
    "martinique": "MQ",
    "montserrat": "MS",
    "puerto rico": "PR",
    "saba": "BQ",
    "saint barthelemy": "BL",
    "saint kitts and nevis": "KN",
    "saint lucia": "LC",
    "st. lucia": "LC",
    "saint martin": "MF",
    "saint vincent and the grenadines": "VC",
    "sint eustatius": "BQ",
    "sint maarten": "SX",
    "trinidad and tobago": "TT",
    "turks and caicos islands": "TC",
    "u.s. virgin islands": "VI",
    "us virgin islands": "VI",
    "united states virgin islands": "VI",
}


def country_code_for(name: str) -> str | None:
    return COUNTRY_CODES.get(" ".join(name.split()).casefold())
