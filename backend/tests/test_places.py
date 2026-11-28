import httpx

from app import db
from app.places import FIELD_MASK, fetch_place, resolve_places

OK_JSON = {
    "id": "ChIJx",
    "displayName": {"text": "奈良公園", "languageCode": "ja"},
    "formattedAddress": "日本、〒630-8211 奈良県奈良市雑司町",
    "addressComponents": [
        {"longText": "雑司町", "types": ["sublocality"]},
        {"longText": "奈良市", "types": ["locality", "political"]},
        {"longText": "奈良県", "types": ["administrative_area_level_1", "political"]},
    ],
    "types": ["park", "tourist_attraction"],
    "primaryTypeDisplayName": {"text": "公園"},
    "location": {"latitude": 34.685, "longitude": 135.843},
}


class Recorder:
    def __init__(self, responses):
        self.responses = responses  # place_id -> (status, json)
        self.requests: list[httpx.Request] = []

    def client(self):
        def handler(req: httpx.Request):
            self.requests.append(req)
            pid = req.url.path.rsplit("/", 1)[-1]
            status, body = self.responses[pid]
            return httpx.Response(status, json=body)
        return httpx.Client(transport=httpx.MockTransport(handler))


def test_fetch_place_maps_fields():
    r = Recorder({"ChIJx": (200, OK_JSON)})
    p = fetch_place(r.client(), "k", "ChIJx")
    assert (p.name, p.prefecture, p.city, p.type_label, p.status) == ("奈良公園", "奈良県", "奈良市", "公園", "OK")
    assert (p.lat, p.lng) == (34.685, 135.843)
    req = r.requests[0]
    assert str(req.url).startswith("https://places.googleapis.com/v1/places/ChIJx")
    assert req.headers["X-Goog-FieldMask"] == FIELD_MASK == \
        "id,displayName,formattedAddress,addressComponents,types,primaryTypeDisplayName,location"
    assert req.headers["X-Goog-Api-Key"] == "k"
    assert req.url.params["languageCode"] == "ja"


def test_city_falls_back_to_level2():
    body = dict(OK_JSON, addressComponents=[
        {"longText": "吉野郡", "types": ["administrative_area_level_2"]},
        {"longText": "奈良県", "types": ["administrative_area_level_1"]}])
    p = fetch_place(Recorder({"ChIJx": (200, body)}).client(), "k", "ChIJx")
    assert p.city == "吉野郡"


def test_fetch_place_not_found():
    p = fetch_place(Recorder({"ChIJx": (404, {"error": {}})}).client(), "k", "ChIJx")
    assert p.name == "不明な場所" and p.status == "NOT_FOUND"


def test_fetch_place_retries_then_error():
    r = Recorder({"ChIJx": (503, {})})
    p = fetch_place(r.client(), "k", "ChIJx", sleep=lambda s: None)
    assert len(r.requests) == 4 and p.status == "ERROR"


def test_resolve_skips_cached_and_failed(tmp_path):
    con = db.connect(str(tmp_path / "t.duckdb"))
    db.init_schema(con)
    r = Recorder({"A": (200, OK_JSON), "B": (404, {})})
    got = resolve_places(con, r.client(), "k", {"A", "B"})
    assert len(r.requests) == 2 and got["A"].name == "奈良公園" and got["B"].status == "NOT_FOUND"

    r2 = Recorder({"A": (200, OK_JSON), "B": (404, {})})
    got = resolve_places(con, r2.client(), "k", {"A", "B"})
    assert len(r2.requests) == 0 and got["A"].prefecture == "奈良県"

    r3 = Recorder({"A": (200, OK_JSON), "B": (200, OK_JSON)})
    got = resolve_places(con, r3.client(), "k", {"A", "B"}, retry_failed=True)
    assert [q.url.path for q in r3.requests] == ["/v1/places/B"] and got["B"].status == "OK"
