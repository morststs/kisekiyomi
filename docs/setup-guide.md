# Kisekiyomi セットアップ手順書

Google マップのタイムラインを、ブラウザのチャットで検索できるようにするまでの手順です。
LM Studio は Windows（ホスト）で動かし、アプリ本体は Docker で動かす前提で書いています。

## 全体の流れ

1. Google マップからタイムラインを書き出す
2. Places API のキーを作る
3. LM Studio を入れ、モデルを2つダウンロードする
4. LM Studio の API サーバーを起動する
5. `.env` を書く
6. コンテナから LM Studio につながるか確かめる
7. 取り込みを実行する
8. 起動してブラウザで開く

所要時間の目安は、モデルのダウンロードを含めて 30 分〜1 時間です。

---

## 1. タイムラインを書き出す

1. スマホの Google マップで、プロフィール → **「タイムライン」** を開きます。
2. 右上のメニュー（︙）→ **「位置情報とプライバシーの設定」** → **「タイムライン データをエクスポート」** を選びます。
3. 書き出した JSON ファイルを PC に移し、このリポジトリの **`data/timeline.json`** として置きます。

> `data/` には行動履歴が入ります。git の管理対象外にしてありますが、共有やコミットはしないでください。

## 2. Places API のキーを作る

タイムラインのデータには地名が入っていないので、placeId から地名を引くために使います。
外部へ送るのは placeId だけで、日時や座標は送りません。

1. [Google Cloud コンソール](https://console.cloud.google.com/) でプロジェクトを作ります（既存のものでも構いません）。
2. **課金アカウントを登録します**。無料枠の範囲で使う場合でも、登録は必要です。
3. 「API とサービス」→「ライブラリ」で **「Places API (New)」** を探して有効にします。
   旧版の「Places API」とは別物なので注意してください。
4. 「API とサービス」→「認証情報」→「認証情報を作成」→ **「API キー」** でキーを作ります。
5. 作ったキーの設定画面で、「API の制限」を **「Places API (New)」だけ** にします。
   作成時に「API キーを保護する」画面が出たら、制限の種類は **「API の制限」** を選びます（ウェブサイト・IP アドレス・Android・iOS は選びません）。
6. 「お支払い」→ **「予算とアラート」** で、少額（例: 500 円）の予算アラートを設定しておくと安心です。

**費用の目安**: 施設名を取るので「Place Details Pro」という料金区分になり、無料で使えるのは毎月 5,000 回です。
問い合わせるのは placeId の数だけで、サンプルデータでは 317 回でした。一度取った地名は保存して使い回すので、2 回目以降は呼びません。

## 3. LM Studio を入れて、モデルをダウンロードする

### 3-1. インストール

1. https://lmstudio.ai/download から **「LM Studio」本体** の Windows 版を入れます。
   - ⚠️ 公式サイトでは **「Bionic」** という別のアプリが目立つように案内されています。
     Bionic には、このツールで必要なモデル検索や API サーバーの機能がないので、入れるのは **LM Studio** のほうです。
   - 起動したとき、ウィンドウの上部に「LM Studio」と表示され、左のメニューに「Chat / Model Server / Library / Model Search」が並んでいれば正解です。
2. 目安の性能: メモリ 16GB 以上。**GPU のある PC を強くおすすめします**。
   実測では、会話用モデル（Qwen3-4B Q4_K_M）の生成速度が CPU のみで毎秒約 4 トークン、GPU ありで毎秒約 37 トークンでした。
   CPU のみだと、1 回の質問に数分かかり、タイムアウトすることがあります。

### 3-2. モデルを探してダウンロードする（左メニュー「Model Search」）

> 古い記事では「Discover」と書かれていることがありますが、今の版では **「Model Search」** という名前です。

| 用途 | 検索する名前 | 選ぶもの | ファイル |
|---|---|---|---|
| 埋め込み用 | `multilingual-e5-large-instruct` | 作者 **Ralriki** の `multilingual-e5-large-instruct-GGUF`（ダウンロード数が一番多いもの） | **`Q8_0`**（無ければ `F16`、`Q6_K`、`Q5_K_M` の順） |
| 会話用 | `Qwen3-4B-Instruct-2507` | 作者が `lmstudio-community` か `Qwen` のもの | **`Q4_K_M`** |

- 会話用は、性能に余裕があれば `gemma-3-12b` などの大きいモデルでも構いません。
  ただし、**考えている途中の文章を出すモデル（思考モード付きの `Qwen3-8B` など）は避けてください**。答えに考え中の文章が混ざることがあります。
- 同じ名前の候補がたくさん出たときは、ダウンロード数が多く、作者がはっきりしているものを選びます。
- ダウンロードしたモデルは、左メニューの **「Library」** で確認できます。

## 4. LM Studio の API サーバーを起動する

左メニューの **Developer → 「Local Server」**（または「Model Server」）を開きます。

1. 上部の **「Server Settings」** を開き、**「Serve on Local Network」をオン** にします。
   初期設定のままだと、同じ PC の中からしかつなげません。Docker のコンテナからつなぐには、この設定が必要です。
2. 左上の **「Status: Stopped」のスイッチ** をオンにして、Running にします。
   Windows のファイアウォールの確認が出たら「許可」を押します。
3. 右上の **「+ Load Model」**（`Ctrl + L`）で、ダウンロードした **2 つのモデルを両方** 読み込みます。
4. 「Loaded Models」に 2 つ並んだら、それぞれをクリックし、右側に出る **API 識別子**（API identifier）を控えます。
   実際の例: `text-embedding-multilingual-e5-large-instruct`、`qwen/qwen3-4b-2507`
   （モデル名と識別子は一致しないことがあります。必ず画面の表示をコピーしてください）
5. 上部の **「Reachable at」** が `http://192.168.x.x:1234` のような LAN の住所になっていることを確認します。
   `http://127.0.0.1:1234` のままなら、「Serve on Local Network」がオフです。
6. 念のため、左メニューの「Chat」で短い質問をし、下の Server Logs の `tg =` の数字（1 秒あたりの生成量）を見ます。
   数十以上なら GPU で動いています。一桁なら、モデルの「Load」タブで **GPU Offload を最大** にして読み込み直してください。

> 「Supported endpoints」の「OpenAI-compatible」タブに `/v1/embeddings` と `/v1/chat/completions` が出ていれば、このツールから使えます。

**PC を再起動したら**: LM Studio を起動し、サーバーのスイッチをオンにして、2 つのモデルを読み込み直してください。
Server Settings で、起動時に自動でサーバーを立ち上げる設定にしておくと楽です。

## 5. `.env` を書く

リポジトリの直下で:

```bash
cp .env.example .env
```

`.env` を開いて、次の 4 か所を書き換えます。

```
GOOGLE_MAPS_API_KEY=（手順2で作ったキー）
LMSTUDIO_BASE_URL=http://host.docker.internal:1234/v1
EMBEDDING_MODEL=（手順4で控えた埋め込みモデルの識別子）
CHAT_MODEL=（手順4で控えた会話モデルの識別子）
```

`LMSTUDIO_BASE_URL` は、次の手順 6 でつながらなかった場合に書き換えます。

## 6. コンテナから LM Studio につながるか確かめる

> API キーはチャットや AI アシスタントに貼り付けないでください。`.env` に直接書き込みます。

```bash
docker compose build
docker compose run --rm backend python -c "import httpx, os; print(httpx.get(os.environ['LMSTUDIO_BASE_URL'] + '/models', timeout=5).text)"
```

読み込んだ 2 つのモデルの名前が表示されれば、つながっています。手順 7 に進んでください。

### つながらないとき

まず、**Docker がどこで動いているか** を確かめます。`LMSTUDIO_BASE_URL` には、Docker が動いているマシンから見た LM Studio の住所を書く必要があるためです。

| Docker の動かし方 | `LMSTUDIO_BASE_URL` に書くもの |
|---|---|
| LM Studio と同じ Windows PC の **Docker Desktop** | `http://host.docker.internal:1234/v1`（初期値のまま） |
| 同じ Windows PC の **WSL の中に直接入れた Docker** | 下の「WSL の場合」を参照 |
| **別のマシン**（VS Code の「SSH:」接続先など） | `http://<Windows PC の LAN の IP アドレス>:1234/v1` |

- **WSL の場合**: `host.docker.internal` は Windows ではなく WSL を指すので、つながりません。次のどちらかで対処します。
  - Windows の `%UserProfile%\.wslconfig` に次の 2 行を書き、PowerShell で `wsl --shutdown` を実行して WSL を再起動します（ミラーモード）。
    ```
    [wsl2]
    networkingMode=mirrored
    ```
  - または、Windows の PowerShell で `ipconfig` を実行し、「vEthernet (WSL)」の IPv4 アドレスを `http://<そのアドレス>:1234/v1` の形で書きます。
- **別のマシンの場合**: Windows の PowerShell で `ipconfig` を実行し、Wi-Fi か有線 LAN の IPv4 アドレス（例: `192.168.1.23`）を使います。
  2 台が同じネットワークにつながっている必要があります。
- どの場合も、次の 2 点を確認してください。
  - LM Studio の「Serve on Local Network」がオンになっていること（手順 4-1）
  - Windows のファイアウォールで LM Studio の通信が許可されていること（「Windows Defender ファイアウォールを介したアプリの許可」で確認できます）

## 7. 取り込みを実行する

```bash
docker compose run --rm backend python -m app.ingest
```

- 実行すると、次の 3 つを順に行います。
  - タイムラインを読み込む
  - placeId から地名を取る（「地名を取得中 n/317」と表示されます）
  - LM Studio で文章をベクトルにする
- 最後に「完了: 記録 ○件 / 地名取得 ○件 …」と出れば成功です。
- 時間の目安は数分です（実測: GPU ありの PC で、記録 2,603 件・地名 317 件の初回取り込みが約 3 分）。ベクトル化の時間は、PC の性能（特に GPU の有無）で大きく変わります。
- 何度実行しても、取得済みの地名と作成済みのベクトルは使い回します。タイムラインを書き出し直したときは、`data/timeline.json` を置き換えて、同じコマンドを実行してください。
- 地名を取れなかった場所を取り直すときは、`--retry-failed` を付けて実行します。

## 8. 起動してブラウザで開く

```bash
docker compose up -d
```

ブラウザで **http://localhost:8080** を開きます。

- 画面の右上に **「● LM Studio 接続中 / ○件」** と出ていれば準備完了です。
- 「去年の夏に行った場所は？」「奈良公園に最後に行ったのはいつ？」のように質問してください。
- 答えの下にある「根拠の記録」から、それぞれの場所を Google マップで開けます。

止めるときは `docker compose down` を実行します。データは `data/` に残ります。

---

## 困ったとき

| 症状 | 原因と対処 |
|---|---|
| LM Studio に「Discover」が無い | 今の版では「Model Search」という名前です（手順 3-2） |
| 開いたアプリに Model Search や Developer が無い | Bionic を開いています。LM Studio 本体を入れてください（手順 3-1） |
| 取り込みで「GOOGLE_MAPS_API_KEY が未設定です」 | `.env` にキーを書いてください（手順 5） |
| 取り込みで「EMBEDDING_MODEL が未設定です」 | `.env` に埋め込みモデルの識別子を書いてください |
| 1 回の質問にとても時間がかかる | GPU が使われていません（手順 4 の 6）。GPU ありの PC では 1 問あたり 5〜40 秒ほどです（答えが長い一覧になるほど長くなります） |
| 取り込みの地名がすべて「不明な場所」 | API キーの制限、または「Places API (New)」が有効になっていないことが原因です。直したら `--retry-failed` を付けて取り込み直します |
| 画面に「データ未作成」と出る | 手順 7 の取り込みがまだ終わっていません |
| 画面に「LM Studio 未接続」と出る／チャットで「LM Studio に接続できません」 | LM Studio のサーバーが止まっているか、住所が違います（手順 4、手順 6） |
| チャットで「LM Studio がエラーを返しました」 | モデルが読み込まれていないか、`.env` の識別子が違います。LM Studio の「Loaded Models」を確認してください |
| 取り込み中に「データベースが使用中」のエラー | チャットの処理と重なりました。少し待ってから、もう一度実行してください |
| 埋め込みモデルを変えた | `.env` を書き換えて取り込み直すと、ベクトルは自動で作り直されます |
