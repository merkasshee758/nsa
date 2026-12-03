"""Turn extracted text into listing fields.

Plain rules only, no AI. Every found value becomes a suggestion; the caller decides
whether to fill, update, or ask for a choice.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

from . import contract

ACCEPTED = contract.load_accepted()


@dataclass
class Found:
    field: str
    value: Any
    label: str
    source_kind: str
    file_name: str
    line: str
    confidence: str = "clear"  # clear or maybe
    target: str = "listing"  # listing, amenity, rule, location, resource
    meta: dict[str, Any] = field(default_factory=dict)


@dataclass
class NotUnderstood:
    line: str
    file_name: str
    source_kind: str
    reason: str = "not understood"


WORD_NUMBERS = {
    "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8,
    "nine": 9, "ten": 10, "eleven": 11, "twelve": 12,
}


def parse_text(text: str, *, source_kind: str, file_name: str) -> tuple[list[Found], list[NotUnderstood]]:
    found: list[Found] = []
    unknown: list[NotUnderstood] = []
    lines = [ln.strip() for ln in (text or "").replace("\r\n", "\n").split("\n")]
    lines = [ln for ln in lines if ln]
    for line in lines:
        matched = False
        matched |= _extract_capacity(line, found, source_kind, file_name)
        matched |= _extract_times(line, found, source_kind, file_name)
        matched |= _extract_min_nights(line, found, source_kind, file_name)
        matched |= _extract_price(line, found, source_kind, file_name)
        matched |= _extract_address(line, found, source_kind, file_name)
        matched |= _extract_host(line, found, source_kind, file_name)
        matched |= _extract_policy(line, found, source_kind, file_name)
        matched |= _extract_amenities(line, found, source_kind, file_name)
        matched |= _extract_house_rules(line, found, source_kind, file_name)
        matched |= _extract_spaces(line, found, source_kind, file_name)
        matched |= _extract_title_desc(line, found, source_kind, file_name, lines)
        matched |= _extract_description(line, found, source_kind, file_name)
        if not matched:
            # don't flood: ignore very short/noisy lines
            if len(line) >= 4:
                unknown.append(NotUnderstood(line=line, file_name=file_name, source_kind=source_kind))
    # dedupe found by (field,target,value,meta)
    deduped: list[Found] = []
    seen = set()
    for item in found:
        key = (item.field, item.target, str(item.value), str(sorted(item.meta.items())))
        if key in seen:
            continue
        seen.add(key)
        deduped.append(item)
    return deduped, unknown


def _num(text: str) -> int | None:
    t = text.strip().lower()
    if t.isdigit():
        return int(t)
    return WORD_NUMBERS.get(t)


def _extract_capacity(line: str, found: list[Found], source_kind: str, file_name: str) -> bool:
    matched = False
    specs = [
        ("capacity", "Guests", r"guests?"),
        ("bedrooms", "Bedrooms", r"bedrooms?"),
        ("beds", "Beds", r"beds?"),
        ("bathrooms", "Bathrooms", r"bath(?:rooms?)?"),
    ]
    num = r"(\d+|one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve)"
    for field, label, unit in specs:
        n = None
        # Prefer "Label: 3" / "3 bedrooms" forms; avoid capturing a number that belongs to another label.
        m = re.search(rf"\b{label.lower()}[:\s]+{num}\b", line, re.I)
        if m:
            n = _num(m.group(1))
        if n is None:
            m = re.search(rf"\b{num}\s+{unit}\b", line, re.I)
            if m:
                n = _num(m.group(1))
        if n is None:
            continue
        found.append(Found(field=field, value=n, label=label, source_kind=source_kind, file_name=file_name, line=line, target="listing"))
        matched = True
    return matched


def _extract_times(line: str, found: list[Found], source_kind: str, file_name: str) -> bool:
    matched = False
    for key, label in (("check_in_time", "Check-in"), ("check_out_time", "Check-out")):
        m = re.search(label + r"[:\s]+([0-9]{1,2}(?::[0-9]{2})?\s*(?:am|pm)?)", line, re.I)
        if m:
            found.append(Found(field=key, value=m.group(1).strip(), label=label, source_kind=source_kind,
                               file_name=file_name, line=line, target="rule", meta={"rule_type": "policy"}))
            matched = True
    return matched


def _extract_min_nights(line: str, found: list[Found], source_kind: str, file_name: str) -> bool:
    m = re.search(r"minimum stay[:\s]+(\d+)\s+nights?", line, re.I) or re.search(r"min(?:imum)?\s+nights?[:\s]+(\d+)", line, re.I)
    if not m:
        return False
    found.append(Found(field="min_days", value=int(m.group(1)), label="Minimum nights", source_kind=source_kind,
                       file_name=file_name, line=line, target="rule", meta={"rule_type": "pricing"}))
    return True


def _extract_price(line: str, found: list[Found], source_kind: str, file_name: str) -> bool:
    m = re.search(r"(nightly rate|rate|price)[:\s]*\$?\s*([0-9][0-9,]*(?:\.[0-9]{2})?)", line, re.I)
    if not m:
        m2 = re.search(r"\$\s*([0-9][0-9,]*(?:\.[0-9]{2})?)\s*(?:USD)?\s*(?:per night|/night|nightly)", line, re.I)
        if not m2:
            return False
        amount = m2.group(1)
    else:
        amount = m.group(2)
    cents = _money_to_cents(amount)
    if cents is None:
        return False
    freq = "per_night" if re.search(r"night", line, re.I) else "flat"
    found.append(Found(field="value_cents", value=cents, label="Price", source_kind=source_kind,
                       file_name=file_name, line=line, target="rule",
                       meta={"rule_type": "pricing", "frequency": freq, "currency": "USD"}))
    return True


def _money_to_cents(text: str) -> int | None:
    t = text.replace(",", "").strip()
    if not re.fullmatch(r"[0-9]+(?:\.[0-9]{2})?", t):
        return None
    if "." in t:
        dollars, cents = t.split(".", 1)
        return int(dollars) * 100 + int(cents)
    return int(t) * 100


def _extract_address(line: str, found: list[Found], source_kind: str, file_name: str) -> bool:
    m = re.search(r"\baddress[:\s]+(.+)", line, re.I)
    if not m:
        return False
    addr = m.group(1).strip()
    if len(addr) < 6:
        return False
    found.append(Found(field="address", value=addr, label="Address", source_kind=source_kind,
                       file_name=file_name, line=line, target="location"))
    return True


def _extract_host(line: str, found: list[Found], source_kind: str, file_name: str) -> bool:
    m = re.search(r"\b(?:host|manager|owner)[:\s]+(.+)", line, re.I)
    if not m:
        return False
    name = m.group(1).strip()
    if len(name) < 2:
        return False
    found.append(Found(field="host_name", value=name, label="Host or manager", source_kind=source_kind,
                       file_name=file_name, line=line, target="identity"))
    return True


def _extract_policy(line: str, found: list[Found], source_kind: str, file_name: str) -> bool:
    if re.search(r"cancellation", line, re.I):
        m = re.search(r"cancellation(?: policy)?[:\s]+(.+)", line, re.I)
        desc = m.group(1).strip() if m else line.strip()
        found.append(Found(field="cancellation_policy", value=desc, label="Cancellation policy", source_kind=source_kind,
                           file_name=file_name, line=line, target="rule", meta={"rule_type": "policy", "subtype": "cancellation"}))
        return True
    return False


def _extract_house_rules(line: str, found: list[Found], source_kind: str, file_name: str) -> bool:
    if re.search(r"house rules?[:\s]", line, re.I) or re.search(r"\bno smoking\b|\bno pets\b", line, re.I):
        m = re.search(r"house rules?[:\s]+(.+)", line, re.I)
        desc = m.group(1).strip() if m else line.strip()
        found.append(Found(field="house_rules", value=desc, label="House rules", source_kind=source_kind,
                           file_name=file_name, line=line, target="rule", meta={"rule_type": "policy", "subtype": "house_rules"}))
        return True
    return False


def _extract_amenities(line: str, found: list[Found], source_kind: str, file_name: str) -> bool:
    m = re.search(r"amenities[:\s]+(.+)", line, re.I)
    if not m:
        return False
    raw = m.group(1)
    parts = [p.strip(" .") for p in re.split(r",|;|\u2022", raw) if p.strip(" .")]
    for part in parts:
        key = _match_amenity(part)
        if key:
            found.append(Found(field="amenity", value=key, label=f"Amenity: {part}", source_kind=source_kind,
                               file_name=file_name, line=line, target="amenity", meta={"original": part}))
        else:
            found.append(Found(field="amenity_unknown", value=part, label=f"Amenity: {part}", source_kind=source_kind,
                               file_name=file_name, line=line, target="amenity", confidence="maybe", meta={"original": part}))
    return True


_AMENITY_ALIASES = {
    # Only the team's own keys (reference/accepted-values.json, amenities). Never invent a key here.
    "wifi": "wi_fi", "wi-fi": "wi_fi", "wi fi": "wi_fi", "wireless internet": "wi_fi", "wireless": "wi_fi",
    "air conditioning": "air_conditioning", "ac": "air_conditioning", "a/c": "air_conditioning",
    "pool": "pool", "private pool": "pool",
    "washer/dryer": "washer_and_dryer", "washer dryer": "washer_and_dryer", "washer and dryer": "washer_and_dryer",
    "television": "tv", "tv": "tv",
    "parking": "parking",
}


def _match_amenity(text: str) -> str | None:
    t = text.strip().lower()
    if t in _AMENITY_ALIASES:
        return _AMENITY_ALIASES[t]
    # direct key/name match against accepted amenities
    for item in ACCEPTED.get("amenities", []):
        key = item.get("key")
        name = str(item.get("name", "")).lower()
        if t == key or t == name:
            return key
    # fuzzy contains
    for item in ACCEPTED.get("amenities", []):
        key = item.get("key")
        name = str(item.get("name", "")).lower()
        if name and name in t:
            return key
    return None


def _extract_spaces(line: str, found: list[Found], source_kind: str, file_name: str) -> bool:
    m = re.search(r"^(Bedroom\s*\d+|Primary bedroom|Master bedroom)[:\s]+(.+)", line, re.I)
    if not m:
        return False
    name = m.group(1).strip().title()
    details = m.group(2).strip()
    bed = None
    bed_m = re.search(r"\b(king|queen|double|full|twin|single|bunk)\b", details, re.I)
    if bed_m:
        bed = bed_m.group(1).lower()
    ensuite = bool(re.search(r"ensuite|en-suite|en suite", details, re.I))
    found.append(Found(field="space", value=name, label="Space", source_kind=source_kind,
                       file_name=file_name, line=line, target="resource",
                       meta={"bed": bed, "ensuite": ensuite, "details": details}))
    return True


def _extract_title_desc(line: str, found: list[Found], source_kind: str, file_name: str, all_lines: list[str]) -> bool:
    # Heuristic: first short line that looks like a title and no colon-heavy metadata.
    if all_lines and line == all_lines[0] and len(line) <= 80 and ":" not in line and not re.search(r"\d+\s+(guest|bed|bath)", line, re.I):
        found.append(Found(field="name", value=line.strip(), label="Title", source_kind=source_kind,
                           file_name=file_name, line=line, target="listing"))
        return True
    return False


def _extract_description(line: str, found: list[Found], source_kind: str, file_name: str) -> bool:
    # A line that starts "Description:" (or "About:" / "Summary:") gives the listing's description.
    m = re.match(r"^(?:description|about this (?:place|property|villa)|about|summary)\s*[:\-]\s*(.+)$", line, re.I)
    if not m:
        return False
    text = m.group(1).strip()
    if len(text) < 10:
        return False
    found.append(Found(field="description", value=text, label="Description", source_kind=source_kind,
                       file_name=file_name, line=line, target="listing"))
    return True
