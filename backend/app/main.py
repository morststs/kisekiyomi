"""FastAPI アプリ: /api/chat, /api/health"""
import os
from datetime import date
from typing import Literal

import openai
from fastapi import Depends, FastAPI, HTTPException
from pydantic import BaseModel, field_validator

from app import db
from app.chat import answer, parse_query
from app.config import Settings, get_settings
from app.llm import ChatModel, Embedder, LMStudioChat, LMStudioEmbedder, ping
from app.search import Hit, search

NO_DB = "データがありません。docker compose run --rm backend python -m app.ingest を実行してください"
NO_LMSTUDIO = "LM Studio に接続できません。LM Studio を起動し、サーバーを有効にしてください"

app = FastAPI(title="Kisekiyomi")


class Message(BaseModel):
    role: Literal["user", "assistant"]
    content: str


class ChatRequest(BaseModel):
    messages: list[Message]

    @field_validator("messages")
    @classmethod
    def last_is_user(cls, v: list[Message]) -> list[Message]:
        if not v or v[-1].role != "user" or not v[-1].content.strip():
            raise ValueError("最後のメッセージはユーザーの質問である必要があります")
        return v


class ChatResponse(BaseModel):
    answer: str
    results: list[Hit]


def get_embedder(s: Settings = Depends(get_settings)) -> Embedder:
    return LMStudioEmbedder(s.lmstudio_base_url, s.embedding_model)


def get_chat(s: Settings = Depends(get_settings)) -> ChatModel:
    return LMStudioChat(s.lmstudio_base_url, s.chat_model)


def lmstudio_ok(s: Settings = Depends(get_settings)) -> bool:
    return ping(s.lmstudio_base_url)


def _open(s: Settings):
    if not os.path.exists(s.db_path):
        return None
    try:
        con = db.connect(s.db_path, read_only=True)
        con.execute("SELECT 1 FROM visits LIMIT 1")
        return con
    except Exception:
        return None


@app.get("/api/health")
def health(s: Settings = Depends(get_settings), lm: bool = Depends(lmstudio_ok)) -> dict:
    con = _open(s)
    visits = con.execute("SELECT count(*) FROM visits").fetchone()[0] if con else 0
    if con:
        con.close()
    return {"db_ready": con is not None, "visits": visits, "lmstudio": lm}


@app.post("/api/chat")
def chat(req: ChatRequest, s: Settings = Depends(get_settings), embedder: Embedder = Depends(get_embedder),
         model: ChatModel = Depends(get_chat)) -> ChatResponse:
    con = _open(s)
    if con is None:
        raise HTTPException(503, NO_DB)
    history = [m.model_dump() for m in req.messages[:-1]]
    question = req.messages[-1].content
    try:
        today = date.today()
        q = parse_query(model, history, question, today)
        hits = search(con, embedder, q)
        text = answer(model, question, hits, history, today=today, query=q)
    except (openai.APIConnectionError, openai.APITimeoutError):
        raise HTTPException(503, NO_LMSTUDIO)
    except openai.APIStatusError as e:
        raise HTTPException(502, f"LM Studio がエラーを返しました（{e.status_code}）。モデルが読み込まれているか確認してください")
    finally:
        con.close()
    return ChatResponse(answer=text, results=hits)
