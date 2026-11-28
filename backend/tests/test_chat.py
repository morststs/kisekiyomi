import json
from datetime import date

import openai
import pytest
from fastapi.testclient import TestClient

from app import main
from app.chat import NO_HITS, answer, parse_query
from app.config import get_settings
from app.search import Query
from tests.conftest import FakeEmbedder, make_settings


class FakeChat:
    def __init__(self, replies):
        self.replies = list(replies)
        self.calls: list[list[dict]] = []

    def complete(self, messages, json_schema=None):
        self.calls.append(messages)
        r = self.replies.pop(0)
        if isinstance(r, Exception):
            raise r
        return r


def test_parse_query_ok():
    m = FakeChat([json.dumps({"date_from": "2025-07-01", "date_to": "2025-08-31", "area_keywords": ["奈良"],
                              "place_keywords": [], "semantic_query": "奈良で行った場所"})])
    q = parse_query(m, [], "去年の夏に奈良でどこ行った？", date(2026, 11, 27))
    assert q == Query(date_from=date(2025, 7, 1), date_to=date(2025, 8, 31), area_keywords=["奈良"],
                      semantic_query="奈良で行った場所")
    assert "2026-11-27" in m.calls[0][0]["content"]


@pytest.mark.parametrize("reply", ["ごめんなさい", json.dumps({"date_from": "夏", "semantic_query": "x"})])
def test_parse_query_fallback(reply):
    q = parse_query(FakeChat([reply]), [], "奈良公園はいつ？", date(2026, 11, 27))
    assert q == Query(semantic_query="奈良公園はいつ？")


def test_answer_no_hits():
    m = FakeChat([])
    assert answer(m, "q", []) == NO_HITS == "該当する記録がありません"
    assert m.calls == []


def _client(settings, chat):
    main.app.dependency_overrides = {
        get_settings: lambda: settings,
        main.get_embedder: lambda: FakeEmbedder(),
        main.get_chat: lambda: chat,
        main.lmstudio_ok: lambda: True,
    }
    return TestClient(main.app)


QJSON = json.dumps({"semantic_query": "奈良公園", "place_keywords": ["公園"]})


def test_chat_endpoint(built_db):
    c = _client(built_db, FakeChat([QJSON, "2025年5月19日に奈良公園へ行きました。"]))
    r = c.post("/api/chat", json={"messages": [{"role": "user", "content": "奈良公園に行ったのはいつ？"}]})
    assert r.status_code == 200
    body = r.json()
    assert body["answer"] == "2025年5月19日に奈良公園へ行きました。"
    assert any(h["name"] == "奈良公園" for h in body["results"])


def test_chat_without_db(tmp_path):
    c = _client(make_settings(tmp_path), FakeChat([]))
    r = c.post("/api/chat", json={"messages": [{"role": "user", "content": "x"}]})
    assert r.status_code == 503
    assert r.json()["detail"] == \
        "データがありません。docker compose run --rm backend python -m app.ingest を実行してください"
    h = c.get("/api/health").json()
    assert h["db_ready"] is False and h["visits"] == 0


def test_chat_lmstudio_down(built_db):
    import httpx
    err = openai.APIConnectionError(request=httpx.Request("POST", "http://x"))
    c = _client(built_db, FakeChat([err]))
    r = c.post("/api/chat", json={"messages": [{"role": "user", "content": "x"}]})
    assert r.status_code == 503
    assert r.json()["detail"] == "LM Studio に接続できません。LM Studio を起動し、サーバーを有効にしてください"


def test_chat_rejects_non_user_last(built_db):
    c = _client(built_db, FakeChat([]))
    r = c.post("/api/chat", json={"messages": [{"role": "assistant", "content": "x"}]})
    assert r.status_code == 422


def test_parse_query_retries_without_schema_when_rejected():
    import httpx
    bad = openai.BadRequestError("response_format not supported",
                                 response=httpx.Response(400, request=httpx.Request("POST", "http://x")), body=None)

    class SchemaRejecting(FakeChat):
        def complete(self, messages, json_schema=None):
            if json_schema is not None:
                raise bad
            return super().complete(messages)

    m = SchemaRejecting([json.dumps({"semantic_query": "奈良公園", "area_keywords": ["奈良"]})])
    q = parse_query(m, [], "奈良公園は？", date(2026, 11, 27))
    assert q.area_keywords == ["奈良"] and q.semantic_query == "奈良公園"


def test_answer_prompt_has_today_and_period():
    from app.search import Hit
    h = Hit(id="1", kind="visit", start="2025-07-21T10:00:00+09:00", end="2025-07-21T11:00:00+09:00",
            name="京都駅", address="京都府", place_id="P", maps_url="u", text="2025年7月21日(月) 京都駅", score=1.0)
    m = FakeChat(["ok"])
    q = Query(date_from=date(2025, 6, 1), date_to=date(2025, 8, 31), semantic_query="x")
    answer(m, "去年の夏に行った場所は？", [h], today=date(2026, 11, 28), query=q)
    assert "2026-11-28" in m.calls[0][0]["content"]
    assert m.calls[0][-1]["content"].startswith("（期間: 2025年6月1日〜2025年8月31日）")


HISTORY = [{"role": "user", "content": "去年の夏に行った場所は？"}, {"role": "assistant", "content": "…"}]


@pytest.mark.parametrize("q", ["札幌に行ったのはいつ？", "札幌ではどこに行った？", "大阪で行ったお店は？"])
def test_parse_query_ignores_history_for_independent_question(q):
    """前の話題を指さない質問では、前の会話（期間など）を解析に渡さない。"""
    m = FakeChat([json.dumps({"semantic_query": "札幌", "area_keywords": ["札幌"]})])
    parse_query(m, HISTORY, q, date(2026, 11, 28))
    assert [x["role"] for x in m.calls[0]] == ["system", "user"]


@pytest.mark.parametrize("q", ["そのときに京都には行った？", "そこには何回行った？", "同じ時期に大阪は？", "その日の夜はどこにいた？"])
def test_parse_query_keeps_history_for_follow_up(q):
    m = FakeChat([json.dumps({"semantic_query": "x"})])
    parse_query(m, HISTORY, q, date(2026, 11, 28))
    assert [x["role"] for x in m.calls[0]] == ["system", "user", "assistant", "user"]


@pytest.mark.parametrize("question, expected", [
    ("去年の夏に行った場所は？", "（期間: 2025年6月1日〜2025年8月31日）行った場所は？"),
    ("先月どこに行った？", "（期間: 2025年6月1日〜2025年8月31日）どこに行った？"),
    ("昨年の夏は京都に行った？", "（期間: 2025年6月1日〜2025年8月31日）京都に行った？"),
])
def test_answer_replaces_relative_period_with_dates(question, expected):
    """小さいモデルは今日の日付を渡しても「2025年は今年」と思い込むので、相対表現を具体的な期間に置き換えて渡す。"""
    from app.search import Hit
    h = Hit(id="1", kind="visit", start="2025-07-21T10:00:00+09:00", end="2025-07-21T11:00:00+09:00",
            name="京都駅", address="京都府", place_id="P", maps_url="u", text="2025年7月21日(月) 京都駅", score=1.0)
    m = FakeChat(["ok"])
    q = Query(date_from=date(2025, 6, 1), date_to=date(2025, 8, 31), semantic_query="x")
    answer(m, question, [h], today=date(2026, 11, 28), query=q)
    assert m.calls[0][-1] == {"role": "user", "content": expected}


def test_answer_keeps_question_without_period():
    from app.search import Hit
    h = Hit(id="1", kind="visit", start="2025-07-21T10:00:00+09:00", end="2025-07-21T11:00:00+09:00",
            name="京都駅", address="京都府", place_id="P", maps_url="u", text="t", score=1.0)
    m = FakeChat(["ok"])
    answer(m, "札幌に行ったのはいつ？", [h], today=date(2026, 11, 28), query=Query(semantic_query="x"))
    assert m.calls[0][-1] == {"role": "user", "content": "札幌に行ったのはいつ？"}
