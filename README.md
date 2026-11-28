# Kisekiyomi

Google マップのタイムライン（スマホからエクスポートした `Timeline.json`）を検索するチャットツールです。
「去年の夏に奈良でどこへ行った？」のように聞くと、行った場所と日時を答えます。

- 地名: Google Places API（placeId → 施設名・住所）。送るのは placeId だけです
- 埋め込み・回答: LM Studio（ローカル LLM）
- 検索: DuckDB（ベクトルの類似度 + fts による全文検索のハイブリッド）
- 画面: Svelte（http://localhost:8080）

## 準備

詳しい手順（Places API キーの作り方、LM Studio のインストール、ネットワークの設定、困ったとき）は
[docs/setup-guide.md](docs/setup-guide.md) を参照してください。

1. **タイムラインを置く**: スマホの Google マップ →「タイムライン」→ 設定 →「タイムライン データをエクスポート」で書き出した JSON を
   `data/timeline.json` として置きます。
2. **Places API キー**: Google Cloud で「Places API (New)」を有効にして API キーを作成します。
   取り込み時に placeId の数（目安: 数百件）だけ Place Details を呼びます。無料枠内に収まる見込みですが、
   念のため予算アラートか 1 日あたりの上限を設定してください。
3. **LM Studio**: 埋め込みモデル（例: multilingual-e5 系）とチャットモデルを読み込み、Developer タブで Server を起動します。
   ほかのマシンから使う場合は「Serve on Local Network」を有効にしてください。
4. **設定**: `cp .env.example .env` して、API キーと LM Studio のモデル識別子を書きます。

## 起動

```bash
docker compose build
docker compose run --rm backend python -m app.ingest   # 初回の取り込み（数分）
docker compose up -d                                   # http://localhost:8080
```

- 取り込みは何度実行しても、取得済みの地名と作成済みのベクトルは再利用します。
  タイムラインを書き出し直したときは、ファイルを置き換えて同じコマンドを実行してください。
- 地名を取得できなかった placeId を取り直すときは `--retry-failed` を付けます。
- 埋め込みモデルを変えた場合は、自動的にベクトルを作り直します。

## 開発

```bash
cd backend && uv run pytest        # バックエンドのテスト
cd frontend && npm install && npm run dev   # 画面（/api は localhost:8000 へ転送）
```

## 注意

- Places API の利用規約では、placeId 以外の内容（名前・住所）の長期保存は原則として認められていません。
  このツールは個人利用として、取得結果を `data/itudoko.duckdb` に保存して再利用します。
- `data/` には行動履歴が入ります。共有・コミットしないでください（`.gitignore` 済み）。

## ライセンス

[MIT License](LICENSE)
