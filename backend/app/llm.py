"""LM Studio（OpenAI 互換 API）クライアント。"""
from typing import Protocol

from openai import OpenAI

EMBED_BATCH = 64


class Embedder(Protocol):
    def embed(self, texts: list[str]) -> list[list[float]]: ...


class LMStudioEmbedder:
    def __init__(self, base_url: str, model: str):
        self.client = OpenAI(base_url=base_url, api_key="lm-studio", timeout=120)
        self.model = model

    def embed(self, texts: list[str]) -> list[list[float]]:
        out: list[list[float]] = []
        for i in range(0, len(texts), EMBED_BATCH):
            r = self.client.embeddings.create(model=self.model, input=texts[i:i + EMBED_BATCH])
            out.extend(d.embedding for d in sorted(r.data, key=lambda d: d.index))
        return out


class ChatModel(Protocol):
    def complete(self, messages: list[dict], json_schema: dict | None = None) -> str: ...


class LMStudioChat:
    def __init__(self, base_url: str, model: str):
        self.client = OpenAI(base_url=base_url, api_key="lm-studio", timeout=180)
        self.model = model

    def complete(self, messages: list[dict], json_schema: dict | None = None) -> str:
        kw = {}
        if json_schema is not None:
            kw["response_format"] = {"type": "json_schema",
                                     "json_schema": {"name": "query", "strict": True, "schema": json_schema}}
        r = self.client.chat.completions.create(model=self.model, messages=messages, temperature=0.2, **kw)
        return r.choices[0].message.content or ""


def ping(base_url: str) -> bool:
    try:
        OpenAI(base_url=base_url, api_key="lm-studio", timeout=2, max_retries=0).models.list()
        return True
    except Exception:
        return False
