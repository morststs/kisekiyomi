"""Google Places API (New) による placeId → 地名の解決（DuckDB に保存して再利用）。"""
import time
from collections.abc import Callable

import duckdb
import httpx

from app.text import UNKNOWN_PLACE, Place

URL = "https://places.googleapis.com/v1/places/{}"
FIELD_MASK = "id,displayName,formattedAddress,addressComponents,types,primaryTypeDisplayName,location"
MAX_RETRIES = 3


def _component(comps: list[dict], *types: str) -> str:
    for t in types:
        for c in comps:
            if t in c.get("types", []):
                return c.get("longText", "")
    return ""


def fetch_place(client: httpx.Client, api_key: str, place_id: str,
                sleep: Callable[[float], None] = time.sleep) -> Place:
    headers = {"X-Goog-Api-Key": api_key, "X-Goog-FieldMask": FIELD_MASK}
    status = "ERROR"
    for attempt in range(MAX_RETRIES + 1):
        try:
            r = client.get(URL.format(place_id), params={"languageCode": "ja"}, headers=headers, timeout=20)
        except httpx.HTTPError:
            r = None
        if r is not None and r.status_code == 200:
            d = r.json()
            comps = d.get("addressComponents", [])
            loc = d.get("location", {})
            return Place(
                place_id=place_id,
                name=d.get("displayName", {}).get("text") or UNKNOWN_PLACE,
                address=d.get("formattedAddress", ""),
                prefecture=_component(comps, "administrative_area_level_1"),
                city=_component(comps, "locality", "administrative_area_level_2"),
                types=d.get("types", []),
                type_label=d.get("primaryTypeDisplayName", {}).get("text"),
                lat=loc.get("latitude", 0.0), lng=loc.get("longitude", 0.0), status="OK",
            )
        if r is not None and r.status_code in (400, 404):
            status = "NOT_FOUND"
            break
        if r is not None and r.status_code not in (429,) and r.status_code < 500:
            status = f"HTTP_{r.status_code}"
            break
        if attempt < MAX_RETRIES:
            sleep(2 ** attempt)
    return Place(place_id, UNKNOWN_PLACE, "", "", "", [], None, 0.0, 0.0, status)


def _load(con: duckdb.DuckDBPyConnection) -> dict[str, Place]:
    rows = con.execute(
        "SELECT place_id, name, address, prefecture, city, types, type_label, lat, lng, status FROM places"
    ).fetchall()
    return {r[0]: Place(*r[:5], list(r[5] or []), *r[6:]) for r in rows}


def resolve_places(con: duckdb.DuckDBPyConnection, client: httpx.Client, api_key: str,
                   place_ids: set[str], retry_failed: bool = False,
                   on_progress: Callable[[int, int], None] | None = None) -> dict[str, Place]:
    cached = _load(con)
    todo = sorted(pid for pid in place_ids
                  if pid not in cached or (retry_failed and cached[pid].status != "OK"))
    for i, pid in enumerate(todo, 1):
        p = fetch_place(client, api_key, pid)
        con.execute(
            "INSERT OR REPLACE INTO places (place_id, name, address, prefecture, city, types, type_label,"
            " lat, lng, status, fetched_at) VALUES (?,?,?,?,?,?,?,?,?,?, now())",
            [p.place_id, p.name, p.address, p.prefecture, p.city, p.types, p.type_label, p.lat, p.lng, p.status],
        )
        cached[pid] = p
        if on_progress:
            on_progress(i, len(todo))
    return {pid: cached[pid] for pid in place_ids if pid in cached}
