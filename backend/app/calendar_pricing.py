"""Calendar and pricing: each day's price, worked out from the team's rules.

Every price is a pricing rule linked to the listing. Its role is kept in price_scope:
- default: no dates and no weekdays. The price for any day nothing else covers.
- weekend: the days of the week it applies to (applicable_week_days).
- season: a fixed price from first day to last day, inclusive.
- dates: a fixed price for the days chosen on the calendar.
When more than one price covers a day, the most specific wins: dates, then season, then weekend, then default.
If two prices at the same level cover one day, the day gets a warning.
"""

from __future__ import annotations

import calendar as month_calendar
import uuid
from datetime import date
from typing import Any

from . import editor, price_check, store

LEVELS = {"default": 0, "weekend": 1, "season": 2, "dates": 3}
CANCELLATION_LEVELS = ("flexible", "moderate", "strict")


def is_weekly(rule: Any) -> bool:
    """A weekly rate: named weekly and stored as one flat charge. It is not a nightly price."""
    return rule["type"] == "pricing" and rule["frequency"] == "flat" and price_check.is_weekly(rule["name"])


def scope_of(rule: Any) -> str | None:
    """The role of a price, or None when the rule is not a calendar price (fees, policies, availability).

    A flat charge is never a nightly price: it is a weekly rate (listed on its own) or a one-off fee.
    """
    if rule["type"] != "pricing" or rule["price_kind"] == "fee" or rule["frequency"] == "flat":
        return None
    if rule["price_scope"]:
        return rule["price_scope"]
    if rule["season_start"] or rule["season_end"]:
        return "season"
    if rule["applicable_week_days"]:
        return "weekend"
    return "default"


def _linked(conn: Any, row: Any) -> list[Any]:
    return conn.execute(
        "SELECT r.id AS link_id, ru.* FROM relationships r JOIN rules ru "
        "ON ru.workspace_id = r.workspace_id AND ru.external_id = r.target_external_id "
        "WHERE r.workspace_id = ? AND r.source_type = 'listing' AND r.source_external_id = ? "
        "AND r.target_type = 'rule' ORDER BY ru.id", (row["workspace_id"], row["external_id"])).fetchall()


def _days(text: str | None) -> list[str]:
    return [d.strip().lower() for d in (text or "").split(",") if d.strip()]


def _covers(rule: Any, scope: str, day: date) -> bool:
    iso = day.isoformat()
    if scope in ("season", "dates"):
        return bool(rule["season_start"] and rule["season_end"]) and rule["season_start"] <= iso <= rule["season_end"]
    if scope == "weekend":
        return editor.WEEKDAY_NAMES[day.weekday()] in _days(rule["applicable_week_days"])
    return True


def _blocked(rule: Any, iso: str) -> bool:
    return bool(rule["blocked_start"] and rule["blocked_end"] and rule["blocked_start"] <= iso <= rule["blocked_end"])


def _price(rule: Any) -> dict[str, Any]:
    return {"id": rule["id"], "link_id": rule["link_id"], "name": rule["name"],
            "amount": editor._money(rule["value_cents"]), "frequency": rule["frequency"],
            "min_days": rule["min_days"], "max_days": rule["max_days"], "days": rule["applicable_week_days"],
            "start": rule["season_start"], "end": rule["season_end"]}


def _stay(rule: Any) -> dict[str, Any] | None:
    """The minimum and maximum nights, from the default price or else an availability rule."""
    if rule is None:
        return None
    return {"min_days": rule["min_days"], "max_days": rule["max_days"]}


def month(conn: Any, listing_id: int, year: int, month_no: int) -> dict[str, Any]:
    """Every day of one month, with its price, source, warnings and blocks; plus the settings behind them."""
    if not 1 <= month_no <= 12:
        raise editor.EditError("the month must be between 1 and 12")
    row = editor._listing(conn, listing_id)
    rules = _linked(conn, row)
    today = date.today()
    prices = [(r, scope_of(r)) for r in rules if scope_of(r) is not None and r["value_cents"] is not None]
    blocks = [r for r in rules if r["blocked_start"] and r["blocked_end"]]
    cancellations = [r for r in rules if editor.is_dated_cancellation(r)]

    weekly = [r for r in rules if is_weekly(r) and r["value_cents"] is not None]
    weekly_dated = [r for r in weekly if r["season_start"] and r["season_end"]]
    stay_prices = [r for r in rules if r["type"] == "pricing" and r["price_kind"] == "rate"
                   and r["frequency"] == "flat" and not is_weekly(r) and r["value_cents"] is not None]
    stay_rule = next((r for r in rules if r["type"] == "availability" and (r["min_days"] or r["max_days"])), None)
    days = []
    for number in range(1, month_calendar.monthrange(year, month_no)[1] + 1):
        day = date(year, month_no, number)
        covering = [(r, s) for r, s in prices if _covers(r, s, day)]
        top = max((LEVELS[s] for _, s in covering), default=None)
        winners = [(r, s) for r, s in covering if LEVELS[s] == top] if covering else []
        # A weekly rate covering this day with no nightly price. Shown as "per week", never divided into nights.
        covering_weekly = [r for r in weekly_dated if r["season_start"] <= day.isoformat() <= r["season_end"]]
        best = min(covering_weekly, key=lambda r: r["value_cents"]) if covering_weekly else None
        cancel = next((r for r in cancellations if r["season_start"] and r["season_end"]
                       and r["season_start"] <= day.isoformat() <= r["season_end"]), None)
        days.append({
            "date": day.isoformat(),
            "price": editor._money(winners[0][0]["value_cents"]) if winners else None,
            "source": winners[0][1] if winners else None,
            "rule_id": winners[0][0]["id"] if winners else None,
            "blocked": any(_blocked(b, day.isoformat()) for b in blocks),
            "past": day < today,
            "warning": len(winners) > 1,
            "cancellation": cancel["value_text"] if cancel else None,
            "weekly": None if best is None else {
                "amount": editor._money(best["value_cents"]), "count": len(covering_weekly),
                "start": best["season_start"], "end": best["season_end"]},
        })

    seasons = sorted([r for r, s in prices if s == "season"], key=lambda r: (r["season_start"], r["id"]))
    dates = [r for r, s in prices if s == "dates"]
    default = next((r for r, s in prices if s == "default"), None)
    weekend = next((r for r, s in prices if s == "weekend"), None)
    return {
        "year": year, "month": month_no, "today": today.isoformat(),
        "unit": (default["frequency"] if default else None) or "per_night",
        "days": days,
        "default": _price(default) if default else None,
        "weekend": _price(weekend) if weekend else None,
        "seasons": [{**_price(r), "color": i} for i, r in enumerate(seasons)],
        "dates": [_price(r) for r in dates],
        "weekly": [_price(r) for r in weekly],
        "stay_prices": [_price(r) for r in stay_prices],
        "stay": _stay(default or stay_rule),
        "blocks": [{"link_id": b["link_id"], "id": b["id"], "start": b["blocked_start"], "end": b["blocked_end"]}
                   for b in blocks],
        "cancellations": [{"link_id": c["link_id"], "id": c["id"], "level": c["value_text"],
                           "start": c["season_start"], "end": c["season_end"]} for c in cancellations],
    }


def _find(rules: list[Any], scope: str, start: str | None = None, end: str | None = None) -> Any:
    for rule in rules:
        if scope_of(rule) == scope and (start is None or (rule["season_start"] == start and rule["season_end"] == end)):
            return rule
    return None


def change(conn: Any, listing_id: int, action: str, values: dict[str, Any]) -> dict[str, Any]:
    """One calendar change: a default, weekend or dates price, a season for dates, blocks, settings or a cancellation."""
    row = editor._listing(conn, listing_id)
    rules = _linked(conn, row)

    if action == "default_price":
        found = _find(rules, "default")
        if found is None:
            return editor.add_price_rule(conn, listing_id, values.get("amount"), "per_night", name="Default price",
                                         scope="default")
        return editor.edit_rule(conn, listing_id, found["id"], {"amount": values.get("amount")})

    if action == "weekend_price":
        days = editor.week_days_text(values.get("days") or "friday,saturday")
        if days is None:
            raise editor.EditError("choose the days the weekend price applies to")
        found = _find(rules, "weekend")
        if found is None:
            return editor.add_price_rule(conn, listing_id, values.get("amount"), "per_night", name="Weekend price",
                                         scope="weekend", week_days=days)
        return editor.edit_rule(conn, listing_id, found["id"],
                                {"amount": values.get("amount"), "applicable_week_days": days})

    if action == "dates_price":
        start, end = _range(values)
        found = _find(rules, "dates", start, end)
        if found is None:
            default = _find(rules, "default")
            amount = values.get("amount", editor._money(default["value_cents"]) if default else None)
            return editor.add_price_rule(conn, listing_id, amount, "per_night",
                                         name="Price for these dates", scope="dates",
                                         season_start=start, season_end=end,
                                         min_days=values.get("min_days"))
        changes = {key: values[key] for key in ("amount", "min_days") if key in values}
        return editor.edit_rule(conn, listing_id, found["id"], changes)

    if action == "apply_season":
        start, end = _range(values)
        season = next((r for r in rules if scope_of(r) == "season" and r["id"] == int(values.get("rule_id", 0))), None)
        if season is None:
            raise editor.EditError("that season is not on this listing")
        if _find(rules, "dates", start, end) is not None:
            raise editor.EditError("these days already have a price for their own dates; remove it first")
        return editor.add_price_rule(conn, listing_id, editor._money(season["value_cents"]), season["frequency"] or "per_night",
                                     name=season["name"], scope="dates", season_start=start, season_end=end,
                                     min_days=season["min_days"])

    if action == "remove_season":
        start, end = _range(values)
        found = _find(rules, "dates", start, end)
        if found is None:
            raise editor.EditError("no price is set for exactly these days")
        return editor.unlink_rule(conn, listing_id, found["link_id"])

    if action == "default_settings":
        found = _find(rules, "default")
        if found is None:
            raise editor.EditError("set the default price first, then its settings")
        return editor.edit_rule(conn, listing_id, found["id"], {"min_days": values.get("min_days"),
                                                                "max_days": values.get("max_days")})

    if action == "cancellation":
        start, end = _range(values)
        level = str(values.get("level") or "")
        if level not in CANCELLATION_LEVELS:
            raise editor.EditError("the cancellation policy must be Flexible, Moderate or Strict")
        external = f"me_{uuid.uuid4().hex[:10]}"
        label = f"Cancellation {start} to {end}"

        def action_cancel(ops: Any) -> None:
            ops.insert("rules", {
                "workspace_id": row["workspace_id"], "external_id": external, "name": label, "type": "policy",
                "subtype": "cancellation", "value_text": level, "season_start": start, "season_end": end,
                "created_utc": store.utc_now(), "updated_utc": store.utc_now()})
            ops.insert("relationships", editor._link_values(row, external))

        return editor._change(conn, listing_id, f"cancellation for {start} to {end}: {level}", action_cancel)

    if action == "remove_cancellation":
        link_id = int(values.get("link_id", 0))
        if not any(r["link_id"] == link_id and editor.is_dated_cancellation(r) for r in rules):
            raise editor.EditError("that cancellation policy for certain dates is not on this listing")
        return editor.unlink_rule(conn, listing_id, link_id)

    if action == "blocked":
        start, end = _range(values)
        return editor.add_blocked_dates(conn, listing_id, start, end)

    if action == "unblock":
        link_id = int(values.get("link_id", 0))
        return editor.unlink_rule(conn, listing_id, link_id)

    raise editor.EditError(f"'{action}' is not a calendar change")


def _range(values: dict[str, Any]) -> tuple[str, str]:
    start = editor._date(values.get("start"), "The first day")
    end = editor._date(values.get("end"), "The last day")
    if start is None or end is None:
        raise editor.EditError("choose the first and the last day")
    editor._check_range(start, end, "these days")
    return start, end
