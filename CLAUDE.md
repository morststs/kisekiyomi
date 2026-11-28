# Kisekiyomi（キセキヨミ）

アプリ名は **Kisekiyomi**（「軌跡を読む」から）。旧称「いつどこ」は検索で埋もれるため 2026-11-28 に改名した。
DB ファイル名 `itudoko.duckdb` は、取り込み直しを避けるため旧名のまま残している（意図的）。
画面・README・パッケージ名・compose のプロジェクト名（`name: kisekiyomi`）は新しい名前にしてある。

Google マップのタイムライン（スマホからエクスポートした端末保存形式の `Timeline.json`）を取り込み、
ブラウザのチャットで「いつ・どこへ行ったか」を答える個人用ツール。

- 利用手順: `README.md`
- セットアップ手順書（LM Studio・Places API・ネットワーク・困ったとき）: `docs/setup-guide.md`

## 構成

| パス | 役割 |
|---|---|
| `backend/app/timeline.py` | Timeline.json の解析 → `Visit`（滞在・旅行）。連続する同一 placeId は統合 |
| `backend/app/text.py` | 検索用の日本語文章（`visit_text`）と、全文検索用の文字 bigram（`bigrams`） |
| `backend/app/places.py` | Places API (New) による placeId → 地名。DuckDB の `places` テーブルに保存して再利用 |
| `backend/app/db.py` | DuckDB の接続（fts の読み込み）とスキーマ |
| `backend/app/ingest.py` | 取り込み CLI（`python -m app.ingest [--retry-failed]`） |
| `backend/app/search.py` | 期間・地域で絞り込み → ベクトル（cosine）+ BM25 を RRF（k=60）で統合 |
| `backend/app/chat.py` | LLM による質問の解析（JSON）と回答生成 |
| `backend/app/llm.py` | LM Studio（OpenAI 互換）の埋め込み・チャット・ping |
| `backend/app/main.py` | FastAPI: `POST /api/chat`, `GET /api/health` |
| `frontend/src/App.svelte` | チャット画面（Svelte 5、runes 記法） |
| `docker-compose.yml` | backend（uvicorn :8000）+ frontend（nginx :8080、`/api/` を backend へ転送） |
| `data/` | `timeline.json` と `itudoko.duckdb`（git 管理外） |

## コマンド

```bash
cd backend && uv run pytest -q                 # テスト（36件、約10秒）
cd frontend && npm install && npm run build    # 画面のビルド確認
cd frontend && npm run dev                     # 開発サーバー（/api → localhost:8000）
cd backend && uv run uvicorn app.main:app --reload   # バックエンド単体

docker compose build
docker compose run --rm backend python -m app.ingest
docker compose up -d                           # http://localhost:8080
```

`uv` は Python 3.12 を使う（ホストの python3 は 3.14 なので `uv run` を経由する）。

## データとプライバシー（必ず守る）

- `data/` やユーザーの timeline.json は行動履歴そのもの。**コミットしない・外部サービスへ送らない**（Jev 等にも送らない）
- 外部へ送ってよいのは placeId だけ（Places API）。OpenStreetMap などの逆ジオコーディングは**ユーザーの判断で削除済み**なので再導入しない
- テストは `backend/tests/fixtures/timeline_small.json` などの合成データだけを使う。実データのパスをコードやテストに書かない
- 実データで動作を確かめるときは、地名とベクトルを偽物に差し替え、DB はスクラッチ領域に作って終わったら消す

## Timeline.json（端末保存形式）について

- トップレベルは `semanticSegments` / `rawSignals` / `userLocationProfile`
- `visit.topCandidate` に入っているのは `placeId`・`semanticType`・`placeLocation.latLng` だけ。**地名・住所は含まれない**
- 緯度経度は `"35.6812362°, 139.7671248°"` という文字列 → `parse_latlng`
- セグメントは実データでは時系列順に並んでいた（9,968 か所で逆転 0）。念のため `startTime` で並べ替えてから処理している
- `timelineMemory.trip.destinations[].identifier.placeId` が旅行のまとめ
- `ChIJAAAAAAAAAAAR…` は仮の placeId（`frequentPlaces` にだけ出る）。サンプルでは visit には出なかった
- サンプルの規模: 約 48MB、区間 9,969 件 → 記録 2,603 件、Places 問い合わせ 317 件

## DuckDB の落とし穴（確認済み）

- **fts は空白で語を区切り、形態素解析はしない。** 空白の無い日本語の文は全体で 1 語になり、「公園」のような一部では検索できない。
  そこで文章を文字 bigram（空白区切り）にした `text_bigram` 列に索引を張り、検索語も `bigrams()` を通す
- **`ignore` は既定値のままにする。** `ignore = ''` にすると 1 文字ずつの索引になり、bigram が効かない（「東京」が「京都駅」に一致した）。
  既定の ignore でも日本語は消えない（以前このファイルに「既定の ignore は日本語を全部消す」と書いていたが、**誤り**だった。2026-11-28 に実測で訂正）
- **`strip_accents` は無効にする。** 濁点・半濁点を落とす（実測: 「ガイド」→「カイト」）
- 索引の設定を変えたら、**索引に入った語（`fts_main_visits.dict`）を必ず見る**。「検索でヒットした」だけでは、1 文字索引のような誤りに気づけない（実際に見逃した）。
  `tests/test_ingest.py` の `test_fts_index_keeps_bigrams` が、bigram のまま入っていることを確かめている
- 現在の設定: `stemmer='none', stopwords='none', strip_accents=0`（ignore・lower は既定値）。実データで語は約 2,200 個
- **vss（HNSW 索引）は使っていない。** 以前は取り込みのたびに HNSW 索引を作っていたが、実行計画（EXPLAIN）を見ると検索で一度も使われていなかった。
  原因は `places` との**結合**（結合があると総当たりになる）。**WHERE の絞り込みだけなら索引は使われる**（DuckDB 1.4.4 で確認）。
- **HNSW 索引と WHERE の組み合わせは結果を取りこぼす。** 索引で近い順の候補を先に取ってから絞り込むため、3,000 件中 10 件だけ当てはまる条件で
  `LIMIT 30` を付けると、総当たりなら 10 件返るのに、索引ありでは **0 件** だった（実測）。期間・地域で強く絞り込むこのアプリには不向き。
  約 2,600 件なら総当たりで約 0.2 秒で正確なので、2026-11-28 に索引と vss を外した。距離の関数（`array_cosine_distance` など）は DuckDB 本体の機能。
  `test_ingest_creates_no_hnsw_index` で索引を作っていないことを確認している
- **ベクトル列の `executemany` は極端に遅い**（768 次元で 1 行約 0.1 秒、実データで約 5 分）。`unnest` で Python の値を渡す方法も遅い。
  `ingest._bulk_insert` のように NDJSON を一時ファイルに書いて `read_json` で一括投入する（2,600 行で約 2 秒）
- TIMESTAMPTZ を Python に取り出すと `pytz` が必要になる（入れていない）。表示用には `start_local`/`end_local`（オフセット付き ISO 文字列）を使い、SQL で日付を比べる
- 書き込み接続と読み取り専用接続は同時に開けない。API はリクエストごとに `read_only=True` で開いて閉じる。取り込みはその合間に実行する
- duckdb は 1.4.4 で固定。Docker イメージにはビルド時に fts 拡張を入れてある（vss は外した。HNSW 索引が残った古い DB も vss なしで開けることを確認済み）

## 地域での絞り込み

- 都道府県・市区町村は**前方一致**で比べる。部分一致にすると「京都」が「東**京都**」に一致する（公開用にテストデータの自宅を東京にしたときに発覚 → 修正済み）
- 住所の部分一致は町名向けに残しているが、都道府県名の途中に含まれる場合は除外する
- 絞り込んだ結果が 0 件なら絞り込みをやめ、似ている順の並べ替えだけにする（「関西」のように住所に無い地域名のため）

## Places API (New)

- `GET https://places.googleapis.com/v1/places/{id}?languageCode=ja`、ヘッダは `X-Goog-Api-Key` と
  `X-Goog-FieldMask: id,displayName,formattedAddress,addressComponents,types,primaryTypeDisplayName,location`
- `displayName` を取ると「Place Details Pro」扱いになる（無料枠は毎月 5,000 回。2026-11 時点）
- 都道府県は `administrative_area_level_1`、市区町村は `locality`（無ければ `administrative_area_level_2`）
- 404 と 400 は `NOT_FOUND`、429 と 5xx は最大 3 回再試行してから `ERROR`。取れなかった分は「不明な場所」として座標だけ残し、`--retry-failed` を付けたときだけ取り直す
- 取得済みの placeId には二度と問い合わせない（費用と規約のため）

## LM Studio

- ホストで動かし、コンテナからは `http://host.docker.internal:1234/v1` で呼ぶ（compose の `extra_hosts: host-gateway`）
- モデル名は `.env` の `EMBEDDING_MODEL` / `CHAT_MODEL` で指定する
- `text_hash` は「埋め込みモデル名 + 文章」から作るので、モデルを変えるとベクトルは自動で作り直される
- **回答の段階では「去年」「先月」などを使わせない。** 回答の LLM に今日の日付を渡しても、Qwen3-4B は「2025年は今年」と思い込み、
  記録があるのに「去年の記録は無い」と答えた（指示文に日付や「今年は2026年」を明記しても 4 回中 4 回誤答）。
  `chat.RELATIVE_PERIOD` で質問から相対表現を取り除き、解釈済みの期間を「（期間: 2025年6月1日〜2025年8月31日）」の形で添えて渡す（6 回中 0 回誤答）。
  以前は「今日の日付を渡して解決」と判断していたが、1 回しか試しておらず、たまたま正しかっただけだった。**LLM の出力の確認は複数回行う**
- **質問の解析に前の会話を渡すと、小さいモデルは前の質問の期間を勝手に引き継ぐ**（「去年の夏に行った場所は？」の後に「札幌に行ったのはいつ？」→ 2025 年夏で検索して「記録なし」）。
  指示文で「引き継がない」と書いても Qwen3-4B は守らなかった。そこで `chat.REFERS_BACK`（「その」「そこ」「同じ」など前の話題を指す言葉）が
  質問に含まれるときだけ前の会話を渡すようにした。「では」は「札幌では」のように普通の質問にも出るので入れない。回答の段階には常に会話を渡す
- 質問の解析では `response_format: json_schema` を使う。400 が返ったらスキーマ指定なしで頼み直し、JSON として読めなければ質問文をそのまま `semantic_query` にする
- 接続できないときは 503、LM Studio がエラーを返したときは 502。文言は `main.py` の定数を使う
- コンテナは `TZ=Asia/Tokyo`。質問の解析に渡す「今日の日付」はこの時刻帯で決まる

## 実環境のセットアップで分かったこと（2026-11-28）

- **LM Studio と Bionic を取り違えやすい。** 公式サイトでは別アプリの「Bionic」が目立つように案内されていて、Bionic にはモデル検索や API サーバーの機能が無い。
  入れるのは LM Studio 本体（左メニューに Chat / Model Server / Library / Model Search がある）
- LM Studio 0.4 系では「Discover」は **「Model Search」** という名前。サーバーは Developer →「Local Server」で、Status のスイッチを入れる
- **「Serve on Local Network」は初期状態でオフ。** 「Reachable at」が `127.0.0.1` のままだとコンテナからつながらない
- **API 識別子はモデル名と一致しない。** 実際の値: `qwen/qwen3-4b-2507`（会話）、`text-embedding-multilingual-e5-large-instruct`（埋め込み、1024 次元）
- 使っているモデル: 埋め込みは Ralriki の multilingual-e5-large-instruct-GGUF（Q8_0）、会話は lmstudio-community の Qwen3-4B-Instruct-2507（Q4_K_M）。
  思考モード付きのモデル（`Qwen3-8B` など）は答えに考え中の文章が混ざるので避ける
- **Docker が LM Studio とは別のマシンで動いている場合**（VS Code の SSH 接続先など）、`host.docker.internal` ではつながらない。
  `.env` の `LMSTUDIO_BASE_URL` に LM Studio を動かす PC の LAN の住所（`http://<LAN の IP>:1234/v1`）を書く。DHCP だと変わることがある
- 接続の確認は `docker compose run --rm --no-deps backend python -c "..."` で、`/v1/models` の取得と、埋め込み・会話を1回ずつ呼ぶ
- 速度の実測（Qwen3-4B Q4_K_M）: CPU のみで毎秒約 4 トークン（1 問に数分かかり、タイムアウトの危険あり）、GPU ありで毎秒約 37 トークン（1 問あたり約 5〜40 秒。答えが長い一覧になるほど長い）。
  LM Studio のログに出る `failed to fit params ... n_gpu_layers already set` は、全層を GPU に載せる設定のため自動調整を省いたという意味で、問題ない
- 実データの取り込み結果: 2,603 件・約 185 秒。地名は 317 件中 314 件取得（3 件は NOT_FOUND）
- Places API キーは「API の制限」で Places API (New) だけに絞る。**キーをチャットに貼らせない**（`.env` にユーザー自身が書く）。
  キーの有無は `grep -q '^GOOGLE_MAPS_API_KEY=.\+' .env` で確かめ、値は表示しない
- `data/timeline.json` はユーザーの実データ（外部に送らない）。元ファイルの場所はユーザーに聞く

## 開発の進め方

- バックエンドはテストを先に書く。LM Studio と Places API は、テスト内の偽物（`tests/conftest.py` の `FakeEmbedder`・`FakeHttp`、`test_chat.py` の `FakeChat`）に差し替える
- FastAPI の依存（`get_settings`・`get_embedder`・`get_chat`・`lmstudio_ok`）は `app.dependency_overrides` で差し替えられる
- 画面の文言・エラーメッセージは日本語
- 「ヒットした」「答えが出た」だけで正しいと判断しない。小さなテストデータでは見えず、実データやデータの中身を見て初めて分かった誤りが多い
  （executemany の遅さ、回答の段階の日付、京都/東京都、会話履歴による期間の引き継ぎ、fts の 1 文字索引、使われていない HNSW 索引、
  実データは時系列順なのに「順不同」と思い込んでいたこと）。LLM の出力は 1 回でなく複数回試して確かめる
- 今は見送っている改善:
  - 期間と地域の両方で 0 件のとき、地域の条件を外して検索する（期間の条件を外すほうが自然な場合がある。「去年の夏に札幌行った？」で○○以外の記録をもとに答えうる）
  - 地域名を含まない施設名だけの質問（例: 施設名＋「乗ったのはいつ？」）は絞り込まれず、似ている順に 30 件まで埋めるので、無関係な記録（生活圏のお店など）が根拠に混ざる
  - multilingual-e5 系モデルの `query:` / `passage:` 接頭辞
  - チャット処理中に取り込むとデータベースが使用中でエラーになる件
  - LM Studio が止まっているときに health の応答が最大 2 秒待つ件
