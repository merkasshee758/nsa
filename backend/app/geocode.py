"""Address lookup with OpenStreetMap Nominatim (free).

Results are cached in the database, so the same address is never looked up twice (Nominatim's rules allow
the results to be kept). The live service is asked at most once a second. Only the typed address is sent,
with a generic user agent: no business, owner or listing details.
Mapbox is not used here. Its geocoding results may not be stored, so it never sets coordinates.
"""

from __future__ import annotations

import json
import sqlite3
import threading
import time
import urllib.parse
import urllib.request
from typing import Any, Callable

from . import store

ENDPOINT = "https://nominatim.openstreetmap.org/search"
USER_AGENT = "NSA-Task-Force-listing-enricher/1.0"
MIN_INTERVAL_SECONDS = 1.0
ATTRIBUTION = "Search results © OpenStreetMap contributors (Nominatim)"

_lock = threading.Lock()
_last_request = 0.0


class LookupUnavailable(Exception):
    """The lookup service could not be reached. The message says so in plain words."""


def _live(query: str) -> list[dict[str, Any]]:
    """Ask the live service. Waits so that there is never more than one request a second."""
    global _last_request
    with _lock:
        wait = MIN_INTERVAL_SECONDS - (time.monotonic() - _last_request)
        if wait > 0:
            time.sleep(wait)
        _last_request = time.monotonic()
    params = urllib.parse.urlencode({"q": query, "format": "jsonv2", "limit": 5})
    request = urllib.request.Request(f"{ENDPOINT}?{params}", headers={"User-Agent": USER_AGENT, "Accept-Language": "en"})
    with urllib.request.urlopen(request, timeout=10) as response:
        rows = json.loads(response.read().decode("utf-8"))
    return [{"name": row.get("display_name", ""), "latitude": float(row["lat"]), "longitude": float(row["lon"])}
            for row in rows]


# Tests replace this with a fake, so no test ever reaches the network.
fetch: Callable[[str], list[dict[str, Any]]] = _live


def search(conn: sqlite3.Connection, query: str) -> dict[str, Any]:
    text = " ".join(query.split())
    if not text:
        raise ValueError("type an address to search for")
    key = text.lower()
    cached = conn.execute("SELECT results_json FROM geocode_cache WHERE query_key = ?", (key,)).fetchone()
    if cached is not None:
        return {"results": json.loads(cached[0]), "cached": True, "attribution": ATTRIBUTION}
    try:
        results = fetch(text)
    except (OSError, ValueError, KeyError) as error:
        store.insert(conn, "activity_log", {
            "created_local": store.local_now(), "created_utc": store.utc_now(), "action": "address lookup",
            "message": f"address lookup for '{text}' failed: the lookup service could not be reached",
            "is_error": 1,
        })
        conn.commit()
        raise LookupUnavailable("the address lookup is not reachable right now. Try again in a minute, or type the coordinates") from error
    conn.execute("INSERT INTO geocode_cache (query_key, query, results_json, fetched_utc) VALUES (?, ?, ?, ?)",
                 (key, text, json.dumps(results), store.utc_now()))
    conn.commit()
    return {"results": results, "cached": False, "attribution": ATTRIBUTION}
