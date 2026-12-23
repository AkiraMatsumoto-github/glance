# glance

GA4・Search Console・Bing・Cloudflare のデータを取り込み、管理コンソールで AI に質問すると集計結果をグラフ・表で返す分析ツール（AI の部分はまだ作っていない）。最初は LogiShift で使い、将来は外販する。

## いまできること

[roadmap.md](docs/01_design/roadmap.md) §1。

- リアルタイム（`/`）: Google でログインし、GA4 のリアルタイムの数字を出す
- SEO（`/seo`）: Search Console・Bing から取り込んだ数字（合計・日ごとの推移・インデックス・クエリ・ページ。Google は Discover も）。
  取り込みは、ログイン中に画面を開いたときに API が裏で行う（連携ごとに1日1回。新しいサイトは3ヶ月前の月初から。[technical_design.md](docs/01_design/technical_design.md) §6.5）
- GA4（`/ga4`）: GA4 から取り込んだ数字（PV・セッション・UU・滞在時間の推移、チャネル・参照元/メディア、デバイス・新規/リピーター、
  ページ・国・イベント）。取り込みは、ログイン中に画面を開いたときに API が裏で行う（サイトごとに1日1回。新しいサイトは3ヶ月前の
  月初から。1時間ごとの数字は昨日までの14日と今日だけ。今日の分は途中の数で、「更新」を押すと取り直す。[technical_design.md](docs/01_design/technical_design.md) §6.7、[screen_design.md](docs/01_design/screen_design.md) §10）
- 設定（`/settings/sites`）: GA4 のプロパティの追加と、Search Console・Bing・Cloudflare の連携。ログイン中のアカウントとログアウトもここ
- デモ（`/demo`）: ログインせずに、ダミーの数字で上の画面を見る
- SNS（`/sns`）: Buffer で送った X・Threads の投稿ごとの表示・いいね・返信・リポストと、記事への流入（GA4）を見る（[sns_design.md](docs/01_design/sns_design.md)）。
  取り込みは、ログイン中に画面を開いたときに API が裏で行う（紐づけごとに1日1回。送信から14日以内の投稿を読み直す。初めては3ヶ月前の月初から。[data_sources.md](docs/01_design/data_sources.md) §9）
- アクセス（`/access`）: Cloudflare から取り込んだリクエストの数字（クローラー・UA・ページ・ブロック・チャレンジ。IP は取らない）で、不審なボットやリクエストの増えすぎを見る（[screen_design.md](docs/01_design/screen_design.md) §9）。
  取り込みは、ログイン中に画面を開いたとき、前に取ってから10分たっていれば行う（1日ごとはずっと貯め、1時間ごとは直近48時間だけ。[data_sources.md](docs/01_design/data_sources.md) §8）
- プライバシーポリシー（`/privacy`）・利用規約（`/terms`）: Google の同意画面の設定に入れるページ（[screen_design.md](docs/01_design/screen_design.md) §8）。
  取り込むもの・使い道・保存のしかたを変えたら、プライバシーポリシーも直す

## 本番

- **URL**: https://glance.crosia.jp （ログイン）、https://glance.crosia.jp/demo （ログイン不要のデモ）
- **動いている所**: LeadHub と同じ VPS。`glance-api`（API と画面。取り込みもこの中で動く）、`glance-cloudflared`（Glance 用の Cloudflare Tunnel）、Glance 用の DB のコンテナ `glance-db`（[technical_design.md](docs/01_design/technical_design.md) §8、[infrastructure_design.md](docs/01_design/infrastructure_design.md)）
- **出し方**: main に push してから、手元で `scripts/deploy_prod.sh`（手元の `.env` に `GLANCE_PROD_SSH` を書いておく）。最初の開設は [deploy/vps_setup.md](deploy/vps_setup.md)
- **ふだんの運用**（ログ・取り込み・ログインできる人・鍵の入れ替え・戻し方）: [deploy/vps_setup.md](deploy/vps_setup.md) §11〜§13
- **ログイン**: 中に入れるのは、VPS の `/etc/glance/glance.env` の `GLANCE_ALLOWED_EMAILS` に書いた人だけ。Google の審査は受けていないので、同意画面の前に「このアプリは Google で確認されていません」と出る（「詳細」→「glance.crosia.jp（安全ではないページ）に移動」で進む）。審査を受けるまで、同意できるのは100人まで（[infrastructure_design.md](docs/01_design/infrastructure_design.md) §5）

## 手元で動かす

Google・Bing を使わずに、ダミーの数字で動かすこともできる（フェイクモード。[technical_design.md](docs/01_design/technical_design.md) §11）。

1. `.env.example` を `.env` に写し、値を入れる。
   - `GLANCE_DB_PASSWORD`: 手元で決めた長いランダムな文字列
   - `GLANCE_DATABASE_URL`: `postgresql+psycopg://glance:<GLANCE_DB_PASSWORD の値>@127.0.0.1:5434/glance`
   - `GLANCE_ALLOWED_EMAILS`: ログインに使う Google アカウントのメールアドレス（フェイクモードでは、最初のアドレスとしてログインする）
   - `GLANCE_PUBLIC_URL`: `http://localhost:3100`
   - Google でログインするとき: `GLANCE_GOOGLE_CLIENT_ID`・`GLANCE_GOOGLE_CLIENT_SECRET`（GCP の OAuth クライアント。リダイレクト URI に `http://localhost:3100/api/auth/callback` を登録）と、`GLANCE_TOKEN_KEY`（作り方は technical_design.md §5）。`GLANCE_FAKE_GOOGLE` は空
   - ダミーの数字で動かすとき: `GLANCE_FAKE_GOOGLE` を `1`
2. DB を起動し、テーブルを作る。

   ```bash
   docker compose up -d
   uv sync
   uv run alembic upgrade head
   ```

3. API と画面を起動する（端末を2つ使う）。

   ```bash
   uv run uvicorn glance.main:create_app --factory --host 127.0.0.1 --port 8101 --reload
   cd web && npm install && npm run dev
   ```

4. http://localhost:3100 を開き、「Google でログイン」→「設定」で GA4 のプロパティを追加 →「リアルタイム」。
5. Search Console・Bing の数字を見るときは、「設定」で連携する（GA4 は、プロパティを追加したサイトの分を取り込む）。ログイン中に画面を開くと、API が裏で取り込む（連携ごとに1日1回。SEO・GA4 の画面に「取り込み中…」が出て、終わると数字が出る）。
   手で取りたいとき・様子を見たいときは、取り込みのコマンドも使える（表・期間・行数・成否を1行ずつ出す）:

   ```bash
   uv run python -m glance.sync                 # 連携した全サイトの Search Console・Bing・Cloudflare・GA4
   uv run python -m glance.sync --source bing   # Bing だけ（gsc・cloudflare・ga4 も選べる。--site <サイト ID> で絞れる）
   uv run python -m glance.sync --months 16     # Search Console・GA4 の過去分（初回は3ヶ月前からなので、それより前が要るとき）
   ```

**暗号化の鍵を入れ替えたとき**: `GLANCE_TOKEN_KEY` を「新しい鍵,古い鍵」にしてから `uv run python -m glance.rekey`。`--check` で 0件になったら古い鍵を外す（手順は technical_design.md §5）

**テスト**: `uv run pytest`（手元の DB コンテナに `glance_test` を作って使う）、`cd web && npm run lint`。いつ何を流すかは下の「テストの決まり」

**画面の自動テスト**（ブラウザで動かす。ふだんの `uv run pytest` では飛ばす）: `cd web && npm run build` で画面を書き出してから、`GLANCE_E2E=1 uv run pytest tests/e2e`。ブラウザは `uv run playwright install chromium` で入れる（別の場所のものを使うときは `GLANCE_E2E_CHROMIUM` に実行ファイルのパス）

**本番と同じ形で見る**: `cd web && npm run build` で `web/out` に書き出すと、API（8101）が画面も出す。http://127.0.0.1:8101 を開く。

## テストの決まり

CI は使わず、直した人（Claude も含む）が手で流す。

**直し終えたら流すもの**（変えたものに当てはまる行を全部）

| 変えたもの | 流すもの |
|---|---|
| 設計書・README・コメントだけ | なし |
| Python（`src/`・`tests/`・`migrations/`） | `uv run pytest` と `uvx pyflakes src tests`。pytest は全部で十数秒なので、ファイルを絞らない |
| 画面（`web/`） | `cd web && npm run lint && npx tsc --noEmit && npm run build` |
| 画面の動き（画面の移動・ボタン・API の呼び方）、API の応答の形、ログイン | 上に加えて、画面の自動テスト（`npm run build` の後に `GLANCE_E2E=1 uv run pytest tests/e2e`） |

- 迷ったら `scripts/check.sh` で全部流す（1分ほど）。
- 直している途中は、関係するファイルだけ流してよい。

**結果の扱い**

- 報告には、流したものと結果（通った・飛ばした・失敗した件数）を書く。流さなかったものがあれば、そう書く。
- 失敗したら直してから報告する。直せなければ、失敗したまま、その出力を付けて報告する。

**テストを足すとき**

- 不具合を直したら、その不具合が起きる形のテストを足す（同じ不具合を2度出さないため）。
- API・取り込みを足したら、決めた動きに加えて「ログインが要る」「ほかの顧客のものに触れない」を確かめる。デモの API は「DB・Google・Bing に触れない」を確かめる。
- テストでは本物の Google・Bing・Cloudflare につながない（ダミーか差し替え。`tests/conftest.py` の `google`・`bing`・`cloudflare`）。

**注意**: pytest は `.env` の DB サーバーに `glance_test` を作り直す。`.env` の DB を本番に向けたまま流さない。

## 設計書

| ファイル | 内容 |
|---|---|
| [docs/01_design/overview.md](docs/01_design/overview.md) | 企画・システム概要（ターゲット、目的、競合との差別化、全体の構成） |
| [docs/01_design/roadmap.md](docs/01_design/roadmap.md) | 開発計画（いまの状態、段階ごとの作業、決めること） |
| [docs/01_design/data_sources.md](docs/01_design/data_sources.md) | データ取得（GA4・GSC・Bing のバッチ、GA4 リアルタイム） |
| [docs/01_design/database_design.md](docs/01_design/database_design.md) | DB 設計 |
| [docs/01_design/api_design.md](docs/01_design/api_design.md) | 集計 API（問い合わせ指定） |
| [docs/01_design/ai_query_design.md](docs/01_design/ai_query_design.md) | 生成 AI（全体サマリー・会話） |
| [docs/01_design/infrastructure_design.md](docs/01_design/infrastructure_design.md) | インフラ（ホスティング、ドメイン、ログイン、秘密の置き場所、バックアップ） |
| [docs/01_design/technical_design.md](docs/01_design/technical_design.md) | 技術構成（ライブラリ、ログインの手順、API、反映の手順） |
| [docs/01_design/screen_design.md](docs/01_design/screen_design.md) | 画面設計 |
| [docs/01_design/design_guideline.md](docs/01_design/design_guideline.md) | デザインガイドライン（色、文字、グラフの描き方） |
| [docs/01_design/sns_design.md](docs/01_design/sns_design.md) | SNS（Buffer 連携）の設計（画面・取り込み・API の回数。リアルタイムと GA4 のまとめ方の案を含む） |
| [docs/01_design/gsc_discover_design.md](docs/01_design/gsc_discover_design.md) | Search Console のディスカバーの取り込み（決めたこと・API で確かめたこと・数字の見方） |
| [deploy/vps_setup.md](deploy/vps_setup.md) | VPS の開設手順（Cloudflare・Google の設定を含む）と、ふだんの運用 |
