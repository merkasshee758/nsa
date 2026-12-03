"""Report on listings whose links are missing from a scrape file.

Run it with:  make report FILE=path/to/file.json

It only reads the file and prints counts. It links nothing.

A link is "obvious" when a plain rule would pick it without a human choice:
- price rule or cancellation policy: the workspace has exactly one rule of that kind,
  or a rule of that kind has the listing's name inside its own name.
- resource: the workspace has exactly one listing and one resource, or a resource has the
  listing's name inside its own name.
Names are compared ignoring case and extra spaces.
"""

from __future__ import annotations

import json
import re
import sqlite3
import sys
import tempfile
from collections import Counter
from pathlib import Path
from typing import Any

from . import bulk, db, editor, importer, scoring


def _normal(text: Any) -> str:
    return re.sub(r"\s+", " ", str(text or "").casefold()).strip()


def _all_resources(resources: list[dict[str, Any]]) -> list[dict[str, Any]]:
    found: list[dict[str, Any]] = []
    for resource in resources:
        found.append(resource)
        found.extend(_all_resources(resource.get("spaces") or []))
    return found


def analyse(data: dict[str, Any]) -> dict[str, Any]:
    stats: Counter = Counter()
    obvious: Counter = Counter()
    listings_total = 0
    for workspace in data.get("workspaces", []):
        rules = {rule["id"]: rule for rule in workspace.get("rules", []) if "id" in rule}
        resources = _all_resources(workspace.get("resources", []))
        resource_ids = {r.get("id") for r in resources}
        listings = workspace.get("listings", [])
        pricing = [r for r in workspace.get("rules", []) if r.get("type") == "pricing"]
        cancellation = [r for r in workspace.get("rules", []) if r.get("subtype") == "cancellation"]
        for listing in listings:
            listings_total += 1
            name = _normal(listing.get("name"))
            ids = listing.get("rule_ids") or []
            linked = [rules[i] for i in ids if i in rules]
            if any(i not in rules for i in ids):
                stats["rule_ids naming a rule that is not in the workspace"] += 1
            composition_ids = [i for slot in listing.get("composition") or []
                               for i in (slot.get("resource_ids") or [])]
            if any(i not in resource_ids for i in composition_ids):
                stats["composition naming a resource that is not in the workspace"] += 1

            def named(rule_list: list[dict[str, Any]]) -> bool:
                return bool(name) and any(name in _normal(r.get("name")) for r in rule_list)

            if not any(r.get("type") == "pricing" for r in linked):
                stats["no price on this listing"] += 1
                if len(pricing) == 1 or named(pricing):
                    obvious["no price on this listing"] += 1
            if not any(i in resource_ids for i in composition_ids):
                stats["no villa, car or boat added"] += 1
                if (len(listings) == 1 and len(resources) == 1) or (
                        bool(name) and any(name in _normal(r.get("name")) for r in resources)):
                    obvious["no villa, car or boat added"] += 1
            if not any(r.get("subtype") == "cancellation" for r in linked):
                stats["no cancellation policy on this listing"] += 1
                if len(cancellation) == 1 or named(cancellation):
                    obvious["no cancellation policy on this listing"] += 1
    return {"listings": listings_total, "stats": stats, "obvious": obvious}


def format_table(result: dict[str, Any]) -> str:
    rows = [("Missing link", "Listings", "Obvious")]
    for label in ("no price on this listing", "no villa, car or boat added", "no cancellation policy on this listing"):
        rows.append((label, str(result["stats"][label]), str(result["obvious"][label])))
    width = max(len(row[0]) for row in rows)
    lines = [f"Listings in file: {result['listings']}", ""]
    for label, count, obvious in rows:
        lines.append(f"{label:<{width}}  {count:>8}  {obvious:>8}")
    extra = [k for k in result["stats"] if k.startswith(("rule_ids", "composition"))]
    if extra:
        lines.append("")
        for key in extra:
            lines.append(f"{key}: {result['stats'][key]}")
    lines.append("")
    lines.append("Obvious = one rule or resource of that kind in the workspace, or the name matches.")
    return "\n".join(lines)


BUCKETS = [("0 to 24%", 0, 24), ("25 to 49%", 25, 49), ("50 to 74%", 50, 74), ("75 to 99%", 75, 99),
           ("100%", 100, 100)]


# The items that matter for a bookable listing, shown per type in the report.
BOOKABLE_ITEMS = [
    ("No price yet", "no price"),
    ("No cancellation policy", "no cancel"),
    ("No photo", "no photo"),
    ("No owner email or phone", "no contact"),
    ("No map coordinates", "no coords"),
]
PRICE_LINKED = """EXISTS (SELECT 1 FROM relationships r JOIN rules ru
    ON ru.workspace_id = r.workspace_id AND ru.external_id = r.target_external_id
    WHERE r.workspace_id = l.workspace_id AND r.source_type = 'listing'
    AND r.source_external_id = l.external_id AND r.target_type = 'rule' AND ru.type = 'pricing')"""


def bookable_by_type(conn: sqlite3.Connection) -> list[dict[str, Any]]:
    """Per type: bookable and not bookable counts, the not bookable ones with no price rule linked,
    and for bookable listings how many are missing each important item."""
    rows = conn.execute(
        f"SELECT COALESCE(l.listing_type, '(none)') AS type, l.is_bookable AS bookable, "
        f"l.is_bookable_guessed AS guessed, "
        f"l.missing_json AS missing, {PRICE_LINKED} AS has_price FROM listings l").fetchall()
    summary: dict[str, dict[str, Any]] = {}
    for row in rows:
        entry = summary.setdefault(row["type"], {
            "type": row["type"], "listings": 0, "bookable": 0, "not_bookable": 0,
            "not_bookable_no_price": 0, "guessed_bookable": 0, "missing": Counter()})
        entry["listings"] += 1
        if row["bookable"]:
            entry["bookable"] += 1
            entry["guessed_bookable"] += 1 if row["guessed"] else 0
            missing = json.loads(row["missing"] or "[]")
            for label, _short in BOOKABLE_ITEMS:
                if label in missing:
                    entry["missing"][label] += 1
        else:
            entry["not_bookable"] += 1
            if not row["has_price"]:
                entry["not_bookable_no_price"] += 1
    return sorted(summary.values(), key=lambda e: (-e["listings"], e["type"]))


def format_by_type(rows: list[dict[str, Any]]) -> str:
    header = (f"{'Type':<18}{'Listings':>9}{'Bookable':>10}{'Not book.':>11}{'Not book. no price':>20}"
              f"{'Bookable guessed':>20}"
              + "".join(f"{'Book. ' + short:>20}" for _label, short in BOOKABLE_ITEMS))
    lines = ["Bookable listings by type (bookable ones: how many are missing each item)", header]
    for e in rows:
        lines.append(f"{e['type']:<18}{e['listings']:>9}{e['bookable']:>10}{e['not_bookable']:>11}"
                     f"{e['not_bookable_no_price']:>20}{e['guessed_bookable']:>20}"
                     + "".join(f"{e['missing'][label]:>20}" for label, _short in BOOKABLE_ITEMS))
    return "\n".join(lines)


def score_report(path: Path, standard_access: bool = False, photo_sources: tuple[str, ...] = ()) -> dict[str, Any]:
    """Import the file into a temporary database (the real one is not touched) and summarise the scores.

    standard_access=True first adds the standard public access policy in that temporary database.
    """
    with tempfile.TemporaryDirectory() as folder:
        conn = db.connect(Path(folder) / "report.sqlite")
        try:
            for domain in photo_sources:  # the temporary database starts with no approved sources
                editor.add_approved_source(conn, domain)
            job = importer.import_file(conn, path)
            if standard_access:
                bulk.apply_standard_access(conn, job.import_id)
            rows = conn.execute("SELECT status, score, missing_json FROM listings").fetchall()
            bookable = conn.execute("SELECT COUNT(*) FROM listings WHERE is_bookable = 1").fetchone()[0]
            bookable_guessed = conn.execute(
                "SELECT COUNT(*) FROM listings WHERE is_bookable_guessed = 1").fetchone()[0]
            workspaces = conn.execute("SELECT COUNT(*) FROM workspaces").fetchone()[0]
            by_type = bookable_by_type(conn)
            guessed = conn.execute(
                "SELECT listing_type, COUNT(*) AS n FROM listings WHERE type_guessed = 1 GROUP BY listing_type "
                "ORDER BY n DESC, listing_type").fetchall()
        finally:
            conn.close()
    missing: Counter = Counter()
    for row in rows:
        missing.update(json.loads(row["missing_json"] or "[]"))
    scores = [row["score"] or 0 for row in rows]
    buckets = []
    for label, low, high in BUCKETS:
        buckets.append((label, sum(1 for s in scores if low <= s <= high)))
    return {
        "listings": len(rows),
        "workspaces": workspaces,
        "ready": sum(1 for row in rows if row["status"] == "ready"),
        "average": round(sum(scores) / len(scores)) if scores else 0,
        "buckets": buckets,
        "top_missing": missing.most_common(10),
        "guessed_types": [(row["listing_type"], row["n"]) for row in guessed],
        "bookable": bookable,
        "bookable_guessed": bookable_guessed,
        "by_type": by_type,
        "import_errors": job.errors,
    }


def format_scores(summary: dict[str, Any], title: str = "Completeness score") -> str:
    lines = [
        title,
        "",
        f"Listings ready (every required item filled): {summary['ready']} of {summary['listings']}",
        f"Average listing score: {summary['average']}%",
        f"Workspaces: {summary['workspaces']}",
        f"Bookable listings: {summary['bookable']} (of which guessed from type: {summary['bookable_guessed']}), "
        f"not bookable: {summary['listings'] - summary['bookable']}",
        "",
        f"{'Score':<12}{'Listings':>10}",
    ]
    for label, count in summary["buckets"]:
        lines.append(f"{label:<12}{count:>10}")
    lines += ["", "10 most common missing items", f"{'Item':<70}{'Listings':>10}"]
    for text, count in summary["top_missing"]:
        lines.append(f"{text:<70}{count:>10}")
    guessed = summary["guessed_types"]
    lines += ["", f"Guessed types (listings whose type was worked out, not chosen): {sum(n for _, n in guessed)}"]
    lines.append(f"{'Guessed type':<30}{'Listings':>10}")
    for slug, count in guessed:
        lines.append(f"{slug:<30}{count:>10}")
    lines += ["", "Price units with no matching frequency yet (no file can meet them):",
              "  " + ", ".join(sorted(u for u, f in scoring.FREQUENCY_FOR_UNIT.items() if f is None)),
              "Menu-priced listings need no price rule (not a missing item)."]
    return "\n".join(lines)


def price_check_report(path: Path) -> dict[str, Any]:
    """Import the file into a temporary database and count the price check flags. The real database is not touched."""
    from . import price_check
    with tempfile.TemporaryDirectory() as folder:
        conn = db.connect(Path(folder) / "price-check.sqlite")
        try:
            importer.import_file(conn, path)
            return price_check.counts(conn)
        finally:
            conn.close()


def format_price_check(counts: dict[str, Any]) -> str:
    """The price check lines of make report. Weekly prices are flagged as importer-unsafe."""
    from . import price_check
    lines = ["Price check (nothing is changed by this report)"]
    for flag in price_check.FLAGS:
        c = counts[flag]
        unsafe = "  [importer-unsafe]" if flag in price_check.UNSAFE_FLAGS else ""
        # One item is one link: a listing that carries one price. A price can be on many listings.
        lines.append(f"  {price_check.FLAG_TITLES[flag]}: {c['items']:,} links (one per listing and price), "
                     f"covering {c['listings']:,} listings and {c['rules']:,} different prices, "
                     f"in {c['workspaces']} workspaces{unsafe}")
    lines.append(f"  Open flags in total: {counts['total']} across {counts['workspaces']} workspaces")
    return "\n".join(lines)


def main(argv: list[str]) -> int:
    """make report FILE=path.json [ACCESS=1]: with ACCESS=1 the report also shows the file after the
    standard access policy is added (in a temporary database)."""
    flags = [a for a in argv[1:] if a.startswith("--")]
    files = [a for a in argv[1:] if not a.startswith("--")]
    if len(files) != 1 or set(flags) - {"--standard-access"}:
        print("usage: make report FILE=path/to/file.json [ACCESS=1]", file=sys.stderr)
        return 2
    path = Path(files[0])
    data = json.loads(path.read_text(encoding="utf-8"))
    print(format_table(analyse(data)))
    print()
    before = score_report(path)
    print(format_scores(before, "Completeness score (before)"))
    print()
    print(format_by_type(before["by_type"]))
    print()
    print(format_price_check(price_check_report(path)))
    if "--standard-access" in flags:
        print()
        print(format_scores(score_report(path, standard_access=True),
                            "Completeness score (after the standard access policy is added)"))
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
