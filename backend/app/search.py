"""期間・地域で絞り込み、ベクトル類似と BM25（bigram）を RRF で統合する検索。"""
from datetime import date

import duckdb
from pydantic import BaseModel

from app.llm import Embedder
from app.text import bigrams

RRF_K = 60
VECTOR_TOP = 200
MAPS_URL = "https://www.google.com/maps/place/?q=place_id:{}"


class Query(BaseModel):
    date_from: date | None = None
    date_to: date | None = None
    area_keywords: list[str] = []
    place_keywords: list[str] = []
    semantic_query: str


class Hit(BaseModel):
    id: str
    kind: str
    start: str
    end: str
    name: str
    address: str
    place_id: str
    maps_url: str
    text: str
    score: float


Where = tuple[str, list]


def _where(q: Query, with_area: bool) -> Where:
    conds, params = [], []
    if q.date_from:
        conds.append("substr(v.start_local, 1, 10) >= ?")
        params.append(q.date_from.isoformat())
    if q.date_to:
        conds.append("substr(v.start_local, 1, 10) <= ?")
        params.append(q.date_to.isoformat())
    areas = [a for a in q.area_keywords if a.strip()]
    if with_area and areas:
        ors = []
        for a in areas:
            # 都道府県・市区町村は前方一致（「京都」が「東京都」に一致しないように）。
            # 住所の部分一致は町名など向けだが、都道府県名の途中に含まれる場合は除く。
            ors.append("(p.prefecture LIKE ? OR p.city LIKE ? OR p.name LIKE ?"
                       " OR (p.address LIKE ? AND NOT coalesce(p.prefecture, '') LIKE ?))")
            params += [f"{a}%", f"{a}%", f"%{a}%", f"%{a}%", f"_%{a}%"]
        conds.append("(" + " OR ".join(ors) + ")")
    return (" AND ".join(conds) or "TRUE"), params


FROM = "FROM visits v LEFT JOIN places p USING (place_id)"


def _count(con, w: Where) -> int:
    return con.execute(f"SELECT count(*) {FROM} WHERE {w[0]}", w[1]).fetchone()[0]


def _rank(con: duckdb.DuckDBPyConnection, embedder: Embedder, q: Query, w: Where | None) -> list[str]:
    cond, params = w or ("TRUE", [])
    dim = con.execute("SELECT array_length(embedding) FROM visits LIMIT 1").fetchone()[0]
    vec = embedder.embed([q.semantic_query])[0]
    vec_ids = [r[0] for r in con.execute(
        f"SELECT v.id {FROM} WHERE {cond} ORDER BY array_cosine_distance(v.embedding, ?::FLOAT[{dim}]) LIMIT ?",
        params + [vec, VECTOR_TOP]).fetchall()]

    terms = " ".join(q.place_keywords + q.area_keywords) or q.semantic_query
    bm = bigrams(terms)
    bm_ids: list[str] = []
    if bm:
        bm_ids = [r[0] for r in con.execute(
            f"SELECT id FROM (SELECT v.id, fts_main_visits.match_bm25(v.id, ?) AS s {FROM} WHERE {cond})"
            " WHERE s IS NOT NULL ORDER BY s DESC LIMIT ?", [bm] + params + [VECTOR_TOP]).fetchall()]

    score: dict[str, float] = {}
    for ids in (vec_ids, bm_ids):
        for rank, i in enumerate(ids, 1):
            score[i] = score.get(i, 0.0) + 1.0 / (RRF_K + rank)
    return sorted(score, key=lambda i: -score[i])


def search(con: duckdb.DuckDBPyConnection, embedder: Embedder, q: Query, limit: int = 30) -> list[Hit]:
    w = _where(q, with_area=True)
    if q.area_keywords and _count(con, w) == 0:
        w = _where(q, with_area=False)  # 地域名が住所に一致しない（例: 「関西」）ときは順位付けに任せる
    if _count(con, w) == 0:
        return []
    ranked = _rank(con, embedder, q, w)[:limit]
    if not ranked:
        return []
    score = {i: 1.0 / n for n, i in enumerate(ranked, 1)}
    rows = con.execute(
        f"SELECT v.id, v.kind, v.start_local, v.end_local, coalesce(p.name, '不明な場所'), coalesce(p.address, ''),"
        f" v.place_id, v.text {FROM} WHERE v.id IN (SELECT unnest(?)) ORDER BY v.start_ts", [ranked]).fetchall()
    return [Hit(id=r[0], kind=r[1], start=r[2], end=r[3], name=r[4], address=r[5], place_id=r[6],
                maps_url=MAPS_URL.format(r[6]), text=r[7], score=score[r[0]]) for r in rows]
