# glance 技術構成

作成日: 2026-11-26
状態: 初版（実装前）。1番目の段階（リアルタイム画面）で作る分を詳しく書く。2番目以降の分（日次バッチ、チャットなど）は、その段階の前に足す。

画面の設計は [screen_design.md](screen_design.md)、サーバーの置き方は [infrastructure_design.md](infrastructure_design.md)、リアルタイムのデータの取り方は [data_sources.md](data_sources.md) §5。

---

## 1. 構成の方針

**画面は Next.js の静的書き出し（`output: 'export'`）にし、VPS では FastAPI が API と画面の静的ファイルの両方を出す。常駐するのは FastAPI だけ。**

```
ブラウザ ──→ Cloudflare ──→ Tunnel ──→ FastAPI（127.0.0.1:8101）
                                         ├─ /api/*  … API（ログイン・サイト設定・リアルタイム）
                                         └─ /*      … 画面（Next.js で書き出した HTML・JS）
```

理由:

- 管理画面で、検索エンジンに見せるページがない。サーバーでの描画（SSR・ISR）は要らない。
- 画面と API が同じオリジンになる。ログインのクッキーをそのまま使え、画面と API の間の中継や共有シークレットが要らない。
- VPS に Node.js を常駐させずに済み、メモリが減る。画面のビルドは手元で行うので、VPS でのビルドの負荷もない。

静的書き出しの制約:

- Next.js のサーバーの機能（ミドルウェア、Route Handlers、サーバーでの描画、画像の最適化）は使わない。
- URL に ID を含む画面は、パスではなくクエリ文字列にする（例: `/conversations?id=12`）。書き出しの時点で ID がわからないため。

## 2. 言語・ライブラリ

| 区分 | 選定 |
|---|---|
| Python | 3.14、uv |
| API | FastAPI、uvicorn |
| DB | PostgreSQL 16、SQLAlchemy 2（非同期）、psycopg 3、Alembic |
| Google の API | `google-analytics-data`（Data API。リアルタイムも）、`google-analytics-admin`（プロパティの一覧・情報） |
| Google ログイン | `google-auth`・`google-auth-oauthlib`（Web サーバーの手順、ID トークンの検証） |
| 暗号化 | `cryptography` の Fernet |
| 画面 | Next.js（静的書き出し）、React、TypeScript、Tailwind CSS、shadcn/ui、Recharts |

グラフは Recharts を直接使う。shadcn/ui の Chart（`chart.tsx`）は、色を CSS として差し込むのに `dangerouslySetInnerHTML` を使うため使わない（§7）。
| 画面のパッケージ管理 | npm |

各ライブラリの版は、実装の最初にその時点の安定版で固める。

## 3. リポジトリの構成

```
glance/
├── src/glance/
│   ├── main.py         # FastAPI の起動。/api と画面の静的ファイルをまとめる
│   ├── config.py       # 環境変数の読み込み（§9）
│   ├── logs.py         # 秘密の値をログに出さない（§9）
│   ├── rekey.py        # 暗号化の鍵を入れ替えた後の暗号化し直し（python -m glance.rekey。§5）
│   ├── clients.py      # 外の API のクライアントと暗号化を作る（API とコマンドで共通。フェイクモードではダミー）
│   ├── keys.py         # Bing の API キー・Cloudflare の API トークンの API と取り出し（共通。§6.4）
│   ├── ids.py          # DB の番号の範囲（API の入口で断る）
│   ├── jst.py・http.py # 日本時間、外の API の待ち時間など
│   ├── auth/           # Google ログイン、セッション、クッキー（cookies.py）、トークンの暗号化
│   ├── google/         # Google（GA4 Data API・Admin API・Search Console API）の呼び出し。client.py が入口、real.py が本物、fake.py がダミー
│   ├── bing/           # Bing Webmaster API の呼び出し（client.py。本物とダミー）と、キーの API（routes.py）
│   ├── cloudflare/     # Cloudflare の API の呼び出し（client.py。本物とダミー）と、トークンの API（routes.py）
│   ├── realtime/       # リアルタイムの取得とサイト横断のまとめ
│   ├── sites/          # サイト設定（routes.py）、Search Console・Bing・Cloudflare の紐づけ（links.py）、Search Console のサイトの選び方（gsc.py）、顧客のサイトの取り出し（common.py）、デモ（demo.py）
│   ├── seo/            # SEO の画面の集計（service.py）、応答の形（schemas.py）、期間（periods.py）、デモ（demo.py）
│   ├── access/         # アクセスの画面。期間（periods.py）と応答の組み立て（build.py）は本物とデモで共通、数は本物（service.py）・デモ（demo.py）が取る。応答の形（schemas.py）、UA の照合と短い名前（bots.py）
│   ├── sync/           # 取り込み（画面を開いたときは auto.py、コマンドは python -m glance.sync。全体は runner.py、Search Console は gsc.py、Bing は bing.py、Cloudflare は cloudflare.py、GA4 は ga4.py、取得ログと取る範囲は common.py、Google の許可とやり直しは google.py。sitemap.py・values.py）
│   └── db/             # テーブルの定義、接続
├── migrations/         # Alembic
├── web/                # Next.js（静的書き出し）。app/（ページ）、components/（部品。realtime・seo・access・ga4・sites と共通の部品）、lib/（API・データの取り方・型・書式・指標の計算）
├── tests/              # pytest。e2e/ は画面の自動テスト（ブラウザで動かす。GLANCE_E2E=1 のときだけ）
└── docs/
（VPS に出すときに deploy/・scripts/ を足す。§8・§10）
```

## 4. ログイン（Google）

方針は [infrastructure_design.md](infrastructure_design.md) §5。ここでは手順を書く。**OAuth は FastAPI で受ける。** 更新トークンを使うのは API なので、トークンが画面側のコードに出ないようにする。

**流れ**

1. 画面の「Google でログイン」→ `GET /api/auth/login`。
2. サーバーが `state` と PKCE の `code_verifier` を作り、期限10分のクッキー（下の「クッキー」）に入れて、Google の同意画面へ送る。
   - 許可の範囲: `openid`・`email`・`profile`・`analytics.readonly`・`webmasters.readonly`
   - `access_type=offline`（更新トークンをもらう）
3. Google から `GET /api/auth/callback` に戻る。`state` を照合し、認可コードをトークンに替える。
4. ID トークンを検証する（発行元、宛先、期限、メールアドレスが確認済みか）。サーバーと Google の時計のずれは10秒まで認める（既定の0秒だと、手元の時計が1秒遅れているだけで「発行時刻より前」として断られた。2026-11-28）。
5. メールアドレスが許可リスト（`GLANCE_ALLOWED_EMAILS`）になければ、ログイン画面に戻して「このアカウントは使えません」と出す。トークンは保存しない。
6. 利用者（`users`）を作るか更新し、更新トークンを暗号化して入れる。初めての人には、その人だけの顧客（`tenants`）を作る。サイト・連携・Bing のキー・取り込んだ数字は顧客ごとに分かれるので、ほかのアカウントのものは見えない（2026-11-28 利用者の決定）。
7. セッションを作り、`/` へ戻す。

**更新トークンがもらえないとき**: Google は、2回目以降の同意では更新トークンを返さない。戻ってきたときに更新トークンがなく、保存済みのものもないときは、`prompt=consent` を付けてもう一度同意画面へ送る。保存済みの更新トークンが失効したとき（API が `reauth_required` を返したとき）は、ログイン画面のボタンが `prompt=consent` 付きになり、同意画面を出してもらい直す。

**セッション**

- ランダムな ID をクッキーに入れる。DB（`sessions`）には ID のハッシュだけを入れる。
- 期限は30日。ログアウトで消す。
- 書き込みの要求（POST・PATCH・DELETE）は JSON だけを受ける。`SameSite=Lax` と合わせて、別のサイトからの書き込み（CSRF）を防ぐ。

**クッキー**（`glance/auth/cookies.py`。2026-11-28 セキュリティレビューの対応）

- どれも `HttpOnly`・`SameSite=Lax`・`Path=/`。名前は、セッションが `glance_session`、同意画面から戻るまでの照合が `glance_oauth_state`・`glance_oauth_verifier`。
- 本番（`GLANCE_PUBLIC_URL` が https）では `Secure` にし、名前に `__Host-` を付ける（`__Host-glance_session` など）。`__Host-` のクッキーは `Secure`・`Path=/`・Domain なしでしか置けないので、同じ親ドメインのほかのサブドメインから同じ名前のクッキーを差し込まれない（セッションの押しつけ、ログインの state の書き換えを防ぐ）。手元（http://localhost）は `Secure` にできないので付けない。

**応答のヘッダー**: 全部の応答（画面・API）に `X-Frame-Options: DENY`・`Content-Security-Policy: frame-ancestors 'none'`（ほかのサイトのフレームに埋め込ませない）と `X-Content-Type-Options: nosniff` を付ける（`glance/main.py`）。

**Google の API を呼ぶとき**

- 利用者ごとに、更新トークンから作った認証情報（`google.oauth2.credentials.Credentials`）をメモリに持つ。アクセストークン（約1時間）が切れたら、ライブラリが自動で取り直す。
- 更新トークンが失効していたら（`invalid_grant`）、API は 401 と `{"code": "reauth_required"}` を返す。画面は「ログインし直してください」と出す。

## 5. トークンの暗号化

- Fernet（`cryptography`）で暗号化して DB に入れる。鍵は `/etc/glance/glance.env` の `GLANCE_TOKEN_KEY`。作り方は `uv run python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"`（出てきた値を env に直接書き、どこにも貼らない）。
- 対象は、Google の更新トークン（`users.refresh_token_encrypted`）、Bing の API キー（`bing_keys.key_encrypted`）、Cloudflare の API トークン（`cloudflare_tokens.token_encrypted`。2026-11-29 に足した）。
- 鍵を入れ替える手順（`glance/rekey.py`。本番では人が VPS で打つ）:
  1. 新しい鍵を作り、`GLANCE_TOKEN_KEY` を「新しい鍵,古い鍵」と並べて API を再起動する。暗号化は先頭の鍵で行い、復号は並べたどの鍵でもできる（`MultiFernet`）。
  2. `uv run python -m glance.rekey` で、古い鍵で暗号化した値を新しい鍵で暗号化し直す。どの鍵でも復号できない値が1つでもあれば、何も書き換えずに止める（古い鍵を並べ忘れたときに値を壊さないため）。表示するのは件数と行の ID だけで、値は出さない。
  3. `uv run python -m glance.rekey --check` で「古い鍵のまま 0件」になったら、`GLANCE_TOKEN_KEY` から古い鍵を外して再起動する。

## 6. API

`/api/auth/login`・`/api/auth/callback` 以外は、ログインが要る。サイトは、ログイン中の利用者の顧客（`tenant_id`）のものだけを扱う。

| メソッド・パス | 内容 |
|---|---|
| `GET /api/auth/login` | Google の同意画面へ送る（§4） |
| `GET /api/auth/callback` | Google から戻る。ログインを済ませて `/` へ |
| `POST /api/auth/logout` | セッションを消す |
| `GET /api/me` | ログイン中の利用者（メールアドレス）。未ログインなら 401 |
| `GET /api/ga4/properties` | ログインしたアカウントが見られる GA4 のプロパティの一覧（Admin API の `accountSummaries.list`）。アカウントごとにまとめ、追加済みかどうかも付ける |
| `GET /api/sites` | サイトの一覧（並び順）。各サイトは `{"id", "name", "ga4_property_id", "links"}`（並び順とタイムゾーンは DB にだけ持ち、返さない） |
| `POST /api/sites` | サイトを追加する。GA4 のプロパティ ID を受け取り、名前とタイムゾーンを Admin API の `properties.get` から取って入れる。GA4 の接続設定（`connections`）も作る |
| `PATCH /api/sites/{id}` | 名前・並び順を変える |
| `DELETE /api/sites/{id}` | サイトを消す（接続設定も消す） |
| `GET`・`PUT /api/sites/{id}/gsc`、`GET`・`POST /api/bing/keys`、`PUT /api/bing/keys/{id}`、`GET /api/bing/keys/{id}/sites`、`PUT /api/sites/{id}/bing` | Search Console・Bing の紐づけ（§6.4） |
| `GET`・`POST /api/cloudflare/tokens`、`PUT /api/cloudflare/tokens/{id}`、`GET /api/cloudflare/tokens/{id}/zones`、`PUT /api/sites/{id}/cloudflare` | Cloudflare の紐づけ（§6.4） |
| `GET /api/realtime` | 全サイトのリアルタイムを取る（§6.1） |
| `GET /api/demo/realtime` | デモ用のダミーの数字（§6.2）。ログイン不要 |
| `GET /api/seo` | 取り込んだ Search Console・Bing の数字（§6.5） |
| `GET /api/access`・`/api/access/sites/{id}`・`/api/access/sites/{id}/item`・`/api/access/crawlers`・`/api/access/crawlers/item` | 取り込んだ Cloudflare の数字（アクセスの画面。§6.6） |
| `POST /api/sync`・`POST /api/sync/refresh`・`GET /api/sync` | 画面を開いたとき・「更新」を押したときの取り込み。`/api/sync` の POST はまだの紐づけがあれば裏で取り込みを始め、`/api/sync/refresh` は頼んだソースの、取り終えていない紐づけ（失敗したままのものなど）を取り込み、GET は様子を聞く。どれも `{"running": [取り込み中のソース], "finished": {ソース: 取り込みが終わった回数}}`（§6.5） |
| `GET /api/demo/seo` | SEO の画面のデモ用のダミーの数字（§6.3）。ログイン不要 |
| `GET /api/demo/access`・`/api/demo/access/sites/{id}`・`/api/demo/access/sites/{id}/item`・`/api/demo/access/crawlers`・`/api/demo/access/crawlers/item` | アクセスの画面（Cloudflare）のデモ用のダミー（§6.6）。ログイン不要 |
| `GET /api/ga4`・`/api/ga4/rows`・`/api/ga4/flows/item` | 取り込んだ GA4 の数字（GA4 の画面。§6.7） |
| `GET /api/demo/ga4`・`/api/demo/ga4/rows`・`/api/demo/ga4/flows/item` | GA4 の画面のデモ用のダミー（§6.7）。ログイン不要 |
| `GET /api/demo/sites`・`/api/demo/ga4/properties`・`/api/demo/sites/{id}/gsc`・`/api/demo/bing/keys`・`/api/demo/bing/keys/{id}/sites`・`/api/demo/cloudflare/tokens`・`/api/demo/cloudflare/tokens/{id}/zones`・`/api/demo/buffer/keys`・`/api/demo/buffer/keys/{id}/organizations` | サイト設定のデモ用のダミー（§6.4）。ログイン不要 |

### 6.1 `GET /api/realtime`

- サイトごとに、[data_sources.md](data_sources.md) §5 の6回の呼び出しを行う。全サイト・全呼び出しを並行して行う（非同期のクライアント）。
- 1サイトの待ち時間の上限は15秒（2026-11-30 利用者の決定で10秒から伸ばした。手元の実測は1サイト1〜1.5秒）。超えたサイト、失敗したサイトは `status: "error"` にし、ほかのサイトの結果は返す。
- 時間切れは、API のログ（`journalctl -u glance-api`）に「リアルタイムが時間切れになった」とサイト ID を出す（2026-11-30 利用者の決定。どれくらい起きているかを後から数えるため）。`error`（その他）は、例外の中身ごとログに出す。
- `minutesAgo` は値のない分を 0 で埋め、30分前から今までの30個にそろえる。
- 合計は返さない。画面で、選んだサイトを足して出す（[screen_design.md](screen_design.md) §3）。
- 上位のページは、サイトごとの上位20件だけを返す。全サイトをまとめた上位20件は、画面で選んだサイトに合わせて画面が並べ直す（[screen_design.md](screen_design.md) §3）。
- 結果は DB に入れない。キャッシュもしない（押すたびに取る）。

応答の形（数字は例）:

```json
{
  "fetched_at": "2026-11-26T14:32:05+09:00",
  "sites": [
    {
      "site_id": 1,
      "name": "LogiShift",
      "status": "ok",
      "last_30_min": {"page_views": 120, "active_users": 45, "key_events": 2},
      "per_minute": [
        {"minutes_ago": 29, "page_views": 3, "active_users": 2},
        {"minutes_ago": 28, "page_views": 5, "active_users": 4}
      ],
      "top_pages": [{"title": "記事のタイトル", "page_views": 12, "active_users": 8}],
      "devices": [{"key": "mobile", "active_users": 30}],
      "countries": [{"key": "JP", "active_users": 37}],
      "events": [{"name": "page_view", "event_count": 120}]
    },
    {"site_id": 2, "name": "TechShift", "status": "error", "error": "timeout"}
  ]
}
```

- `per_minute` は30個（例では途中を省いた）。
- `error` の種類: `timeout`（時間切れ）、`permission_denied`（プロパティを見る権限がない）、`quota`（上限に当たった）、`error`（その他）。

### 6.2 `GET /api/demo/realtime`

- ログイン不要。デモの画面（[screen_design.md](screen_design.md) §6）が使う。
- 手元とテストで使うフェイク（`glance/google/fake.py`）の数字を、`/api/realtime` と同じ集計（`fetch_realtime`）に通して返す。応答の形は §6.1 と同じ。サイトは「デモサイト A〜E」。
- DB・Google・利用者のデータには触れない（テストで確かめる）。だれが呼んでもダミーしか返らない。
- API にした理由（2026-11-26）: 項目を足すときはテストと手元の確認のためにフェイクも必ず直すので、デモがそのまま付いてくる。固定の JSON を画面に置く形だと、項目を足すたびに作り直しが要る。

### 6.3 `GET /api/demo/seo`

- ログイン不要。デモの SEO の画面（[screen_design.md](screen_design.md) §6・§7）が使う。本物の `GET /api/seo`（§6.5）と、引数・応答の形を同じにする（画面は取り元だけを変えて同じ部品を使う）。
- 応答の形は `glance/seo/schemas.py` のモデルで、本物とデモで共通。
- 数字は `glance/seo/demo.py` が、サイト・日付・期間から決まる形で作る（同じ条件なら同じ数字）。DB・Google・Bing・利用者のデータには触れない（テストで確かめる）。サイトは「デモサイト A〜E」。
- 期間と比べる期間の解釈は `glance/periods.py`（[api_design.md](api_design.md) §1 と同じ。本物でも、GA4 の画面（§6.7）でも使う）。

引数:

| 名前 | 値 | 既定 |
|---|---|---|
| `engine` | `google` / `bing` | `google` |
| `period` | `last_7_days` / `last_28_days` / `this_month` / `last_month` / `custom` | `last_28_days` |
| `compare` | `previous_period` / `previous_year` / `none` | `previous_period` |
| `shift` | 固定バーの ‹ › で動かした数（いまの期間から何回前か。`0` 以下で、`-MAX_SHIFT` まで。外れたら 422） | `0` |
| `start`・`end` | `custom` のときの期間（`2026-11-01` の形）。終わりは、データがある最終日までに縮める | なし |

- `shift`（2026-12-03 利用者の決定）: 期間を、その長さずつ前に動かす。今月・先月は1ヶ月ずつ（その月の全体）、ほかは期間の日数ずつ（`glance/periods.py` の `shift_range`）。比べる期間は、動かした期間から決める。画面は、指定の期間では `shift` を使わず、始まりと終わりの日付をずらす。
- 期間がおかしいとき（`custom` で始まり・終わりがない、始まりが終わりより後、始まりがデータのある最終日より後、始まり（`shift` で動かした期間も）がデータのある最終日の3年より前）は 400（`invalid_period`。`message` は画面にそのまま出せる文）。
- データがある最終日（`data_until`）: デモでは GSC は今日の3日前、Bing は前日（本物は取得ログから出す）。

応答の形（数字は例。配列は途中を省いた）:

```json
{
  "engine": "google",
  "period": {"start": "2026-10-27", "end": "2026-11-23"},
  "compare": {"start": "2026-09-29", "end": "2026-10-26"},
  "data_until": "2026-11-23",
  "sites": [
    {
      "site_id": 1,
      "name": "デモサイト A",
      "totals": {"clicks": 9846, "impressions": 385000, "position": 11.8},
      "compare_totals": {"clicks": 9758, "impressions": 381000, "position": 11.9},
      "daily": [{"date": "2026-10-27", "clicks": 390, "impressions": 14800, "position": 11.6}],
      "compare_daily": [{"date": "2026-09-29", "clicks": 330, "impressions": 13900, "position": 12.0}],
      "queries": [{"query": "RFID 課題", "clicks": 820, "impressions": 6022, "position": 1.5, "compare_clicks": 870}],
      "pages": [{"title": "記事のタイトル", "path": "/news/load-factor-trend", "clicks": 1947, "impressions": 13947, "position": 1.5, "compare_clicks": 944}],
      "crawl": null,
      "index": {"sitemap_urls": 3400, "sitemap_checked_at": "2026-11-23", "indexed": 2788, "pages_shown": 2856, "daily": [{"date": "2026-10-27", "pages": 1255}]}
    }
  ]
}
```

- 比べないとき（`compare=none`）は、`compare`・`compare_totals`・`compare_daily` が `null`、`compare_clicks` も `null`。
- `position` は表示回数の重みつき平均（[database_design.md](database_design.md) §6）。CTR は返さない（画面で「クリック ÷ 表示回数」を出す）。
- 合計は返さない。画面で、選んだサイトを足して出す（リアルタイムと同じ）。
- `period`・`compare` は実際の期間だけを返す（期間の名前は画面が持つ）。
- `queries`・`pages` は、サイトごとにクリックの多い順で100件まで。`compare_clicks` は、比べる期間のクリック。比べる期間に無いものは 0（本物と同じ）。
- `index` はインデックスの目安（§6.5）。
- Bing のとき: 日ごとの `position` は `null`（`totals` の `position` も `null`）。`queries` は空（今は取らない。[data_sources.md](data_sources.md) §4）。`crawl` に日ごとの `{"date", "crawled", "indexed", "errors"}` を入れる（`indexed` はその日の在庫なので足さない）。Google のときの `crawl` は `null`。

### 6.4 サイト設定の紐づけ（Search Console・Bing・Cloudflare）と、デモの API

サイト設定は、GA4・Search Console・Bing・Cloudflare の列を並べる。Search Console は、GA4 のプロパティを追加するときに一緒に紐づける（[screen_design.md](screen_design.md) §4）。紐づけは接続設定（`connections`）の行で持つ。行があれば紐づけていて、`target` が紐づけ先（サイトの URL。Cloudflare はドメイン）、同じ行にどの認証で呼ぶか（Google は利用者、Bing はキー、Cloudflare はトークン）を持つ。Bing のキーは `bing_keys`、Cloudflare のトークンは `cloudflare_tokens` に持つ（[database_design.md](database_design.md) §2）。紐づけを外しても取り込んだ数字は残す。紐づけ先を別のサイトに変えたら、前の先の数字と取得ログを消し、次の取り込みで新しい先の過去分から取る（取得ログの `target` で、前に取った先を見分ける。2026-11-28 コードレビューの対応）。コードは `glance/sites/links.py`（Search Console のサイトの選び方は `glance/sites/gsc.py`、Bing のキーの API は `glance/bing/routes.py`、Cloudflare のトークンの API は `glance/cloudflare/routes.py`）。

**Search Console**

- `GET /api/sites` の各サイトに `links`（`{"gsc_site_url", "bing_site_url", "bing_key_id", "cloudflare_zone", "cloudflare_token_id"}`。紐づけていなければ `null`）。
- `GET /api/ga4/properties` の、追加していないプロパティに `search_console`（`{"site_url": 同じドメインのサイト | null, "candidates": [見られるサイト]}`）。追加済みと、Search Console のサイトの一覧を取れないとき（API を有効にしていないなど）は `null`。このときも GA4 のプロパティの追加はできる。
- `POST /api/sites` に `gsc_site_url`（任意）。見られるサイトでなければ 400（`unknown_gsc_site`）で、サイトも作らない。
- `GET /api/sites/{id}/gsc`: `{"current", "suggested", "candidates"}`。`suggested` は同じドメインのサイト。
- `PUT /api/sites/{id}/gsc`: `{"site_url": "…" | null}`。`null` で外す（取り込んだ数字は残す）。接続設定は、保存した利用者の更新トークンで呼ぶ形にする。応答は 204（画面は保存の後に `GET /api/sites` を読み直す）。
- 同じドメインのサイトの選び方（`match_gsc_site`）: Admin API の `properties.dataStreams.list` でウェブのデータストリームのホストを取り、Search Console API の `sites.list`（確認していないサイトは除く）から選ぶ。ドメインのプロパティ（`sc-domain:`）を優先し（いくつか合うときは細かいほう）、なければ同じホスト（`www.` の有無は問わない）の URL のプロパティが1つだけのときに選ぶ（[data_sources.md](data_sources.md) §3）。
- Search Console API は REST（`https://www.googleapis.com/webmasters/v3/sites`）を httpx で呼ぶ。API を有効にしていないと 503（`gsc_api_disabled`）で、GCP のプロジェクトで有効にするよう出す。

**Bing**

- `GET /api/bing/keys`: 顧客のキーの一覧 `[{"id", "name", "last4"}]`。キーそのものは返さない。
- `POST /api/bing/keys`: `{"name", "secret"}`。保存の前に `GetUserSites` を呼んで使えるキーか確かめる（使えなければ 400 `invalid_bing_key`）。同じ名前は 409（`name_taken`）。キーは Fernet で暗号化して入れる（§5 と同じ鍵）。
- `PUT /api/bing/keys/{id}`: `{"secret"}`。入れ直し。そのキーを使う全サイトに効く。
- `GET /api/bing/keys/{id}/sites`: そのキーで見られる（確認済みの）サイトの URL。
- `PUT /api/sites/{id}/bing`: `{"key_id", "site_url"}`。キーを選んでいなければ 400（`key_required`）、キーで見られるサイトでなければ 400（`unknown_target`）。`site_url` が `null` で外す（取り込んだ数字とキーは残す）。応答は 204。
- Bing の API はキーをクエリ文字列で送る仕様なので、URL をログ・エラーに出さない（httpx のログは WARNING 以上にし、通信の失敗は元の例外をつなげずに変換する）。

**Cloudflare**（形は Bing と同じ。[screen_design.md](screen_design.md) §4）

Bing のキーと Cloudflare のトークンは、表は別々（`bing_keys`・`cloudflare_tokens`）だが、一覧・保存・入れ直し・紐づけ先の一覧の API と、紐づけ・取り込みでの確かめと取り出しは共通の部品（`glance/keys.py`）で作る（2026-11-29 利用者の決定。初めは Bing の処理を写していた）。ソースごとに違うのは、使えるか確かめる方法と紐づけ先の一覧の取り方だけ。URL の番号が DB の範囲（integer）の外なら 422（`glance/ids.py`）。

- `GET /api/cloudflare/tokens`: 顧客のトークンの一覧 `[{"id", "name", "last4"}]`。トークンそのものは返さない。
- `POST /api/cloudflare/tokens`: `{"name", "secret"}`。保存の前に `GET /user/tokens/verify` で使えるトークンか確かめる（使えなければ 400 `invalid_cloudflare_token`）。同じ名前は 409（`name_taken`）。Fernet で暗号化して入れる。
- `PUT /api/cloudflare/tokens/{id}`: `{"secret"}`。入れ直し。そのトークンを使う全サイトに効く。
- `GET /api/cloudflare/tokens/{id}/zones`: そのトークンで見られるドメイン（ゾーンの名前。`GET /zones`）。
- `PUT /api/sites/{id}/cloudflare`: `{"token_id", "zone"}`。トークンを選んでいなければ 400（`key_required`）、トークンで見られるドメインでなければ 400（`unknown_target`）。`zone` が `null` で外す（取り込んだ数字とトークンは残す）。応答は 204。
- トークンはヘッダー（`Authorization: Bearer`）で送り、URL には出さない。

**デモ**（`/api/demo/sites`・`/api/demo/ga4/properties`・`/api/demo/sites/{id}/gsc`・`/api/demo/bing/keys`・`/api/demo/bing/keys/{id}/sites`・`/api/demo/cloudflare/tokens`・`/api/demo/cloudflare/tokens/{id}/zones`・`/api/demo/buffer/keys`・`/api/demo/buffer/keys/{id}/organizations`。`glance/sites/demo.py`）

- ログイン不要。デモのサイト設定（[screen_design.md](screen_design.md) §6）が使う。応答の形は本物と同じ。
- サイトは「デモサイト A〜E」（`glance/google/fake.py` の `DEMO_SITES`）で、Search Console・Bing（キーは「デモのキー」1つ）・Cloudflare（トークンは1つ）を紐づけ済み。ドメインは `demo-a.example` など（`.example` は例のために取ってあるもので、実在しない）。プロパティは、その5つ（追加済み）と、未追加で Search Console のサイトが見つからない「デモサイト F」。
- 書き込みの API はない（デモのサイト設定は見るだけ）。DB・Google・Bing・利用者のデータには触れない（テストで確かめる）。

**手元・テスト**: フェイクモードでは、Search Console のサイトの一覧とデータストリームはダミー（`glance/google/fake.py`）、Bing は `FakeBingClient`、Cloudflare は `FakeCloudflareClient`（どちらも「bad」で始まるキー・トークンを使えないものとする。Cloudflare のドメインは `demo-a.example` など）。フェイクモードでも Bing のキー・Cloudflare のトークンを保存するには `GLANCE_TOKEN_KEY` が要る。

### 6.5 取り込み（画面を開いたとき・「更新」を押したとき・`python -m glance.sync`）と `GET /api/seo`

**画面を開いたときの取り込み**（`glance/sync/auto.py`。2026-11-29 利用者の決定。毎日のタイマーはやめた）

- ログイン後の画面（リアルタイム・SEO・アクセス・GA4・SNS・サイト設定）を開くたび（画面を移るたびも）、画面が `POST /api/sync` を呼ぶ（[screen_design.md](screen_design.md) §1）。
- API は、ログインした人の顧客の紐づけ（接続設定の `gsc`・`bing`・`cloudflare`・`ga4`・`buffer`）ごとに、その紐づけ先（`target`）の取得ログが新しいかを見る。Search Console・Bing・GA4・Buffer は今日（日本時間）の取得ログ、Cloudflare は10分以内の取得ログ（直近の1時間ごとの数を見るため。2026-11-29 利用者の決定）。無いものだけを、API の中で裏で取り込む（下の「取り込みの処理」と同じ処理）。応答は待たずに、取り込み中のソース（`{"running": ["gsc", "cloudflare"]}` など。今始めたものも含む）と、ソースごとの取り込みが終わった回数（`"finished": {"gsc": 3, "bing": 1, "cloudflare": 12, "ga4": 2}` など。API を起動してから、失敗した回も数える）を返す。
  - Search Console・Bing・GA4 は、1日に何回開いても紐づけごとに1回だけ。Cloudflare は10分に1回まで。失敗した回も数える（同じ失敗で何度も API を呼ばない。Search Console・Bing・GA4 は翌日、Cloudflare は10分後にやり直す）。
  - 新しく紐づけたもの・紐づけ先を変えたものは、その日のうちでも次に開いたときに取る（紐づけ先ごとに見るため）。
  - 「更新」を押したときは、画面が `POST /api/sync/refresh`（`{"sources": ["cloudflare"]}` のように、その画面の数字のソース）を呼ぶ。API は、そのソースの紐づけのうち、取り終えていないものを取る（2026-11-30 利用者の決定。トークンの権限が足りずに失敗した後、権限を直して「更新」を押しても、10分・翌日まで取り直さなかった）。取り終えている＝Search Console・Bing は1時間以内、Cloudflare は10分以内に取得ログがあり、どの表も最後の回が成功している（Search Console は直近の数字が1日の中でも変わり、新しい日が入る時刻も決まっていないので、1時間たてば取り直す。2026-11-30 利用者の決定）。取り終えていれば、同じ数を取り直さない。GA4 は押したら毎回取り直す。Buffer は、今日の取得ログが無いか最後の回が失敗しているときだけ取り直す（Buffer が数字を新しくするのは1日1回で、回数の枠を LogiShift の投稿と分け合うため。2026-12-09 利用者の決定）（今日の途中の数字を出し、新しくするのは「更新」を押したときだけにしたため。2026-12-01 利用者の決定）。GA4 は、今日を取ったあとに、続けて別の回で昨日を取り直す（2026-12-06 利用者の決定。昨日の数字も遅れて入るので、1日の初めの回だけでは、その日のうちは昨日が少ないまま残った）。終わった回数は、今日を取り終えた所と、昨日を取り終えた所で1回ずつ増える。頼むソースは、SEO の画面は Search Console・Bing、アクセスの画面は Cloudflare、GA4 の画面は GA4。
  - 顧客・ソースごとに、動かす取り込みは1つまで（そのソースが取り込み中なら、重ねて始めない）。ソースどうしは待たない（Search Console の初回のような長い取り込みの間も、Cloudflare は10分ごとに取れる）。数えるのは API の1つのプロセスの中だけ（uvicorn は1プロセスで動かす）。
- `GET /api/sync` は、その顧客の取り込み中のソースと、ソースごとの取り込みが終わった回数。画面は、取り込み中のあいだ3秒ごとに聞く（2026-12-01 利用者の決定。初めは10秒ごとで、終わってから数字が出るまで最大10秒遅れた）。SEO の画面は Search Console・Bing、アクセスの画面は Cloudflare、GA4 の画面は GA4 の取り込みだけを見て、「取り込み中…」を出し、終わった回数が前の応答から変わったら数字を読み直す（2026-11-29 利用者の決定。初めは顧客ごとに1つの「取り込み中」で、Cloudflare の取り込みでも SEO の画面に出ていた）。画面を開いて初めの応答の回数は、数え始めにする（読み直さない）。API を再起動すると回数は0に戻るので、増えたときに限らず、変わったら読み直す。
  - 初めは、取り込み中のソースが無くなったら読み直していた。GA4 の「更新」で今日のあとに昨日を取るようにしたとき、今日を取り終えた所で読み直すために、終わった回数を返すようにした（2026-12-06 利用者の決定。取り込み中のままでは、昨日を取り終えるまで今日の数字が出なかった）。Search Console も、検索（`web`）を取り終えた所で1回、続けて取るディスカバーを取り終えた所でもう1回増える（2026-12-23 利用者の決定）。
- 失敗は API のログ（`journalctl -u glance-api`）に「取り込みに失敗」として出し、取得ログにも残す。
- API を再起動する（デプロイする）と、動いている取り込みは止まる。止まった分は、取得ログのある紐づけは翌日、無い紐づけは次に開いたときに、続きから取る。
- 長く画面を開かないと取り込まない。Bing は取れる範囲が古い日から消えていくので、数週間に1回は開く。

**取り込みのコマンド**（手で取りたいとき・表ごとの結果を見たいとき。画面からの取り込みと重ねて動かさない）

```
uv run python -m glance.sync                 # 紐づけた全サイトの GSC・Bing・Cloudflare・GA4
uv run python -m glance.sync --source bing   # Bing だけ（gsc・cloudflare・ga4 も選べる）
uv run python -m glance.sync --site 1        # サイトを絞る（何度でも）
uv run python -m glance.sync --months 16     # Search Console・GA4 の過去分（16ヶ月前の月初から。1〜16）
```

- **過去分（`--months N`）**: Search Console と GA4 は、N ヶ月前の月初から、まだ取っていない日も取る（ふだんの「最終日の3日前から今日まで」も一緒に取る。取る日を選ぶのは共通の `missing_past_days`）。数字のある日と、取得ログで取り終えた日（`asked_days`。頼んだ最初の日から取り終えた最後の日まで）は取り直さない。取得ログも見るのは、数字が無かった日（サイトを始める前など）を流すたびに聞き直さないため（2026-12-10 利用者の依頼）。GA4 は、日ごとの表のどれかに数字の無い日を取る（1日分は全部の表を一緒に取るため）。1時間ごとの表は過去分を取らない。GA4 は2026-12-10 に足した（利用者の依頼。1年分を取るため）。途中で失敗したら、もう一度打てば欠けた日から取る。Bing は毎回、取れる範囲を全部取るので関係ない。

**取り込みの処理**（`glance/sync/`。全体は `runner.py`、Search Console は `gsc.py`、Bing は `bing.py`、Cloudflare は `cloudflare.py`、GA4 は `ga4.py`。画面を開いたときもコマンドも同じ）

- コマンドは、接続先と鍵を `.env` から読む（API と同じ）。GSC・GA4 は、紐づけた利用者（GA4 はサイトを追加した人）の更新トークンで呼ぶ（`glance/sync/google.py`）。Bing は、紐づけたキーで呼ぶ。Cloudflare は、紐づけたトークンで呼ぶ。
- **GSC**: 表（`gsc_site`・`gsc_page`・`gsc_query_page`）ごとに、取得済みの最終日の3日前から今日まで、1日ずつ取る。初めては3ヶ月前の月初から（2026-11-29 利用者の決定。16ヶ月分だと、サイトを足したときの取り込みに数分かかるため）。1日分は消してから入れ直す（まとめて入れるのは、どの取り込みも `glance/sync/common.py` の `insert_rows`）。1回の取得は2.5万行までで、超える日は続きを取る。途中で失敗したら、その表はそこで止める（次回は取得済みの最終日から続ける。数字が1日もない期間（サイトを始める前など）は、前回までに取り終えた日から続ける）。サイトと表は並べて取るが、Search Console を同時に呼ぶのは3つまでにする（上限は利用者ごとに1分1,200回）。上限に当たったら（429、または 403 の `rateLimitExceeded` など）、15秒・30秒・60秒…と待って5回までやり直す。失敗したときは、API が返したエラーの文を取得ログに残す。
- **GSC のディスカバー**: `gsc_discover_page` を、`web` の表・クエリの整理・サイトマップのあとに、別の回で取る（`run_gsc_discover`。取る日・入れ直し・やり直しは `web` の表と同じ部品。2026-12-23 利用者の決定。[gsc_discover_design.md](gsc_discover_design.md)）。コマンドも `gsc` を取るときに続けて取る。
- **GSC のクエリの整理**: 取り込みの後に、翌月8日を過ぎた月のうち、今回取った月とまだ整理していない月について、その月の表示回数が10回未満のクエリを `gsc_query_page` から消す。整理した月は取得ログ（`gsc_query_cleanup`）に残す。クエリ表の取り込みが途中で失敗した回は整理しない（月の数字がそろっていないため。次回、取り終えてから整理する）。取れる最初の月（16ヶ月前）は、Search Console に月の途中からしか残っておらず月の数字がそろわないので整理しない。
- **サイトマップ**: GSC の表の後に、Search Console に登録したサイトマップ（`sitemaps.list`）を読み、載っている URL のパスで `sitemap_urls` を入れ替える（`glance/sync/sitemap.py`。索引はたどり、.gz も読む。上限はファイル500・URL 20万・1ファイル50MB）。サイトマップの取得は、サイトに直接 HTTP で行う。サーバーの内側に届かせないため、次のようにする（2026-11-28 コードレビュー・セキュリティレビューの対応）。
  - 紐づけた Search Console のサイトのドメインの外（ほかのサイト）は読まない。ポートは既定（80・443）だけ。転送先も1回ずつ確かめる。
  - つなぐ前に名前解決し、全部の IP が公開のもの（ループバック・プライベート・リンクローカル・予約・マルチキャストでない）ときだけ、確かめた IP にそのままつなぐ（ドメインの持ち主は名前を内側の IP に向けられるため。確かめた後に名前解決の結果を変えられても届かない）。https の証明書は元のホスト名で確かめる。環境変数のプロキシは使わない。
  - XML は木を作らずに先頭から読み、`loc` だけを拾う（壊れた・悪意のある大きなファイルでメモリを使いすぎないため）。実体（DTD の ENTITY）の宣言があれば読まない。登録が無い・読めない・ドメインの中に1つも無いときは失敗として取得ログに残し、前の URL のままにする。
- **GA4**: 取る日は GSC と同じ（表ごとの取得済みの最終日のうち、いちばん古い日の3日前から今日まで。初めては3ヶ月前の月初から。それより前は、上の過去分（`--months`）。決め方は GSC と共通の `last_fetched`・`resume_from`）。ただし、過去の日は1日1回取り直せば十分とし、3日前から今日までを取り終えた回がすでにあれば（その日の2回目から）、今日の分だけを取る（「更新」は押すたびに取り込むので、毎回3日前から取ると本番で50秒ほどかかった。2026-12-01 利用者の決定）。「更新」では、そのあとに別の回で昨日も取り直す（`run_ga4_yesterday`。2026-12-06 利用者の決定。上の「画面を開いたときの取り込み」）。1日ずつ、日ごとの表（全体・ページ・オーディエンス・UTM×デバイス・イベント・ユーザー数）を全部 Data API（`runReport`）で並べて取ってから、表ごとに消して入れ直す（表の間で同じ日がそろうように）。1時間ごとの表は、日ごとの表とは別に、1時間ごとの表の取得済みの最終日の3日前から今日まで（昨日までの14日より前は取らない。今日は、日ごとの表と同じく、取ったときまでの途中の数）を、ランディングページなしのセッションとそれ以外に分けて取り、昨日までの14日より前の行は消す（2026-12-01 のレビューの対応。初めは日ごとの表の範囲に合わせていて、途中で止まった日が二度と埋まらなかった）。1回の取得は10万行までで、超える日は `offset` で続きを取る。値は下の「値のそろえ方」でそろえ、そろえて同じになった行は足し合わせる。ランディングページ・ページは、日ごとに上位300と「(その他)」にまとめる（`(not set)` はいつも残す）。GA4 が行を `(other)` にまとめた日があれば、取得ログの `note` に残す。同時に呼ぶのはプロパティごとに5まで（GA4 の上限はプロパティごとに同時に10。2026-12-01 に、全サイト合わせて5から変えた）。上限に当たったら GSC と同じく待ってやり直す。gRPC は HTTP の 429（呼びすぎ）を 503 にして返す（中身が「429:Too Many Requests」）ので、これも上限として扱う（2026-12-10。GA4 の過去分を5サイト並べて取って当たり、やり直さずに止まった）。紐づけ先（`target`）はプロパティ ID。
- **同時に動いたときの順番待ち**（`glance/sync/common.py` の `wait_turn`）: 画面を開いたときの取り込みと、手で動かすコマンドが同じ行を同時に消して入れ直すと、行が重なって失敗する（2026-11-30、手元の GA4 で起きた）。消して入れ直す前に、表・サイト・日（Cloudflare は区切りの単位）を鍵にした PostgreSQL の鍵（`pg_advisory_xact_lock`）で順番を待つ。対象は、GSC の日ごとの表とサイトマップ、Cloudflare の区切りの表、GA4 の日ごとの表と1時間ごとの表（2026-12-01 利用者の決定）。Bing は「同じ鍵なら書き換える」形（upsert）なので重ならない。
- **Bing**: `GetRankAndTrafficStats`・`GetPageStats`・`GetCrawlStats` は日付を選べず、取れる範囲を全部返すので、毎回全部を上書きする（同じ日・週は書き換え）。
- **Cloudflare**: 1日ごと（ずっと持つ）と1時間ごと（直近48時間だけ持つ）を同じ決まりで取る。取ってある最後の区切りの1つ前から今の区切りまで（初めは32日・48時間）を聞き、聞いた区切りの行を入れ替える。1日ごとは1日ずつ、1時間ごとは24時間ずつまとめて聞く（1回の上限 10,000件まで持つ。上限まで返ったら取得ログの `note` に残す）。Radar のボットの一覧は、前に試してから1日たっていれば取り直す。くわしくは [data_sources.md](data_sources.md) §8。
- **値のそろえ方**（[database_design.md](database_design.md) §7。`glance/sync/values.py`）: ページは URL をパスに（そろえて同じパスになった行は足し合わせる）、国は3文字を2文字に（分からない国は `(not set)`）、デバイスは小文字、Bing の日付は `/Date(…)/` を日付に。パス・GA4 の値・Cloudflare の UA とパスは、制御文字を除き、長さを切る（`clip`。パス・タイトル・UA は1000バイト、ほかは200バイト。どれも主キー・一意の索引に入るので、1行が索引の上限（約2700バイト）に収まる長さ）。GA4 の測定 ID・Cloudflare の UA は第三者が自由に値を送れるので、NUL の入った値や長すぎる値が1つあると、その日の取り込みが失敗し続け、後の日も止まるため（Cloudflare は 2026-11-29、GA4・Search Console は 2026-12-01 のレビューの対応）。
- 表・ソースごとに取得ログ（`sync_runs`。取った先 `target` も）を残し、1行ずつ結果を出す。紐づけた利用者・キーを使えないとき（許可リストから外した人など）は、取らなかった表（サイトマップも）ごとに失敗を残す。1つのサイト・ソースで思わぬエラー（DB のエラーなど）が出ても、ほかは続ける。失敗があれば終了コードは 1。
- 1回目（2026-11-27、手元）: Bing は5サイトとも数秒で終わる。GSC の16ヶ月分は時間がかかる（API を1日1回ずつ呼ぶため）。最初は5サイト×3表を同時に呼んで上限に当たり、全部失敗した（エラーは 403）。同時に呼ぶ数を絞り、上限に当たったら待ってやり直す形にした。

**`GET /api/seo`**（`glance/seo/service.py`。ログインが要る。引数と応答の形は §6.3 のデモと同じ）

- サイトは、その検索エンジンを紐づけたものだけ（Google は Search Console、Bing は Bing）。
- `data_until` は取り込んだ数字がある最終日（GSC は `gsc_site`、Bing は `bing_site_daily` の最新の日）。まだ何も取り込んでいなければ `null` で、期間は既定の最終日（GSC は今日の3日前、Bing は前日）で決める。
- 合計と日ごとは `gsc_site`（Bing は `bing_site_daily`）から。期間の全部の日を並べ、数字のない日は 0 にする。掲載順位は表示回数の重みつき平均。
- クエリは `gsc_query_page`、ページは `gsc_page`（Bing は `bing_page_weekly`。週の日付が期間に入る週）を足し、サイトごとにクリックの多い順に100件。ページのタイトルは、GA4 のページの表に同じパスがあるものだけ付ける（`glance/page_titles.py`。最後に出た日のタイトル。末尾の「/」の有無も見る。無ければ `null` で、画面はパスを出す。2026-12-01 利用者の決定）。
- `compare_clicks`: 比べる期間に、そのサイトの数字が1日もなければ `null`（比べられない）。あれば、無いクエリ・ページは 0。
- サイトごとに `index`（インデックスの目安）を付ける: `{"sitemap_urls": サイトマップの URL 数 | null（まだ読めていない）, "sitemap_checked_at", "indexed", "pages_shown", "daily"}`。`indexed` は、Google は期間中に imp 1回以上のページのうちサイトマップにあるものの数（サイトマップを読めていなければ `null`）、Bing は `bing_crawl_daily` の期間の中で数字のある最後の日のインデックス数。`pages_shown`（サイトマップに無いものも含めた数）と `daily`（`[{"date", "pages"}]` 日ごとの検索に出たページ数）は Google だけで、Bing は `null`。デモも同じ形。
- サイトごとに `discover` を付ける（Bing は `null`）: `gsc_discover_page` のページを足した `totals`・`compare_totals`・`daily`・`compare_daily` と、クリックの多い順に100件の `pages`。形は検索のものと同じで、`position` はいつも `null`。期間は検索と同じ（Discover の表示が途切れても、期間は古くならない）。検索の数字には足さない（2026-12-23 利用者の決定。[screen_design.md](screen_design.md) §7）。
- Bing のクロールとインデックスは `bing_crawl_daily` から。期間の全部の日を並べ、数字のない日は `null`（インデックス数は在庫なので 0 にしない）。

### 6.6 アクセス（`GET /api/access…`）とデモ（`GET /api/demo/access…`）

`glance/access/`（型は `schemas.py`、期間は `periods.py`、応答の組み立ては `build.py`（本物とデモで共通）、本物の数は `service.py`、ダミーの数は `demo.py`、API は `routes.py`）。画面は [screen_design.md](screen_design.md) §9、取り元の項目と取り込みは [data_sources.md](data_sources.md) §8、表は [database_design.md](database_design.md) §10。本物とデモは同じ形で返す（下は本物のパス。デモは `/api/demo/access…`）。

- 引数はどれも `period`（`last_24_hours`・`last_7_days`・`last_30_days`）と `compare`（`previous_period`・`none`）と `shift`（§6.3 と同じ。固定バーの ‹ で動かした数）。`shift` で動かした期間は、期間の長さずつ前の、区切りの終わりまでそろった期間（今の時刻で切らない。2026-12-03 利用者の決定。`glance/access/periods.py`）。
- **本物**はログインが要り、取り込んで貯めた数から作る（その場で Cloudflare は呼ばない）。出すのは、ログインした人の顧客のサイトのうち Cloudflare を紐づけたものだけ（ほかの顧客のサイト・紐づけていないサイトは 404）。24時間は1時間ごとの表、7日・30日は1日ごとの表から出す。`fetched_at` は、いちばん新しく取り込んだ時刻（まだなら `null`）。UA の行の印 `key` は UA の番号。ページ・UA×ページは上位だけを持つので、中身の「来たページ」「来た UA」とページの中身の `verified_bots` は、少なめに出ることがある。
- **デモ**はログイン不要で、DB・Cloudflare・利用者のデータには触れない。
- `GET /api/access`: `{"period": {"start", "end"}, "compare", "bucket": "hour" | "day", "fetched_at", "sites": [{"site_id", "name", "totals", "compare_totals", "series", "compare_series"}]}`。`totals` は `{"requests", "verified_bots", "status_4xx", "status_5xx", "blocked", "challenged"}`、`series` は区切り（`time`）ごとの同じ形。比べる期間は、期間の長さ（24時間・7日・30日）だけ前にずらし、何番目の区切りかでそろえる。時刻は日本時間。
- `GET /api/access/sites/{id}`: `{"agents", "pages"}`（多い順に100件まで。IP は取らない）。UA の行は、同じ UA でもボット判定（`verified`）の有無で分け、行の印 `key` で中身を聞く。無いサイトは 404。UA の行の `name` は、UA から作った短い名前（`glance/access/bots.py` の `short_name`）。
- `GET /api/access/sites/{id}/item?kind=agent|page&value=`: 押した行の中身（`title`・`verified`・`totals`（`requests`・`status_4xx`・`blocked`・`challenged`）・`compare_requests`・`first_seen`・`last_seen`（最初・最後にリクエストのあった区切りの始まり）・`series`・`statuses`（返したステータスの内訳）・`agents`（ページのとき、来た UA）・`pages`（UA のとき、来たページ））。`value` は UA の行の印・ページのパス。その期間に無ければ 404。表の数と中身の数はそろう（デモは、どちらも1時間ごとに丸めて足す）。
- `GET /api/access/crawlers`: クローラーの表。`{"crawlers": [{"key", "title", "bots", "sites"}]}`（列のサイトは、画面が上のカードで選んだサイト。2026-12-01 に、使わなくなった全サイトの一覧 `sites` を外した）（`title` は運営会社の名前、または「一覧に無いボット」）。`sites[]` は `{"site_id", "requests", "unverified_requests"（ボット判定の無い分）, "blocked", "challenged", "compare"}`（`compare` は比べる期間のそのサイトの同じ形の数。指標ごとに比べるため、全部の数を持つ。比べないときは `null`）。合計と「前と比べて」は返さず、画面が選んだサイトの数を足して出す（2026-11-30 利用者の依頼。初めは全サイトの `totals`・`compare_totals` を返していた）。行は運営会社ごと（`key` は運営会社の名前、一覧に無いボットは `other`。UA から運営会社を引くのは Cloudflare Radar のボットの一覧（`glance/access/bots.py`）で、UA に一覧の型が含まれていればそのボット。いくつも合えば長い型を使い、型の中の `[CHROME_VERSION]` のような印は何にでも合う）、`sites` は全サイト（サイトの並び順。来ていなければ 0）。全サイトのリクエストの多い順で、一覧に無いボットは最後。人のブラウザと道具（判定も一覧も無いもの）は入れない。
- `GET /api/access/crawlers/item?key=&sites=1&sites=2`: クローラーの行を押したときの中身（`totals`・`compare_requests`・`bucket`・`sites`（サイトごとの `series`・`compare_series`。サイト×クローラーの時間ごとの推移）・`statuses`・`agents`）。`sites` は画面で選んだサイト（1つ以上。省くと 422）で、中身はどれもそのサイトだけで作る（表の行の、選んだサイトの数とそろえるため。2026-11-30 利用者の依頼）。紐づけていないサイト・ほかの顧客のサイトが入っていれば、クローラーが無いときと同じく 404。表・中身・推移の数はそろう。
- デモは、Radar の一覧から使う分だけを写した `glance/access/radar_bots_demo.py` を使う（Cloudflare に触れないため）。本物は、取り込みで1日1回 Radar から取って `radar_bots` に置いた一覧を使う（[data_sources.md](data_sources.md) §8）。
- ダミーは、サイトと時刻（1時間ごと）から決まる。期間は今からさかのぼるので、仕込んだ場面（[screen_design.md](screen_design.md) §9）はいつ開いても期間に入る。

### 6.7 GA4（`GET /api/ga4…`）とデモ（`GET /api/demo/ga4…`）

`glance/ga4/`（型は `schemas.py`、応答の組み立ては `build.py`（本物とデモで共通）、本物の数は `service.py`、ダミーの数は `demo.py`、API は `routes.py`）。画面は [screen_design.md](screen_design.md) §10、表は [database_design.md](database_design.md) §3。
画面の見た目をデモで先に決め、そのあと取り込みと本物の API を作った（2026-11-30〜12-01 利用者の決定）。本物とデモは同じ形で返し、数をどこから取るかだけが違う（下は、デモのパスで書く。本物は `/api/ga4…`）。

- **本物**はログインが要り、取り込んだ表から作る（その場で GA4 は呼ばない）。サイトは、GA4 を紐づけた自分の顧客のサイト（サイトの並び順）。`data_until` は取り込んだ最終日（今日は途中なので昨日まで。まだ何も無ければ `null`）。期間は、これに関わらず昨日までで決める（下の `period`）。言語のフィルターは、期間に出てくる言語から `language_matches` で選んで絞る。数のもとの表: カード・推移（日ごと）・ランディングページは全体の表、ユーザーはユーザー数の表、推移（1時間ごと）は1時間ごとの表、チャネル・デバイス・新規/リピーター・国はオーディエンスの表、参照元/メディアは UTM×デバイスの表、閲覧ページはページの表、イベントはイベントの表。流入の行を押したときの合計は、ランディングページの行を足して出す（同じ表・同じ条件）。ページのタイトルは、ページの表で最後に出た日のタイトル（ランディングページは末尾の「/」が無いことがあるので、「/」つきのパスでも探す）。タイトルは、多い順に絞った表に出す行（100件まで）だけで引く（2026-12-01 のレビューの対応。初めは期間に出た全部のパスで引いていて、長い期間・全サイトでは重く、パスが3万を超えると引けなかった）。
- **比べられないサイト**（本物だけ。2026-12-01 のレビューの対応）: 比べる期間の初日より前から取り込んだ数字があるサイトだけを比べる。GA4 は初めに3ヶ月前の月初からしか取らないので、前年などと比べると、しばらくは比べる期間に数字が無い（初めは 0 と比べて、全部の行が「新しい」になっていた）。比べられないサイトは、`compare_totals`・`compare_series`・流入の表の `compare`・表の `compare_value` を `null` にする。流入の行を押したときの `compare_totals` と「(その他)」の `compare_value` は、足したサイトの1つでも比べられなければ `null`。画面は、選んだサイトの1つでも比べられなければ、合計の「前と比べて」と合計の比べる線を出さない。

- 引数はどれも `period`・`compare`・`shift`・`start`・`end`（§6.3 と同じ。`glance/periods.py`）と、`language`・`exclude_no_landing`。`today`・`yesterday` も `shift` で1日ずつ動かせる。
  - `period` は、SEO と同じ選び方に `today`（今日。途中の数）と `yesterday`（昨日の丸1日。2026-12-03 利用者の依頼）を足したもの。`today` のほかは、取り込みが遅れていても昨日までで決める（`custom` の終わりも昨日までに縮める。まだ取り込んでいない日は 0。2026-12-03 利用者の決定。取り込んだ最終日までで決めていたときは、取り込みが2日以上遅れると、`last_7_days` を前の期間と `bucket=hour` で比べられず 400 になった）。既定は `last_7_days`（前日までの7日。過去28日も前日まで。2026-12-01 利用者の決定）。`today` の比べる期間は、前の期間なら昨日、前年なら前年の同じ日（今日は途中なので、少なめに出る）。`yesterday` は、前の期間なら一昨日、前年なら前年の同じ日。
  - `language`（言語のフィルター。既定 `japanese`）: `all`（すべて）・`japanese`（日本語）・`not_japanese`（日本語以外）か、GA4 の言語の名前（`English` など。その言語だけ）。カード・推移・チャネル・内訳・表の全部に効く（`build.py` の `language_matches`）。
  - `exclude_no_landing`（既定 `true`）: ランディングページが `(not set)` のセッション（ページを見ていない）を除く。
- `GET /api/demo/ga4?bucket=day|hour`: `{"period", "compare", "bucket", "data_until", "hourly_from", "languages", "sites", "channels", "source_medium", "shares"}`。
  - `data_until` は丸1日の数字がある最終日（昨日まで）。今日の数字を取り込んだ時刻（`fetched_at`）は返さない（画面に出さなくなったため。2026-12-03 利用者の決定）。
  - `sites[]`: `{"site_id", "name", "totals", "compare_totals", "series", "compare_series"}`。`totals`（カード）は `{"page_views", "sessions", "engagement_seconds", "users"}`（ユーザーは延べ。`engagement_seconds` はエンゲージメント時間の合計（秒）。PV/セッション・滞在時間は画面で割って出す）、`series`（推移）は区切り（`time`。日本時間）ごとの、ユーザーを除いた同じ形。比べる期間は、何番目の区切りかでそろえる。
  - `bucket=hour` は、期間も比べる期間も `hourly_from`（1時間ごとの数字がある最初の日。今日の14日前。1時間ごとの表は昨日までの14日と今日だけ持つ）から後のときだけ。外れたら日ごとで返す（応答の `bucket` が `day`。`build.bucket_for`。2026-12-03 利用者の決定。初めは 400 にしていて、取り込みが遅れたときの初めの画面がエラーになった。‹ で前に動かしたときも外れる）。
  - 区切りは、今までに始まったものだけ（今日のまだ来ていない時間・日は入れない。`build.bucket_starts`）。
  - `languages`: 言語のフィルターで1つ選べる言語（期間のセッションの多い順）。
  - `channels[]`・`source_medium[]`（流入の表）: `{"key", "sites"}`。`key` はチャネル・参照元/メディア（GA4 の値のまま）。`sites[]` は `{"site_id", "page_views", "sessions", "engagement_seconds", "compare"}`（推移の区切りと同じ形。`compare` は比べる期間のそのサイトの同じ形の数で、比べない・比べられないときは `null`）。`sites` は全サイト（サイトの並び順。来ていなければ 0）。合計と「前と比べて」は返さず、画面が選んだサイトの数を足して出す（2026-11-30 利用者の依頼。初めは全サイトの `totals`・`compare_totals` を返していた）。行は、サイトごとのセッションの多い順に100件までを合わせたもので（どのサイトだけを選んでも、そのサイトの上位が欠けない）、全サイトのセッションの多い順に並べる。
  - `shares[]`: サイトごとの `{"site_id", "device", "new_vs_returning"}`（割合の帯）。どれも `[{"key", "sessions"}]`（多い順。`key` は GA4 の値のまま）。
- `GET /api/demo/ga4/rows?kind=landing|page|country|event&sites=1&sites=2`: `{"kind", "rows": [{"site_id", "key", "title", "value", "compare_value", "page_views", "engagement_seconds"}]}`。
  - `sites` は画面で選んだサイト（1つ以上。省くと 422）で、表はそのサイトだけで作る（上のカードの選択と連動させる。2026-12-01 利用者の依頼。初めは `site` で全サイトか1つのサイトを選んでいた）。無いサイトが入っていれば 404。
  - `value` は、ランディングページ・国はセッション、閲覧ページは PV、イベントは回数。`page_views`・`engagement_seconds` はランディングページ・国だけ（ほかは `null`）。`key` はパス・国のコード（`JP` など。名前は画面で付ける）・イベント名。`title` はページのタイトル。
  - 多い順に100件と、取り込みで上位300に入らなかった分を選んだサイトで足した `(その他)` の1行（`site_id` は `null`）。`compare_value` は、比べない・比べられないとき `null`、比べる期間に無ければ 0。タイトルは、ここに出す行だけに付ける。
- `GET /api/demo/ga4/flows/item?kind=channel|source_medium&key=&sites=1&sites=2&bucket=day|hour`: チャネル・参照元/メディアの行を押したときの中身。`{"bucket", "totals", "compare_totals", "sites": [{"site_id", "name", "series", "compare_series"}], "landing"}`。
  - `sites` は画面で選んだサイト（1つ以上。省くと 422）で、中身はどれもそのサイトだけで作る（表の行の、選んだサイトの数とそろえるため。2026-11-30 利用者の依頼）。無いサイトが入っていれば 404。
  - `totals` は選んだサイトの合計（`{"page_views", "sessions", "engagement_seconds"}`）。`series` は区切りごとの `{"time", "sessions"}`（区切りの決まりは `GET /api/demo/ga4` と同じ）。
  - `landing` は、そこから入ったランディングページ（選んだサイト。`/rows?kind=landing` の行と同じ形）。
  - 期間にセッションが無ければ 404。
- デモの数は、サイト・日付から決まる（同じ条件なら同じ数）。言語のフィルターと「ランディングページなしを除く」は、言語・ランディングページなしの割合で数を減らして表す。`data_until` は前日。

### 6.8 SNS（`GET /api/sns…`）とデモ（`GET /api/demo/sns…`）

2026-12-09 にデモと本物を作った。画面と取り込みの設計は [sns_design.md](sns_design.md)、取り込みは [data_sources.md](data_sources.md) §9。

- `GET /api/sns`（デモは `/api/demo/sns`）: 全サイトの様子（カード・投稿日ごとの推移・投稿の表）。`network`（`all`・`x`・`threads`）と、SEO と同じ `period`（既定は28日間）・`compare`・`shift`・`start`・`end`。出すサイトは Buffer を紐づけたサイトの全部（X・Threads を選んでも外さない。その SNS の投稿の無いサイトは 0）。投稿の表は、サイトごとに表示の多い順に100件。`data_until` は、最後に成功した Buffer の取り込みの日の前日（取り込みが止まっていれば、止まった日で終わる）。まだ1度も成功していなければ `null`（画面は「まだ取り込んでいない」と出す）。
- `GET /api/sns/posts/item?id=…`（デモは `/api/demo/sns/posts/item`）: 投稿の行を押したときの中身（投稿・記事への流入の日ごと・同じ記事のもう片方の SNS の投稿）。無い投稿・ほかの顧客の投稿は 404。
- 記事への流入: 投稿の本文の URL の `utm_source`（`x`・`threads`）と `utm_medium=social` と、記事のパス（末尾の `/` を外す。GA4 のランディングページには付かないため。sns_design.md §5）が一致する GA4 の UTM の表（`ga4_utm_device`）のセッションを、投稿の日から14日（`data_until` まで）足す。同じ記事を同じ SNS に2回以上送ったときは、次に送った日の前日で切る（二重に数えない）。GA4 を紐づけていないサイト・UTM の無い投稿は `null`。
- 組み立ては `glance/sns/build.py`（本物とデモで共通）。本物は `glance/sns/service.py`（取り込んだ `buffer_posts` と GA4 の表から）、デモは `glance/sns/demo.py`（サイト・日から決まる。DB・Buffer・GA4 には触れない）。

## 7. 画面（Next.js）

- 静的書き出しで、ページは `/login`・`/`（リアルタイム）・`/seo`・`/settings/sites`・`/demo`（デモのリアルタイム）・`/demo/seo`（デモの SEO）・`/demo/settings/sites`（デモのサイト設定）の7つ。デモの3つはログイン不要。中身は [screen_design.md](screen_design.md)。
- データは、画面から `/api` を呼んで取る（ブラウザ側）。401 が返ったら `/login` へ移す（`reauth_required` のときは、理由を出してから移す）。
- 画面に出す文字は、すべて React が描く（エスケープされる）。`dangerouslySetInnerHTML` は使わない（[overview.md](overview.md) §5）。

## 8. VPS での動かし方

| 項目 | 内容 |
|---|---|
| Linux ユーザー | `glance`（ログインできないシステムユーザー）。置き場所は `/srv/glance`（750） |
| リリース | `/srv/glance/releases/<日時>-<コミット>/`。動いているリリースは `/srv/glance/current`（リンク） |
| サービス | systemd で `glance-api`（uvicorn。127.0.0.1:8101。画面の静的ファイルも出す）と `glance-cloudflared`（Glance 用の Tunnel。LeadHub の `cloudflared` とは別に動かす） |
| 取り込み | ログイン中に画面を開いたときに、`glance-api` の中で動く（§6.5。2026-11-29 利用者の決定。2026-11-28 に決めた毎日のタイマーはやめ、ユニットも消した）。手で動かすときは、本番の環境変数で `python -m glance.sync`（[deploy/vps_setup.md](../../deploy/vps_setup.md) §6.2） |
| 環境変数 | `/etc/glance/glance.env`（root・600）と、Tunnel のトークンの `/etc/glance/cloudflared.env`（root・600）。systemd が読んで渡す |
| DB | Glance 用の PostgreSQL 16 のコンテナ `glance-db`（`deploy/compose.yml`。127.0.0.1:5434）。LeadHub の DB のコンテナとは別にする（2026-11-28 利用者の決定。[infrastructure_design.md](infrastructure_design.md) §6）。パスワードは `/etc/glance/db.env`（root・600） |
| VPS に入れるソフト | LeadHub で入れた Docker・uv・cloudflared だけ。Node.js は使わない（画面は手元でビルドする）。Python 3.14 は最初のデプロイで uv が入れる |

ファイルは `deploy/`（systemd の設定・環境変数のひな形・`release.sh`）。開設の手順は [deploy/vps_setup.md](../../deploy/vps_setup.md)。

## 9. 環境変数

値は git に書かない。`/etc/glance/glance.env`（本番）と手元の `.env` にだけ置く。

| 名前 | 中身 |
|---|---|
| `GLANCE_DATABASE_URL` | DB の接続 URI（パスワードが入る） |
| `GLANCE_TOKEN_KEY` | 更新トークンを暗号化する鍵（Fernet） |
| `GLANCE_GOOGLE_CLIENT_ID` | OAuth クライアントの ID |
| `GLANCE_GOOGLE_CLIENT_SECRET` | OAuth クライアントの秘密 |
| `GLANCE_ALLOWED_EMAILS` | ログインを許すメールアドレス（カンマ区切り） |
| `GLANCE_PUBLIC_URL` | 画面の URL。Google から戻る先（`/api/auth/callback`）を組み立てるのに使う |

Cloudflare Tunnel の認証情報は、cloudflared の設定ファイルとして別に置く（[infrastructure_design.md](infrastructure_design.md) §4）。

**秘密の値をログに出さない**（2026-11-28 セキュリティレビューの対応）

- 設定のうち `GLANCE_DATABASE_URL`・`GLANCE_TOKEN_KEY`・`GLANCE_GOOGLE_CLIENT_SECRET` は `SecretStr` で持ち、設定を表示しても値が出ないようにする（使うところでだけ取り出す）。
- API とコマンドの起動のときに、秘密を書き得るライブラリのログを WARNING 以上だけにする（`glance/logs.py`）。httpx（Bing のキーが URL に入る）、requests_oauthlib・oauthlib（DEBUG でクライアントの秘密・認可コード・更新トークンを書く）、google（Google の SDK は DEBUG で要求のヘッダーのアクセストークンを書く）。uvicorn のアクセスログは、ログインの戻り（`/api/auth/callback`）の URL の認可コードと state を伏せる。
- 運用の決まり: 本番でログの段階を DEBUG にしない。Google の SDK のログを開く環境変数（`GOOGLE_SDK_PYTHON_LOGGING_SCOPE`）を本番で設定しない。

## 10. 反映の手順

LeadHub と同じく、**手元で人がスクリプト（`scripts/deploy_prod.sh`）を実行する。** GitHub の main にあるコミットだけを出す。

1. **手元**: 出すコミットを一時ディレクトリに書き出し、そこで画面をビルドする（`npm ci`・`npm run build`）。コミットしていない変更が混ざらないようにするため。
2. **手元**: コードと書き出した画面を1つのアーカイブにして VPS へ送る。
3. **VPS**（`deploy/release.sh`。root で動く）: リリースのディレクトリに展開する。uv で Python の環境を作り（`uv.lock` のとおり。テスト用のパッケージは入れない）、`alembic upgrade head` を当てる。`current` を付け替えて `glance-api` を再起動し、`/login` が 200・`/api/me` が 401 を返すまで待つ。答えなければ前のリリースに戻す。古いリリースは新しい順に3つ残す。
4. **戻し方**: `current` を前のリリースに付け替えて、再起動する。マイグレーションは自動では戻さない（[deploy/vps_setup.md](../../deploy/vps_setup.md) §12）。

SSH の接続名は手元の `.env` の `GLANCE_PROD_SSH` から読み、git に入るファイルには書かない。

HTML は Cloudflare の既定ではキャッシュされず、JS・CSS はファイル名に中身のハッシュが入る。そのため、反映の後に Cloudflare のキャッシュを消す手順は要らない。

## 11. 手元での開発

手順は README の「手元で動かす」。

| 項目 | 内容 |
|---|---|
| DB | Glance 用の PostgreSQL 16 を Docker で立てる（`docker-compose.yml`。127.0.0.1:5434）。LeadHub の手元の DB とは別にする |
| API | uvicorn で 127.0.0.1:8101 |
| 画面 | `next dev` で localhost:3100。`/api` への要求を手元の FastAPI に中継する（開発サーバーのときだけの設定。静的書き出しでは中継が使えないため） |
| Google ログイン | OAuth クライアントの戻り先に、手元の URL（`http://localhost:3100/api/auth/callback`）も登録する。同意画面は「テスト」のままでよい（自分をテストユーザーに入れる。更新トークンは7日で切れる） |
| フェイクモード | `GLANCE_FAKE_GOOGLE=1` で、外の API（Google・Bing・Cloudflare・サイトマップ）を使わずに動かす（`glance/clients.py`。名前は Google だけのころの名残）。ログインは許可リストの最初のメールアドレスになり、GA4 はダミーの数字を返す（`glance/google/fake.py`）。ダミーのプロパティのうち「エラー確認用」は、リアルタイムが必ず時間切れになる。`GLANCE_PUBLIC_URL` が手元の URL でないと起動しない |
| テスト | API は pytest（手元の DB コンテナに `glance_test` を作って使う）。Google・Bing・Cloudflare の呼び出しは、フェイクや差し替えたクライアントで試す。画面は `tests/e2e/`（Playwright。フェイクモードの API と書き出した画面をテストの中で起動し、デモ・連携・取り込み・SEO・アクセスの流れをブラウザで確かめる）。ブラウザが要るので `GLANCE_E2E=1` のときだけ動かす（ふだんの `uv run pytest` では飛ばす） |
