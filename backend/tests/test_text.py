from datetime import datetime

from app.text import Place, bigrams, visit_text
from app.timeline import Visit

NARA_PARK = Place("PLACE_NARA_PARK", "奈良公園", "日本、〒630-8211 奈良県奈良市雑司町", "奈良県", "奈良市",
                  ["park"], "公園", 34.68, 135.84, "OK")


def V(start, end, sem="UNKNOWN", before=None, after=None, kind="visit", km=None):
    return Visit(datetime.fromisoformat(start), datetime.fromisoformat(end), "PLACE_NARA_PARK", sem,
                 34.68, 135.84, kind, before, after, km)


def test_visit_text():
    v = V("2025-05-19T10:00:00+09:00", "2025-05-19T12:30:00+09:00", before="IN_PASSENGER_VEHICLE")
    assert visit_text(v, NARA_PARK) == \
        "2025年5月19日(月) 10:00〜12:30 奈良公園（公園）日本、〒630-8211 奈良県奈良市雑司町 前後の移動: 車"


def test_visit_text_both_activities():
    v = V("2025-05-19T10:00:00+09:00", "2025-05-19T12:30:00+09:00", before="IN_TRAIN", after="WALKING")
    assert visit_text(v, NARA_PARK).endswith("前後の移動: 電車、徒歩")


def test_visit_text_home():
    v = V("2025-05-19T07:00:00+09:00", "2025-05-19T08:30:00+09:00", sem="INFERRED_HOME")
    assert "自宅" in visit_text(v, NARA_PARK)


def test_visit_text_unknown_place():
    p = Place("X", "不明な場所", "", "", "", [], None, 34.6, 135.8, "NOT_FOUND")
    assert "不明な場所" in visit_text(V("2025-05-19T10:00:00+09:00", "2025-05-19T11:00:00+09:00"), p)


def test_trip_text():
    v = V("2025-04-11T16:25:14+09:00", "2025-04-11T21:59:27+09:00", kind="trip", km=55)
    assert visit_text(v, NARA_PARK).startswith("旅行: 2025年4月11日(金) 16:25〜21:59 奈良公園（自宅から55km）")


def test_bigrams():
    assert bigrams("奈良公園 ABC") == "奈良 良公 公園 ABC"
    assert bigrams("京") == "京"
    assert bigrams("〒630-8211 奈良県") == "630 8211 奈良 良県"
