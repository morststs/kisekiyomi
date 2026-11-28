"""質問の解析（期間・地域・キーワード抽出）と回答生成。"""
import json
import re
from datetime import date

import openai
from pydantic import ValidationError

from app.llm import ChatModel
from app.search import Hit, Query

NO_HITS = "該当する記録がありません"

# 前の話題を指す言葉。これが無い質問は独立した質問とみなし、検索条件の解析に前の会話を渡さない
# （小さいモデルは前の質問の期間を勝手に引き継ぐため。指示文で禁止しても守られなかった）
REFERS_BACK = re.compile(r"その|そこ|そっち|それ|同じ|前回|さっき|先ほど|ほかに|他に|じゃあ|続き")
HISTORY_TURNS = 6

# 回答の段階で取り除く相対的な期間の言い方（例: 「去年の夏に」「先月」「昨年の夏は」）
RELATIVE_PERIOD = re.compile(
    r"(一昨年|おととし|去年|昨年|今年|来年|先々月|先月|今月|先週|今週|一昨日|おととい|昨日|今日|最近)"
    r"(の(春|夏|秋|冬|年末|年始|お盆|正月|ゴールデンウィーク|GW)(休み)?)?(に|は|って|で)?")


def _ja_date(d: date) -> str:
    return f"{d.year}年{d.month}月{d.day}日"

QUERY_SCHEMA = {
    "type": "object",
    "properties": {
        "date_from": {"type": ["string", "null"], "description": "YYYY-MM-DD"},
        "date_to": {"type": ["string", "null"], "description": "YYYY-MM-DD"},
        "area_keywords": {"type": "array", "items": {"type": "string"}},
        "place_keywords": {"type": "array", "items": {"type": "string"}},
        "semantic_query": {"type": "string"},
    },
    "required": ["date_from", "date_to", "area_keywords", "place_keywords", "semantic_query"],
    "additionalProperties": False,
}

PARSE_PROMPT = """あなたは位置履歴の検索条件を作るアシスタントです。今日は {today} です。
ユーザーの質問（会話の流れも考慮）から、次の JSON を作ってください。
- date_from / date_to: 質問が示す期間（YYYY-MM-DD、両端を含む）。「去年の夏」なら前年の 6/1〜8/31、「先月」なら前月の初日〜末日。期間の指定が無ければ null
- area_keywords: 都道府県・市区町村などの地域名（例: 「奈良」「京都」「渋谷」）。「〜県」「〜市」は付けずに短く
- place_keywords: 施設の名前や種類（例: 「公園」「駅」「ラーメン」「温泉」）
- semantic_query: 探したい訪問の内容を短い日本語で
JSON のみを出力してください。"""

ANSWER_PROMPT = """あなたはユーザーの位置履歴（Google マップのタイムライン）について答えるアシスタントです。
今日は {today} です。「去年」「先月」などはこの日付を基準に解釈してください。
{period}
以下の記録だけを根拠に、いつ・どこへ行ったかを日本語で簡潔に答えてください。
記録に無いことは書かないでください。質問に合う記録が無ければ、そう答えてください。
日付は「2025年5月19日(月)」の形で書き、同じ場所への複数回の訪問はまとめてください。

記録:
{records}"""


def parse_query(model: ChatModel, history: list[dict], question: str, today: date) -> Query:
    context = history[-HISTORY_TURNS:] if REFERS_BACK.search(question) else []
    messages = [{"role": "system", "content": PARSE_PROMPT.format(today=today.isoformat())},
                *context, {"role": "user", "content": question}]
    try:
        raw = model.complete(messages, json_schema=QUERY_SCHEMA)
    except openai.BadRequestError:
        # 構造化出力に対応しないモデル／LM Studio では、スキーマ指定なしで JSON を求め直す
        raw = model.complete(messages)
    try:
        d = json.loads(raw.strip().removeprefix("```json").removesuffix("```"))
        d["semantic_query"] = (d.get("semantic_query") or "").strip() or question
        return Query(**{k: v for k, v in d.items() if k in Query.model_fields and v is not None})
    except (json.JSONDecodeError, ValidationError, TypeError, AttributeError):
        return Query(semantic_query=question)


def answer(model: ChatModel, question: str, hits: list[Hit], history: list[dict] | None = None,
           today: date | None = None, query: Query | None = None) -> str:
    if not hits:
        return NO_HITS
    records = "\n".join(f"- {h.text}" for h in hits)
    if query and (query.date_from or query.date_to):
        # 小さいモデルは今日の日付を渡しても「2025年は今年」と思い込む（実測: 指示文に日付を書いても 4 回中 4 回誤答）。
        # 相対表現（去年の夏 など）を取り除き、解釈済みの具体的な期間を添えて渡す（実測: 6 回中 0 回誤答）。
        f = _ja_date(query.date_from) if query.date_from else ""
        t = _ja_date(query.date_to) if query.date_to else ""
        question = f"（期間: {f}〜{t}）{RELATIVE_PERIOD.sub('', question, count=1).strip()}"
    prompt = ANSWER_PROMPT.format(today=(today or date.today()).isoformat(), period="", records=records)
    messages = [{"role": "system", "content": prompt},
                *(history or [])[-HISTORY_TURNS:], {"role": "user", "content": question}]
    return model.complete(messages).strip()
