from datetime import timedelta
from pathlib import Path

from app.timeline import load_visits, parse_latlng

FIX = str(Path(__file__).parent / "fixtures" / "timeline_small.json")


def test_parse_latlng():
    assert parse_latlng("35.6812362°, 139.7671248°") == (35.6812362, 139.7671248)


def test_merges_consecutive_same_place():
    vs = [v for v in load_visits(FIX) if v.kind == "visit"]
    assert [v.place_id for v in vs] == ["PLACE_HOME", "PLACE_NARA_PARK", "PLACE_KYOTO_STATION"]
    assert vs[1].start.isoformat() == "2025-05-19T10:00:00+09:00"
    assert vs[1].end.isoformat() == "2025-05-19T12:30:00+09:00"


def test_activity_attached():
    vs = [v for v in load_visits(FIX) if v.kind == "visit"]
    assert vs[1].activity_before == "IN_PASSENGER_VEHICLE"
    assert vs[1].activity_after == "WALKING"
    assert vs[0].activity_before is None


def test_trip_parsed():
    t = [v for v in load_visits(FIX) if v.kind == "trip"][0]
    assert t.place_id == "PLACE_KYOTO_STATION"
    assert t.distance_km == 55
    assert (t.lat, t.lng) == (34.9858, 135.7588)


def test_parse_keeps_local_offset():
    v = [v for v in load_visits(FIX) if v.place_id == "PLACE_KYOTO_STATION" and v.kind == "visit"][0]
    assert v.start.utcoffset() == timedelta(hours=9)
    assert v.start.hour == 23
    assert v.end.day == 22
