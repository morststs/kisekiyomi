from pathlib import Path

import httpx
import pytest

from app.config import Settings

FIX = str(Path(__file__).parent / "fixtures" / "timeline_small.json")


def place_json(name, pref, city, label, lat, lng):
    return {"id": "x", "displayName": {"text": name}, "formattedAddress": f"日本、{pref}{city}",
            "addressComponents": [{"longText": city, "types": ["locality"]},
                                  {"longText": pref, "types": ["administrative_area_level_1"]}],
            "types": [], "primaryTypeDisplayName": {"text": label},
            "location": {"latitude": lat, "longitude": lng}}


PLACES = {
    "PLACE_HOME": place_json("自宅付近", "東京都", "千代田区", None, 35.68, 139.76),
    "PLACE_NARA_PARK": place_json("奈良公園", "奈良県", "奈良市", "公園", 34.68, 135.84),
    "PLACE_KYOTO_STATION": place_json("京都駅", "京都府", "京都市", "駅", 34.98, 135.75),
}


class FakeHttp:
    def __init__(self):
        self.calls = 0

    def client(self):
        def handler(req):
            self.calls += 1
            return httpx.Response(200, json=PLACES[req.url.path.rsplit("/", 1)[-1]])
        return httpx.Client(transport=httpx.MockTransport(handler))


class FakeEmbedder:
    """決定的なベクトル: [奈良, 京都, 公園, 駅, 1] の出現数。"""
    KEYS = ["奈良", "京都", "公園", "駅"]

    def __init__(self):
        self.calls = 0
        self.texts = 0

    def embed(self, texts):
        self.calls += 1
        self.texts += len(texts)
        return [[float(t.count(k)) for k in self.KEYS] + [1.0] for t in texts]


def make_settings(tmp_path) -> Settings:
    return Settings(google_maps_api_key="k", embedding_model="fake-emb", chat_model="fake-chat",
                    timeline_path=FIX, db_path=str(tmp_path / "itudoko.duckdb"),
                    _env_file=None)


@pytest.fixture
def built_db(tmp_path):
    from app.ingest import run
    s = make_settings(tmp_path)
    run(s, FakeEmbedder(), FakeHttp().client())
    return s
