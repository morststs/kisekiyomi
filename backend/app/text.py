"""検索用文章と、日本語全文検索のための bigram 化。"""
import re
from dataclasses import dataclass, field

from app.timeline import Visit

UNKNOWN_PLACE = "不明な場所"

ACTIVITY_JA = {
    "IN_PASSENGER_VEHICLE": "車", "IN_TRAIN": "電車", "WALKING": "徒歩", "IN_SUBWAY": "地下鉄",
    "IN_BUS": "バス", "FLYING": "飛行機", "CYCLING": "自転車", "MOTORCYCLING": "バイク", "RUNNING": "ランニング",
}
SEMANTIC_JA = {"INFERRED_HOME": "自宅", "HOME": "自宅", "INFERRED_WORK": "職場", "WORK": "職場"}
WEEKDAYS = "月火水木金土日"


@dataclass
class Place:
    place_id: str
    name: str
    address: str
    prefecture: str
    city: str
    types: list[str] = field(default_factory=list)
    type_label: str | None = None
    lat: float = 0.0
    lng: float = 0.0
    status: str = "OK"


def _date(v: Visit) -> str:
    s = v.start
    return f"{s.year}年{s.month}月{s.day}日({WEEKDAYS[s.weekday()]}) {s:%H:%M}〜{v.end:%H:%M}"


def visit_text(v: Visit, p: Place) -> str:
    if v.kind == "trip":
        km = f"（自宅から{v.distance_km:g}km）" if v.distance_km is not None else ""
        return f"旅行: {_date(v)} {p.name}{km} {p.address}".rstrip()
    label = f"（{p.type_label}）" if p.type_label else ""
    parts = [_date(v), f"{p.name}{label}{p.address}"]
    if v.semantic_type in SEMANTIC_JA:
        parts.append(SEMANTIC_JA[v.semantic_type])
    acts = [ACTIVITY_JA.get(a, a) for a in (v.activity_before, v.activity_after) if a]
    if acts:
        parts.append("前後の移動: " + "、".join(dict.fromkeys(acts)))
    return " ".join(parts)


_TOKEN = re.compile(r"[0-9A-Za-z]+|[^\s\W0-9A-Za-z_]+")


def bigrams(s: str) -> str:
    out: list[str] = []
    for tok in _TOKEN.findall(s):
        if tok.isascii() or len(tok) == 1:
            out.append(tok)
        else:
            out.extend(tok[i:i + 2] for i in range(len(tok) - 1))
    return " ".join(out)
