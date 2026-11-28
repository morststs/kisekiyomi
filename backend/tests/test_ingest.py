import pytest

from app import db
from app.ingest import run
from tests.conftest import FakeEmbedder, FakeHttp, make_settings


def test_ingest_builds_db(tmp_path):
    s = make_settings(tmp_path)
    st = run(s, FakeEmbedder(), FakeHttp().client())
    assert (st.visits, st.embedded, st.places_fetched, st.places_failed) == (4, 4, 3, 0)
    con = db.connect(s.db_path, read_only=True)
    assert con.execute("select count(*) from visits where embedding is not null").fetchone()[0] == 4
    hits = con.execute("select text from visits where fts_main_visits.match_bm25(id, '公園') is not null").fetchall()
    assert len(hits) == 1 and "奈良公園" in hits[0][0]
    assert con.execute("select start_local from visits where kind='visit' order by start_ts").fetchall()[2][0] \
        == "2025-07-21T23:30:00+09:00"


def test_ingest_is_incremental(tmp_path):
    s = make_settings(tmp_path)
    run(s, FakeEmbedder(), FakeHttp().client())
    emb, http = FakeEmbedder(), FakeHttp()
    st = run(s, emb, http.client())
    assert st.places_fetched == 0 and http.calls == 0
    assert emb.texts == 0 and st.embedded == 0 and st.visits == 4


def test_ingest_requires_api_key(tmp_path, capsys):
    s = make_settings(tmp_path)
    s.google_maps_api_key = ""
    with pytest.raises(SystemExit) as e:
        run(s, FakeEmbedder(), FakeHttp().client())
    assert e.value.code == 1
    assert "GOOGLE_MAPS_API_KEY が未設定です" in capsys.readouterr().err


def test_ingest_scales_to_real_data_size(tmp_path):
    """実データ相当（数百件・高次元）でも取り込みが現実的な時間で終わる。"""
    import json
    import time
    from datetime import datetime, timedelta

    t0 = datetime.fromisoformat("2025-01-01T10:00:00+09:00")
    segs = []
    for i in range(600):
        s = t0 + timedelta(hours=3 * i)
        segs.append({"startTime": s.isoformat(), "endTime": (s + timedelta(hours=1)).isoformat(),
                     "visit": {"topCandidate": {"placeId": f"P{i % 3}", "semanticType": "UNKNOWN",
                                                "placeLocation": {"latLng": "34.6°, 135.8°"}}}})
        segs.append({"startTime": (s + timedelta(hours=1)).isoformat(), "endTime": (s + timedelta(hours=2)).isoformat(),
                     "activity": {"topCandidate": {"type": "WALKING"}}})
    tl = tmp_path / "tl.json"
    tl.write_text(json.dumps({"semanticSegments": segs}))

    class BigEmb:
        def embed(self, texts):
            return [[float(i % 7)] * 767 + [1.0] for i, _ in enumerate(texts)]

    import httpx
    from tests.conftest import PLACES
    http = httpx.Client(transport=httpx.MockTransport(
        lambda r: httpx.Response(200, json=PLACES["PLACE_NARA_PARK"])))
    s = make_settings(tmp_path)
    s.timeline_path = str(tl)
    started = time.monotonic()
    st = run(s, BigEmb(), http)
    assert st.visits == 600
    assert time.monotonic() - started < 15


def test_fts_index_keeps_bigrams(tmp_path):
    """全文検索の索引に 2 文字の語がそのまま入り、1 文字ずつに分解されない。"""
    s = make_settings(tmp_path)
    run(s, FakeEmbedder(), FakeHttp().client())
    con = db.connect(s.db_path, read_only=True)
    terms = {r[0] for r in con.execute("SELECT term FROM fts_main_visits.dict").fetchall()}
    assert {"公園", "奈良", "京都"} <= terms
    assert "公" not in terms and "園" not in terms


def test_fts_tokyo_does_not_match_kyoto(tmp_path):
    """「東京」の bigram（東京）は「京都駅」の記録に一致しない。"""
    from app.text import bigrams
    s = make_settings(tmp_path)
    run(s, FakeEmbedder(), FakeHttp().client())
    con = db.connect(s.db_path, read_only=True)
    hits = con.execute("SELECT text FROM visits WHERE fts_main_visits.match_bm25(id, ?) IS NOT NULL",
                       [bigrams("東京")]).fetchall()
    assert not any("京都駅" in h[0] for h in hits)


def test_ingest_creates_no_hnsw_index(tmp_path):
    """HNSW 索引は作らない（結合のある検索では使われず、WHERE と組み合わせると取りこぼす。総当たりで十分）。"""
    s = make_settings(tmp_path)
    run(s, FakeEmbedder(), FakeHttp().client())
    con = db.connect(s.db_path, read_only=True)
    assert con.execute("SELECT count(*) FROM duckdb_indexes() WHERE sql ILIKE '%HNSW%'").fetchone()[0] == 0
