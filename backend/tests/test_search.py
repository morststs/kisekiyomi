from datetime import date

from app import db
from app.search import Query, search
from tests.conftest import FakeEmbedder


def _search(s, **kw):
    con = db.connect(s.db_path, read_only=True)
    return search(con, FakeEmbedder(), Query(**kw))


def test_search_date_filter(built_db):
    hits = _search(built_db, date_from=date(2025, 7, 1), date_to=date(2025, 8, 31), semantic_query="どこ")
    assert [h.name for h in hits] == ["京都駅"]
    assert hits[0].start == "2025-07-21T23:30:00+09:00"
    assert hits[0].maps_url == "https://www.google.com/maps/place/?q=place_id:PLACE_KYOTO_STATION"


def test_search_area_filter(built_db):
    hits = _search(built_db, area_keywords=["京都"], semantic_query="行った場所")
    assert hits and all("京都府" in h.address for h in hits)
    assert {h.kind for h in hits} == {"visit", "trip"}


def test_search_unmatched_area_falls_back(built_db):
    hits = _search(built_db, area_keywords=["関西"], semantic_query="奈良公園")
    assert hits


def test_search_keyword_rank(built_db):
    con = db.connect(built_db.db_path, read_only=True)
    from app.search import _rank
    ids = _rank(con, FakeEmbedder(), Query(place_keywords=["公園"], semantic_query="公園"), None)
    assert ids[0].startswith("visit:PLACE_NARA_PARK")


def test_search_without_dates(built_db):
    hits = _search(built_db, semantic_query="奈良公園")
    assert any(h.name == "奈良公園" for h in hits)


def test_search_results_sorted_by_time(built_db):
    hits = _search(built_db, semantic_query="どこ")
    assert [h.start for h in hits] == sorted(h.start for h in hits)
    assert len(hits) == 4


def test_search_empty(built_db):
    assert _search(built_db, date_from=date(2030, 1, 1), date_to=date(2030, 12, 31), semantic_query="x") == []


def test_area_kyoto_does_not_match_tokyo(tmp_path):
    """「京都」で「東京都」の記録が引っかからない。"""
    from app.ingest import run
    from tests.conftest import PLACES, FakeHttp, make_settings, place_json
    PLACES["PLACE_HOME"], saved = place_json("自宅付近", "東京都", "千代田区", None, 35.68, 139.76), PLACES["PLACE_HOME"]
    try:
        s = make_settings(tmp_path)
        run(s, FakeEmbedder(), FakeHttp().client())
        hits = _search(s, area_keywords=["京都"], semantic_query="行った場所")
    finally:
        PLACES["PLACE_HOME"] = saved
    assert hits and all("京都府" in h.address for h in hits)
