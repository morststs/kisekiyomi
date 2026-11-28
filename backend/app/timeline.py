"""Google マップ タイムライン（端末保存形式）の解析。"""
import json
from dataclasses import dataclass
from datetime import datetime
from typing import Literal


@dataclass
class Visit:
    start: datetime
    end: datetime
    place_id: str
    semantic_type: str
    lat: float
    lng: float
    kind: Literal["visit", "trip"]
    activity_before: str | None = None
    activity_after: str | None = None
    distance_km: float | None = None


def parse_latlng(s: str) -> tuple[float, float]:
    a, b = s.replace("°", "").split(",")
    return float(a), float(b)


def _ts(s: str) -> datetime:
    return datetime.fromisoformat(s)


def load_visits(path: str) -> list[Visit]:
    with open(path, encoding="utf-8") as f:
        data = json.load(f)
    segs = sorted(
        (s for s in data.get("semanticSegments", []) if "visit" in s or "activity" in s or "timelineMemory" in s),
        key=lambda s: _ts(s["startTime"]),
    )

    visits: list[Visit] = []
    trips: list[tuple[dict, str]] = []
    last_activity: str | None = None
    for s in segs:
        if "activity" in s:
            last_activity = s["activity"].get("topCandidate", {}).get("type")
            if visits and visits[-1].activity_after is None and visits[-1].end <= _ts(s["startTime"]):
                visits[-1].activity_after = last_activity
            continue
        if "timelineMemory" in s:
            for d in s["timelineMemory"].get("trip", {}).get("destinations", []):
                pid = d.get("identifier", {}).get("placeId")
                if pid:
                    trips.append((s, pid))
            continue
        tc = s["visit"].get("topCandidate", {})
        pid = tc.get("placeId")
        if not pid:
            continue
        if visits and visits[-1].place_id == pid and visits[-1].activity_after is None:
            visits[-1].end = max(visits[-1].end, _ts(s["endTime"]))
            last_activity = None
            continue
        lat, lng = parse_latlng(tc.get("placeLocation", {}).get("latLng", "0°, 0°"))
        visits.append(
            Visit(_ts(s["startTime"]), _ts(s["endTime"]), pid, tc.get("semanticType", "UNKNOWN"),
                  lat, lng, "visit", activity_before=last_activity)
        )
        last_activity = None

    coords = {v.place_id: (v.lat, v.lng) for v in visits}
    out = list(visits)
    for s, pid in trips:
        lat, lng = coords.get(pid, (0.0, 0.0))
        out.append(Visit(_ts(s["startTime"]), _ts(s["endTime"]), pid, "UNKNOWN", lat, lng, "trip",
                         distance_km=s["timelineMemory"]["trip"].get("distanceFromOriginKms")))
    return out
