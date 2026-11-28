"""取り込み: timeline.json → 地名解決 → 文章化 → 埋め込み → DuckDB（ベクトル列 + fts）。

使い方: python -m app.ingest [--retry-failed]
"""
import argparse
import hashlib
import json
import os
import sys
import tempfile
import time
from dataclasses import dataclass

import httpx

from app import db
from app.config import Settings, get_settings
from app.llm import Embedder, LMStudioEmbedder
from app.places import resolve_places
from app.text import UNKNOWN_PLACE, Place, bigrams, visit_text
from app.timeline import load_visits


@dataclass
class IngestStats:
    visits: int
    places_fetched: int
    places_failed: int
    embedded: int
    seconds: float


def _fail(msg: str) -> None:
    print(msg, file=sys.stderr)
    raise SystemExit(1)


def _previous_embeddings(con) -> dict[str, list[float]]:
    exists = con.execute(
        "SELECT count(*) FROM information_schema.tables WHERE table_name = 'visits'").fetchone()[0]
    if not exists:
        return {}
    return {h: e for h, e in con.execute(
        "SELECT text_hash, embedding FROM visits WHERE embedding IS NOT NULL").fetchall()}


COLUMNS = ["id", "kind", "start_ts", "end_ts", "start_local", "end_local", "place_id", "semantic_type",
           "lat", "lng", "text", "text_bigram", "text_hash"]


def _bulk_insert(con, rows: list[list], emb: dict[str, list[float]], dim: int) -> None:
    """executemany はベクトル列だと1行あたり約0.1秒かかるため、NDJSON を一時ファイル経由で一括投入する。"""
    with tempfile.NamedTemporaryFile("w", suffix=".ndjson", encoding="utf-8", delete=False) as f:
        for r in rows:
            d = dict(zip(COLUMNS, r))
            d["start_ts"], d["end_ts"] = d["start_ts"].isoformat(), d["end_ts"].isoformat()
            d["embedding"] = emb[d["text_hash"]]
            f.write(json.dumps(d, ensure_ascii=False) + "\n")
        path = f.name
    try:
        cols = {c: "VARCHAR" for c in COLUMNS} | {"lat": "DOUBLE", "lng": "DOUBLE", "embedding": "DOUBLE[]"}
        spec = ", ".join(f"{c}: '{t}'" for c, t in cols.items())
        con.execute(
            f"INSERT INTO visits SELECT id, kind, start_ts::TIMESTAMPTZ, end_ts::TIMESTAMPTZ, start_local, end_local,"
            f" place_id, semantic_type, lat, lng, text, text_bigram, text_hash, embedding::FLOAT[{dim}]"
            f" FROM read_json(?, format = 'newline_delimited', columns = {{{spec}}})", [path])
    finally:
        os.unlink(path)


def run(settings: Settings, embedder: Embedder, http: httpx.Client, retry_failed: bool = False) -> IngestStats:
    if not settings.google_maps_api_key:
        _fail("GOOGLE_MAPS_API_KEY が未設定です。.env に設定してください")
    if not settings.embedding_model:
        _fail("EMBEDDING_MODEL が未設定です。.env に LM Studio の埋め込みモデル名を設定してください")
    t0 = time.monotonic()

    visits = load_visits(settings.timeline_path)
    print(f"タイムライン: {len(visits)} 件を読み込みました")

    con = db.connect(settings.db_path)
    db.init_schema(con)
    before = con.execute("SELECT count(*) FROM places").fetchone()[0]
    retry_before = con.execute("SELECT count(*) FROM places WHERE status <> 'OK'").fetchone()[0]
    places = resolve_places(
        con, http, settings.google_maps_api_key, {v.place_id for v in visits}, retry_failed,
        on_progress=lambda i, n: print(f"\r地名を取得中 {i}/{n}", end="", flush=True))
    after = con.execute("SELECT count(*) FROM places").fetchone()[0]
    fetched = after - before + (retry_before if retry_failed else 0)
    if fetched:
        print()
    failed = sum(1 for p in places.values() if p.status != "OK")

    rows = []
    for v in visits:
        p = places.get(v.place_id) or Place(v.place_id, UNKNOWN_PLACE, "", "", "", lat=v.lat, lng=v.lng,
                                            status="MISSING")
        text = visit_text(v, p)
        h = hashlib.sha256(f"{settings.embedding_model}\n{text}".encode()).hexdigest()
        rows.append([f"{v.kind}:{v.place_id}:{v.start.isoformat()}", v.kind, v.start, v.end,
                     v.start.isoformat(), v.end.isoformat(), v.place_id, v.semantic_type,
                     v.lat, v.lng, text, bigrams(text), h])
    # 同一 id（重複データ）は先勝ち
    rows = list({r[0]: r for r in rows}.values())

    prev = _previous_embeddings(con)
    todo = [r for r in rows if r[12] not in prev]
    new = dict(zip((r[12] for r in todo), embedder.embed([r[10] for r in todo]))) if todo else {}
    emb = {**prev, **new}
    if not emb:
        _fail("埋め込みが1件も作成できませんでした")
    dim = len(next(iter(emb.values())))

    con.execute("BEGIN")
    con.execute("DROP TABLE IF EXISTS visits")
    db.init_schema(con, dim)
    _bulk_insert(con, rows, emb, dim)
    con.execute("COMMIT")
    # HNSW 索引（vss）は作らない。検索は places と結合するので索引は使われず、結合が無い形にしても
    # WHERE の絞り込みと組み合わせると候補を取りこぼす（実測: 該当 10 件が 0 件に）。
    # 総当たり（約 2,600 件で約 0.2 秒）で正確なため、これで十分。
    # ignore は既定値のままにする。ignore = '' にすると 1 文字ずつの索引になり、bigram が効かない（実測で確認）。
    # strip_accents は濁点・半濁点を落とす（実測: 「ガイド」→「カイト」）ので無効にする。
    con.execute("PRAGMA create_fts_index('visits', 'id', 'text_bigram', stemmer = 'none', stopwords = 'none',"
                " strip_accents = 0, overwrite = 1)")
    con.execute("CHECKPOINT")
    con.close()

    st = IngestStats(len(rows), fetched, failed, len(new), round(time.monotonic() - t0, 1))
    print(f"完了: 記録 {st.visits} 件 / 地名取得 {st.places_fetched} 件（取得できず {st.places_failed} 件）"
          f" / 埋め込み {st.embedded} 件 / {st.seconds} 秒")
    return st


def main() -> None:
    ap = argparse.ArgumentParser(description="タイムラインを取り込んで検索用データを作成します")
    ap.add_argument("--retry-failed", action="store_true", help="地名を取得できなかった placeId を再取得する")
    args = ap.parse_args()
    s = get_settings()
    with httpx.Client() as http:
        run(s, LMStudioEmbedder(s.lmstudio_base_url, s.embedding_model), http, args.retry_failed)


if __name__ == "__main__":
    main()
