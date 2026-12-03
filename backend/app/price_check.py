"""Price check: flags prices that may be wrong. Read only. Nothing here changes data.

Three flags:
- weekly_per_unit: a rule named weekly (for example "High Season weekly rate") stored per night, per day,
  per hour or per person. A weekly price must be stored as flat. This is importer-unsafe. Not converted.
- possible_duplicate: two or more pricing rules linked to the same listing with the same amount, currency,
  frequency and season dates. The rule named after the listing is kept; the others are flagged.
- may_belong_elsewhere: a rule linked to a listing names a different listing in the same workspace.

A flag the team has checked (kept) is never shown again.
"""

from __future__ import annotations

import re
import sqlite3
from decimal import Decimal
from typing import Any

FLAGS = ("weekly_per_unit", "possible_duplicate", "may_belong_elsewhere")
FLAG_TITLES = {
    "weekly_per_unit": "Weekly price stored per night, day, hour or person",
    "possible_duplicate": "Possible duplicate rate on this listing",
    "may_belong_elsewhere": "Price may belong to another listing",
}
UNSAFE_FLAGS = {"weekly_per_unit"}
PER_UNIT = ("per_night", "per_day", "per_hour", "per_person")
WEEKLY = re.compile(r"\bweekly\b|/\s*week\b|\bper week\b", re.IGNORECASE)
MIN_NAME = 6
# Words that say what kind of price it is, not which one. They are ignored when two names are compared.
PRICE_WORDS = {"rate", "rates", "price", "prices", "fee", "fees", "charge", "charges", "the", "a", "an",
               "of", "for", "and", "at", "on", "in", "to", "per"}


def is_weekly(rule_name: str | None) -> bool:
    return bool(WEEKLY.search(rule_name or ""))


def name_words(rule_name: str | None, listing_name: str | None) -> frozenset[str]:
    """The meaningful words of a price name: the listing's own name, punctuation and price words are removed."""
    text = (rule_name or "").lower()
    if listing_name:
        text = text.replace(listing_name.lower(), " ")
    words = re.sub(r"[^a-z0-9]+", " ", text).split()
    return frozenset(w for w in words if w not in PRICE_WORDS)


def similar_names(a: str | None, b: str | None, listing_name: str | None) -> bool:
    """Two prices are about the same thing only when their meaningful words are the same and not empty."""
    words_a, words_b = name_words(a, listing_name), name_words(b, listing_name)
    return bool(words_a) and words_a == words_b


def _season(row) -> str:
    if row["season_start"] or row["season_end"]:
        return f"{row['season_start'] or '…'} to {row['season_end'] or '…'}"
    return row["season"] or "no season dates"


def _money(cents: int | None) -> str:
    return "" if cents is None else f"{Decimal(cents) / 100:.2f}"


def _links(conn: sqlite3.Connection, workspace_id: int | None) -> list[sqlite3.Row]:
    where = "AND r.workspace_id = ?" if workspace_id is not None else ""
    args: tuple = (workspace_id,) if workspace_id is not None else ()
    return conn.execute(
        f"""SELECT r.id AS link_id, r.workspace_id, l.id AS listing_id, l.name AS listing_name,
                   ru.id AS rule_id, ru.name AS rule_name, ru.value_cents, ru.currency, ru.frequency,
                   ru.season, ru.season_start, ru.season_end, w.name AS workspace_name
            FROM relationships r
            JOIN listings l ON l.workspace_id = r.workspace_id AND l.external_id = r.source_external_id
            JOIN rules ru ON ru.workspace_id = r.workspace_id AND ru.external_id = r.target_external_id
            JOIN workspaces w ON w.id = r.workspace_id
            WHERE r.source_type = 'listing' AND r.target_type = 'rule' AND ru.type = 'pricing' {where}
            ORDER BY r.workspace_id, l.id, ru.id""", args).fetchall()


def _item(row: sqlite3.Row, flag: str, why: str, **extra: Any) -> dict[str, Any]:
    return {
        "flag": flag, "title": FLAG_TITLES[flag], "importer_unsafe": flag in UNSAFE_FLAGS, "why": why,
        "workspace_id": row["workspace_id"], "workspace_name": row["workspace_name"],
        "listing_id": row["listing_id"], "listing_name": row["listing_name"],
        "link_id": row["link_id"], "rule_id": row["rule_id"], "rule_name": row["rule_name"],
        "amount": _money(row["value_cents"]), "frequency": row["frequency"], "currency": row["currency"],
        "season": _season(row),
        **extra,
    }


def _kept(conn: sqlite3.Connection, workspace_id: int | None) -> set[tuple[int, int, str]]:
    where = "WHERE l.workspace_id = ?" if workspace_id is not None else ""
    args: tuple = (workspace_id,) if workspace_id is not None else ()
    return {(r["listing_id"], r["rule_id"], r["flag"]) for r in conn.execute(
        f"SELECT pc.listing_id, pc.rule_id, pc.flag FROM price_checks pc JOIN listings l ON l.id = pc.listing_id {where}",
        args)}


def find_flags(conn: sqlite3.Connection, workspace_id: int | None = None) -> list[dict[str, Any]]:
    """Every open flag (not kept), in workspace and listing order."""
    kept = _kept(conn, workspace_id)
    rows = _links(conn, workspace_id)
    flags: list[dict[str, Any]] = []

    # Names of listings in each workspace, for the "may belong elsewhere" check.
    where = "WHERE workspace_id = ?" if workspace_id is not None else ""
    names: dict[int, list[tuple[int, str]]] = {}
    for r in conn.execute(f"SELECT id, workspace_id, name FROM listings {where}",
                          (workspace_id,) if workspace_id is not None else ()):
        names.setdefault(r["workspace_id"], []).append((r["id"], (r["name"] or "").strip()))

    # 1. weekly price stored per unit
    for row in rows:
        if WEEKLY.search(row["rule_name"] or "") and row["frequency"] in PER_UNIT:
            if (row["listing_id"], row["rule_id"], "weekly_per_unit") in kept:
                continue
            flags.append(_item(row, "weekly_per_unit",
                               f"Named weekly but stored {row['frequency']}. A weekly price must be stored as flat. "
                               "Not converted: check the amount and change the unit by hand."))

    # 2. possible duplicates on one listing
    by_listing: dict[int, list[sqlite3.Row]] = {}
    for row in rows:
        if row["value_cents"] is not None:
            by_listing.setdefault(row["listing_id"], []).append(row)
    for listing_id, group in by_listing.items():
        same: dict[tuple, list[sqlite3.Row]] = {}
        for row in group:
            key = (row["value_cents"], row["currency"], row["frequency"], row["season"],
                   row["season_start"], row["season_end"])
            same.setdefault(key, []).append(row)
        for members in same.values():
            if len(members) < 2:
                continue
            own = (members[0]["listing_name"] or "").lower()
            named = next((m for m in members if own and own in (m["rule_name"] or "").lower()), None)
            keeper = named or members[0]
            listing_name = members[0]["listing_name"]
            for row in members:
                if row["rule_id"] == keeper["rule_id"]:
                    continue
                dated = row["season_start"] is not None and row["season_end"] is not None
                # Same amount, charge type and dates is a duplicate even when the names differ. Without dates,
                # the names must be similar (same amount, for example Lost keys and a late fee, is a different price).
                if not dated and not similar_names(row["rule_name"], keeper["rule_name"], listing_name):
                    continue
                if (row["listing_id"], row["rule_id"], "possible_duplicate") in kept:
                    continue
                if named is not None:
                    why = (f"Same amount, currency, frequency and similar name as “{named['rule_name']}”, "
                           "which is named after this listing and is kept.")
                elif dated:
                    why = (f"Same amount, charge type and dates as “{keeper['rule_name']}”, though the names differ. "
                           "Check before merging.")
                else:
                    why = (f"Same amount, currency, frequency and similar name as “{keeper['rule_name']}”. "
                           "Neither is named after this listing, so check before merging.")
                flags.append(_item(row, "possible_duplicate", why, keeper_rule_id=keeper["rule_id"],
                                   keeper_name=keeper["rule_name"], keeper_named=named is not None,
                                   keeper_amount=_money(keeper["value_cents"]),
                                   keeper_frequency=keeper["frequency"], keeper_season=_season(keeper)))

    # 3. price names a different listing in the same workspace
    for row in rows:
        rule_name = (row["rule_name"] or "").lower()
        own = (row["listing_name"] or "").lower()
        for other_id, other_name in names.get(row["workspace_id"], []):
            lowered = other_name.lower()
            if other_id == row["listing_id"] or len(lowered) < MIN_NAME or lowered in own:
                continue
            if lowered in rule_name:
                if (row["listing_id"], row["rule_id"], "may_belong_elsewhere") in kept:
                    break
                flags.append(_item(row, "may_belong_elsewhere",
                                   f"The price is named after “{other_name}”, a different listing in this workspace.",
                                   other_listing_name=other_name))
                break
    flags.sort(key=lambda f: (f["workspace_id"], f["listing_id"], f["rule_id"], f["flag"]))
    return flags


def by_workspace(flags: list[dict[str, Any]]) -> dict[int, int]:
    counts: dict[int, int] = {}
    for f in flags:
        counts[f["workspace_id"]] = counts.get(f["workspace_id"], 0) + 1
    return counts


def counts(conn: sqlite3.Connection) -> dict[str, Any]:
    """The numbers for make report."""
    flags = find_flags(conn)
    out: dict[str, Any] = {}
    for flag in FLAGS:
        items = [f for f in flags if f["flag"] == flag]
        out[flag] = {"items": len(items), "listings": len({f["listing_id"] for f in items}),
                     "rules": len({f["rule_id"] for f in items}),
                     "workspaces": len({f["workspace_id"] for f in items})}
    out["total"] = len(flags)
    out["workspaces"] = len({f["workspace_id"] for f in flags})
    return out
