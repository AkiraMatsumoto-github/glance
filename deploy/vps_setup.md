# Glance を VPS に置く手順

作成日: 2026-11-28

LeadHub と同じ VPS に Glance を置き、`glance.crosia.jp` で出すまでの手順。設計は [インフラ設計書](../docs/01_design/infrastructure_design.md)・[技術設計書](../docs/01_design/technical_design.md) §8〜§10、開発計画は [roadmap.md](../docs/01_design/roadmap.md) §3.7。

**コマンドはすべて人が実行する**（Claude は本番のサーバーに触らない）。`<サーバー名>`（SSH の接続名）などの `<…>` は自分の値に置き換える。
パスワード・鍵・トークンは、この手順のとおりに VPS の上で作るか、パスワード管理から貼る。**会話やチャットには貼らない。**

| 節 | 中身 | どこで |
|---|---|---|
| §0 | 前提 | — |
| §1〜3 | ユーザーと置き場所・DB（Glance 用のコンテナ）・環境変数 | 手元・VPS |
| §4 | 手元の DB を写す | 手元・VPS |
| §5 | サービスを入れる | 手元・VPS |
| §6 | 最初のデプロイと、鍵の入れ替え | 手元・VPS |
| §7 | Cloudflare（crosia.jp と Tunnel） | Cloudflare・レジストラ・VPS |
| §8 | Google の設定（アプリを公開する） | GCP・ブラウザ |
| §9 | 取り込みを確かめる（§9.1 は Cloudflare の紐づけ） | ブラウザ・Cloudflare・VPS |
| §10 | 確かめる | ブラウザ・手元 |
| §11 | ふだんの運用 | 手元・VPS |
| §12 | 戻し方 | VPS |
| §13 | DB のコンテナの運用（止める・版を上げる） | VPS |

---

## 0. 前提

- LeadHub の VPS の開設手順（LeadHub の `deploy/vps_setup.md` §3〜§7）が済み、LeadHub が動いていること。
**Glance のために新しく入れるソフトは無い。** LeadHub のときに入れたものを、次のように使い回す:
  - **Docker**: Glance 用の PostgreSQL のコンテナ `glance-db` を、LeadHub の DB のコンテナ（`leadhub-db`）とは別に動かす（§2）。
  Docker そのものは共有する。LeadHub の DB の設定にも中身にも触らない
  - **uv**: Glance の Python の環境を作る（Python 3.14 も、最初のデプロイで uv が入れる）
  - **cloudflared**: プログラムは同じものを使い、Glance 用の Tunnel としてもう1つ動かす（Cloudflare のアカウントが LeadHub と別のため。§7）
- **Node.js は VPS では使わない**（画面は手元でビルドして送る）。
- 手元の `.env` に、Glance の本番用ではない値（手元の DB・`http://localhost:3100` など）が入っていること。本番の値は §3 で VPS の上に作る。

| もの | 置き場所 | 持ち主・権限 |
|---|---|---|
| 環境変数（DB のパスワード・鍵・OAuth の秘密・許可リスト） | `/etc/glance/glance.env` | root・600（systemd が root で読んでから渡す） |
| DB のコンテナのパスワード | `/etc/glance/db.env` | root・600 |
| Tunnel のトークン | `/etc/glance/cloudflared.env` | root・600 |
| DB（PostgreSQL 16） | `/srv/glance/db/compose.yml` とボリューム `glance_db_data`。コンテナ `glance-db`、127.0.0.1:5434 | root |
| リリース | `/srv/glance/releases/<日時>-<コミット>/` | glance |
| 動いているリリース | `/srv/glance/current`（リリースへのリンク） | glance |
| サービス | `glance-api`（API と画面。127.0.0.1:8101。画面を開いたときの取り込みもこの中で動く）・`glance-cloudflared`（Tunnel） | — |

---

## 1. ユーザーと置き場所

```bash
# VPS（ops）
sudo useradd --system --create-home --home-dir /srv/glance --shell /usr/sbin/nologin glance
sudo chmod 750 /srv/glance          # ほかのユーザー（leadhub・gha-runner）から読めないようにする
sudo install -d -m 700 /etc/glance
```

どれも、成功したときは何も出ない。`useradd: user 'glance' already exists` は、もう作ってあるということなので、下の確かめ方で見て先に進んでよい。

確かめる:

```bash
getent passwd glance        # glance:x:<数字>:<数字>::/srv/glance:/usr/sbin/nologin
ls -ld /srv/glance          # drwxr-x--- … glance glance … /srv/glance
sudo ls -ld /etc/glance     # drwx------ … root root … /etc/glance
```

---

## 2. DB（Glance 用の PostgreSQL のコンテナ）

LeadHub の DB のコンテナとは別に、Glance 用のコンテナを動かす（2026-11-28 利用者の決定。LeadHub が乗っ取られても、DB の上では Glance に届かない。
止める・版を上げるのも別々にできる）。設定は `deploy/compose.yml`（手元の `docker-compose.yml` と同じイメージ）。

```bash
# 手元（glance のリポジトリの根）
scp deploy/compose.yml <サーバー名>:/tmp/glance-compose.yml
```

パスワードは英数字だけにする（URL の中で崩れないように）。

```bash
# VPS（ops）
GLANCE_DB_PW=$(openssl rand -hex 24)
echo "POSTGRES_PASSWORD=$GLANCE_DB_PW" | sudo tee /etc/glance/db.env >/dev/null
sudo chmod 600 /etc/glance/db.env
echo "Glance の DB のパスワード: $GLANCE_DB_PW"   # パスワード管理に保存する。§3 でも使うので、まだ unset しない

sudo install -D -m 644 /tmp/glance-compose.yml /srv/glance/db/compose.yml
rm /tmp/glance-compose.yml
sudo docker compose -f /srv/glance/db/compose.yml up -d
sleep 15   # 最初の起動は初期化してから立ち上げ直すので、少し待つ
sudo docker compose -f /srv/glance/db/compose.yml ps
```

> ⚠️ `compose.yml` の先頭の `name: glance` を消さない。LeadHub の compose は名前が「db」（置き場所のフォルダ名）で、Glance も「db」になると、
> 同じサービス名の LeadHub の DB のコンテナを、Glance の設定で作り直してしまう。

確かめる:

```bash
sudo docker ps --format '{{.Names}}\t{{.Status}}' | grep -E 'leadhub-db|glance-db'   # 2つとも Up（LeadHub の DB はそのまま）
sudo ss -ltnp | grep -E ':5432|:5434'     # どちらも 127.0.0.1 だけで受けている
sudo docker exec glance-db psql -U glance -d glance -Atc "SELECT current_user, version()"
```

---

## 3. 環境変数

暗号化の鍵（Fernet）はここで新しく作る。§4 で写す手元の DB の値は**手元の鍵**で暗号化してあるので、最初は「新しい鍵,手元の鍵」と並べ、
§6 で新しい鍵で暗号化し直してから、手元の鍵を外す（[技術設計書](../docs/01_design/technical_design.md) §5 の鍵の入れ替えと同じ）。

```bash
# VPS（ops）。§2 の GLANCE_DB_PW が入っているシェルで続けて打つ
TOKEN_KEY=$(openssl rand -base64 32 | tr '+/' '-_')
sudo tee /etc/glance/glance.env >/dev/null <<EOF
GLANCE_DATABASE_URL=postgresql+psycopg://glance:$GLANCE_DB_PW@127.0.0.1:5434/glance
GLANCE_TOKEN_KEY=$TOKEN_KEY,<手元の GLANCE_TOKEN_KEY>
GLANCE_PUBLIC_URL=https://glance.crosia.jp
GLANCE_GOOGLE_CLIENT_ID=
GLANCE_GOOGLE_CLIENT_SECRET=
GLANCE_ALLOWED_EMAILS=
EOF
sudo chmod 600 /etc/glance/glance.env
echo "Glance の新しい暗号化の鍵: $TOKEN_KEY"   # パスワード管理に保存する
unset GLANCE_DB_PW TOKEN_KEY
```

**残りの4か所を手で入れる。** 手元の `.env`（またはパスワード管理・GCP の画面）にしかない値なので、手順のコマンドでは入れられない。
コマンドに値を書くとシェルの履歴に残るので、ファイルをエディタで開いて直接書く（`sudoedit` は、root だけが読めるファイルをエディタで開く）。

| 行 | 入れるもの |
|---|---|
| `GLANCE_TOKEN_KEY=新しい鍵,<手元の GLANCE_TOKEN_KEY>` | `<手元の GLANCE_TOKEN_KEY>` の部分を、手元の `.env` の `GLANCE_TOKEN_KEY` の値に置き換える（カンマより前の新しい鍵は残す） |
| `GLANCE_GOOGLE_CLIENT_ID=` | 手元の `.env` の同じ行の値 |
| `GLANCE_GOOGLE_CLIENT_SECRET=` | 手元の `.env` の同じ行の値 |
| `GLANCE_ALLOWED_EMAILS=` | ログインを許すメールアドレス（カンマ区切り。手元と同じでよい） |

```bash
# VPS（ops）。nano で開く。書いたら Ctrl+O → Enter で保存、Ctrl+X で閉じる。= の前後に空白を入れない・引用符で囲まない
EDITOR=nano sudoedit /etc/glance/glance.env
```

入れ忘れが無いかを確かめる（値は画面に出ない）。`0` なら、空の行も `<…>` の置き換え忘れも無い:

```bash
sudo grep -cE '=$|<' /etc/glance/glance.env
```

各行の意味は `deploy/glance.env.example`。

---

## 4. 手元の DB を写す

手元で貯めた Search Console・Bing の数字（Bing の過去分は取り直せない）を、サイト・連携の設定ごと写す。ログインのセッションは写さない。

```bash
# 手元（glance のリポジトリの根）。手元の DB のコンテナ（glance-db）が動いていること
docker exec glance-db pg_dump -U glance -d glance -Fc --no-owner --no-privileges --exclude-table-data=sessions > /tmp/glance.dump
ls -lh /tmp/glance.dump
scp /tmp/glance.dump <サーバー名>:/tmp/glance.dump
rm /tmp/glance.dump
```

```bash
# VPS（ops）。§2 で作った空のデータベースに入れる（手元のコンテナと同じ名前 glance-db だが、こちらは VPS のもの）
sudo docker exec -i glance-db pg_restore -U glance -d glance --no-owner --no-privileges --exit-on-error < /tmp/glance.dump
rm /tmp/glance.dump
sudo docker exec glance-db psql -U glance -d glance -Atc "SELECT version_num FROM alembic_version" \
  -c "SELECT count(*) FROM sites" -c "SELECT count(*) FROM gsc_site" -c "SELECT count(*) FROM bing_site_daily"
```

マイグレーションの版（`0005` など。手元で `uv run alembic current` と同じ）と、サイト数・数字の件数が手元と同じならよい。

> 写した後は、手元で取り込み（`python -m glance.sync`）を動かさなくてよい（§9 から本番が毎日取る）。手元の DB は、そのまま手元の開発に使う。

---

## 5. サービスを入れる

```bash
# 手元（glance のリポジトリの根）
scp deploy/systemd/glance-api.service deploy/systemd/glance-cloudflared.service <サーバー名>:/tmp/
```

```bash
# VPS（ops）
command -v cloudflared   # /usr/bin/cloudflared でなければ、glance-cloudflared.service の ExecStart をその場所に直す
sudo install -m 644 /tmp/glance-api.service /tmp/glance-cloudflared.service /etc/systemd/system/
rm /tmp/glance-api.service /tmp/glance-cloudflared.service
sudo systemctl daemon-reload
sudo systemctl enable glance-api
```

まだ起動しない（リリースが無い）。最初のデプロイ（§6）が起動する。Tunnel は §7 で始める。

---

## 6. 最初のデプロイと、鍵の入れ替え

### 6.1 デプロイ

手元の `.env` に、VPS に入る SSH の接続名を書く（git には入らない）:

```bash
# 手元の .env に1行足す
GLANCE_PROD_SSH=<サーバー名>
```

```bash
# 手元（glance のリポジトリの根）。出すのは GitHub の main にあるコミット（push してから流す）
scripts/deploy_prod.sh
```

- 手元で画面をビルドした後、`glance` と打ち込むと送る。SSH の鍵のパスフレーズと、VPS の sudo のパスワードを1回ずつ聞かれる
- VPS の上の流れは `deploy/release.sh`（展開 → Python の環境 → マイグレーション → 切り替え → 確かめる）。最初の回は Python 3.14 を入れるので少し長い
- 最後に `/login → 200`・`/api/me → 401` と「完了」が出ればよい

### 6.2 コマンドを本番の環境で動かす

本番の環境変数で Glance のコマンドを動かすときは、次の形を使う（glance ユーザーで、`/etc/glance/glance.env` を読んで動く）。
毎回打つのが手間なら、ops のシェルの関数にしておく:

```bash
# VPS（ops）
glance_run() {
  sudo systemd-run --quiet --wait --pipe --uid=glance --gid=glance \
    -p EnvironmentFile=/etc/glance/glance.env -p WorkingDirectory=/srv/glance/current \
    /srv/glance/current/.venv/bin/python "$@"
}
```

### 6.3 鍵の入れ替え（手元の鍵を外す）

```bash
# VPS（ops）
glance_run -m glance.rekey --check   # 「古い鍵のまま」が、写した更新トークン・Bing のキーの数だけ出る
glance_run -m glance.rekey           # 新しい鍵で暗号化し直す
glance_run -m glance.rekey --check   # 「古い鍵のまま 0件」になればよい
```

> 「どの鍵でも復号できない」と出たら、何も書き換わっていない。§3 の `<手元の GLANCE_TOKEN_KEY>` を手元の `.env` と見比べる。

0件になったら、手元の鍵を外す。いまの鍵の行は `GLANCE_TOKEN_KEY=<新しい鍵（44文字）>,<手元の鍵（44文字）>` なので、カンマから後ろを消して新しい鍵だけにする。
手で消すと長い鍵の途中を消し間違えやすいので、コマンドで消す（値は画面にも履歴にも出ない）:

```bash
# VPS（ops）
# 1. 念のため、今のファイルを写しておく（同じフォルダ・root だけが読める）
sudo cp -p /etc/glance/glance.env /etc/glance/glance.env.bak

# 2. GLANCE_TOKEN_KEY の行の、最初のカンマから後ろを消す
sudo sed -i -E 's/^(GLANCE_TOKEN_KEY=[^,]*),.*/\1/' /etc/glance/glance.env

# 3. 消えたかを確かめる
sudo grep -c '^GLANCE_TOKEN_KEY=.*,' /etc/glance/glance.env                      # 0（カンマが無い）
sudo awk -F= '/^GLANCE_TOKEN_KEY=/{print length($2)}' /etc/glance/glance.env    # 44（鍵1つ分の長さ）

# 4. API を再起動する
sudo systemctl restart glance-api
systemctl is-active glance-api                                                  # active

# 5. 新しい鍵だけで全部読めるか（SSH をつなぎ直したなら、先に §6.2 の glance_run を定義し直す）
glance_run -m glance.rekey --check                                              # 2行とも「古い鍵のまま 0件」
```

5 で2行とも「古い鍵のまま 0件」になり、「どの鍵でも復号できない」が出なければ成功（ブラウザでのログインは §7・§8 の後なので、§10 で確かめる）。
写しには手元の鍵が残っているので消す:

```bash
sudo rm /etc/glance/glance.env.bak
```

> 5 で「どの鍵でも復号できない」と出たら、まだ手元の鍵で暗号化された値が残っている。写しに戻して再起動し（`sudo cp -p /etc/glance/glance.env.bak /etc/glance/glance.env` → `sudo systemctl restart glance-api`）、`glance_run -m glance.rekey` からやり直す。

### 6.4 VPS の中で見る（公開する前）

Tunnel をつなぐ前でも、SSH のポート転送で手元のブラウザから見られる。デモ（`/demo`）とログイン画面が出ればよい
（Google ログインは、戻り先が `https://glance.crosia.jp` なので §7・§8 の後でないとできない）。

```bash
# 手元。張っている間だけ http://localhost:18101/demo で見える（Ctrl+C で閉じる）
ssh -N -L 18101:127.0.0.1:8101 <サーバー名>
```

---

## 7. Cloudflare（crosia.jp と Tunnel）

アカウントは LeadHub とは分ける（[インフラ設計書](../docs/01_design/infrastructure_design.md) §4）。入口は絞らない（Cloudflare Access は使わない）。

### 7.1 crosia.jp を Cloudflare に入れる

1. Glance 用の Cloudflare のアカウントで「Add a site」→ `crosia.jp` → Free
2. Cloudflare が読み込んだ DNS のレコードを、**今の DNS（レジストラの画面）と1つずつ見比べる**。特にメールの `MX`・`TXT`（SPF・DKIM・DMARC）と、今使っているサブドメイン。足りないものは足す
3. レジストラで、ネームサーバーを Cloudflare が示す2つに変える
4. Cloudflare の画面で crosia.jp が **Active** になるまで待つ（数分〜数時間）。メールが届くことを確かめる

> ⚠️ ネームサーバーを変えると、crosia.jp のドメイン全体の DNS が Cloudflare に移る。2 で抜けたレコードは、切り替えた時点で引けなくなる。

### 7.2 Tunnel を作る

1. Cloudflare の画面 → **Networking → Tunnels** →「Create a tunnel」→ 種類は **Cloudflared**、名前は `glance`
2. インストールのコマンドの画面に出る `eyJ…` の長い文字列（トークン）を控える。**コマンドは打たない**

   （`cloudflared service install` は、LeadHub の Tunnel のサービス `cloudflared.service` を書き換えてしまう）
3. VPS でトークンを置いて、Glance 用のサービスを起動する:
   ```bash
    # VPS（ops）
    sudo install -m 600 /dev/null /etc/glance/cloudflared.env
    EDITOR=nano sudoedit /etc/glance/cloudflared.env     # TUNNEL_TOKEN=<トークン> の1行を書く（deploy/cloudflared.env.example）
    sudo systemctl enable --now glance-cloudflared
    systemctl is-active glance-cloudflared cloudflared   # どちらも active（LeadHub の Tunnel も止まっていないこと）
   ```
4. Cloudflare の画面で、Tunnel の状態が **Healthy** になればよい

> トークンを持っていれば誰でもこの Tunnel を動かせる。漏れたら Tunnel の画面で作り直す（Refresh token）。

### 7.3 glance.crosia.jp を向ける

Tunnel の画面 → **Routes** の **Add route** → **Published application** →
**Hostname**：サブドメイン `glance`・ドメイン `crosia.jp`、**Service URL**：`http://127.0.0.1:8101` → **Add route**

**Always Use HTTPS** をオンにする（http で来た人を https に移す）。Tunnel の画面ではなく、ドメインの画面にある:

1. アカウントのトップで **crosia.jp** を選ぶ
2. 左のメニューの **SSL/TLS** → **Overview** で、暗号化のモードが **Off 以外**か確かめる（Off だと 4 の項目が出ない）
3. **SSL/TLS** → **Edge Certificates** を開く
4. **Always Use HTTPS** をオンにする

crosia.jp のプロキシあり（オレンジの雲）のホスト全部に効く。プロキシなし（灰色の雲）のレコード（メールなど）には効かない。

キャッシュの設定は既定のままでよい（HTML はキャッシュされず、JS・CSS はファイル名に中身のハッシュが入る）。

---

## 8. Google の設定（アプリを公開する）

GCP の、Glance の OAuth クライアントのあるプロジェクトで行う（[インフラ設計書](../docs/01_design/infrastructure_design.md) §5）。§7 が終わってから行う（8.5 で `https://glance.crosia.jp` を開く）。

**画面の開き方**: https://console.cloud.google.com/ → 上のプロジェクトの選択で Glance のプロジェクト → 左のメニューの「API とサービス」→「OAuth 同意画面」。
「Google Auth Platform」の画面になり、左に「概要・ブランディング・対象・クライアント・データアクセス・検証センター」が並ぶ
（英語の画面では Overview・Branding・Audience・Clients・Data Access・Verification Center）。

**ここでの「公開」**: 同意画面の公開ステータスを「テスト」から「本番」に変えること。Google の審査は受けない（外販の前まで。インフラ設計書 §5）。公開すると次のようになる:

- 更新トークンが7日で切れなくなる（「テスト」のままだと、同意から7日で切れ、取り込みが止まる）
- テストユーザーに入れていない Google アカウントでも、同意画面まで進める（Glance の中に入れるのは許可リストの人だけ）
- 審査を受けていないので、同意画面の前に「確認されていないアプリ」の警告が出る。アプリ名は出ず、ドメインだけが出る
- 審査前は、同意した人が**プロジェクトの全期間で100人まで**（あとから増やしたり数え直したりはできない）

> この節の画面で「足りない項目がある」と言われて先に進めないときは、そこで止めて知らせる（項目を足すために、ほかの設定を変えない）。

### 8.1 使う API が有効か見る

左上のメニュー →「API とサービス」→「有効な API とサービス」の一覧に、次の3つがあればよい（手元で SEO の数字が取れていれば、もう有効になっている）。
無いものは、上の「API とサービスを有効にする」から探して有効にする。

- Google Analytics Data API
- Google Analytics Admin API
- Google Search Console API

### 8.2 ブランディング：ロゴ・ページ・ドメインを入れる

「本番」にするには、ここの項目がすべて入っている必要がある（8.4 で止められる）。ページとロゴは Glance の中にある
（[画面設計書](../docs/01_design/screen_design.md) §2・§8）。

**先に、ページの入ったコミットを出しておく**（§6.1 と同じ `scripts/deploy_prod.sh`）。外から開けるか確かめる:

```bash
# 手元
for p in login privacy terms logo.png; do curl -s -o /dev/null -w "$p %{http_code}\n" https://glance.crosia.jp/$p; done   # 4つとも 200
```

**crosia.jp の所有を、Search Console で確かめておく**。ブランディングを保存すると、Google がホームページのドメインの持ち主かを確かめる（ブランドの確認）。
済んでいないと「ホームページの URL「https://glance.crosia.jp/login」のウェブサイトが登録されていません」ではじかれる:

1. **GCP のプロジェクトのオーナー（または編集者）の Google アカウント**で、Search Console（https://search.google.com/search-console）を開く。別のアカウントで確かめても数えられない
2. 「プロパティを追加」→ 左の「ドメイン」に `crosia.jp` →「続行」。`google-site-verification=` で始まる TXT レコードの文字列が出る
3. Cloudflare の crosia.jp →「DNS」→「Records」→「Add record」: Type `TXT`、Name `@`、Content に 2 の文字列 →「Save」。
   今ある TXT（SPF など）は消さない（TXT は何個あってもよい）。このレコードは確かめた後も消さない（消すと所有の確認が外れる）
4. Search Console に戻って「確認」。DNS が行き渡るまで数分〜数時間かかることがある。失敗したら、時間をおいて押し直す
5. Google の案内では、反映に最大24時間かかる。それから、ブランディングの確認をやり直す（下の 3 の「保存」、または「検証センター」の画面で）

1. 左の「ブランディング」を開く
2. 次のとおり入れる:

   | 項目 | 入れるもの |
   |---|---|
   | アプリ名 | `Glance`（違っていれば直す） |
   | ユーザー サポートメール | 入っているもののまま |
   | アプリのロゴ | ブラウザで https://glance.crosia.jp/logo.png を開いて保存し、そのファイルを選ぶ（120×120 の PNG。元はリポジトリの `web/public/logo.png`） |
   | アプリケーションのホームページ | `https://glance.crosia.jp/login` |
   | アプリケーションのプライバシー ポリシー リンク | `https://glance.crosia.jp/privacy` |
   | アプリケーションの利用規約リンク | `https://glance.crosia.jp/terms` |
   | 承認済みドメイン | 「ドメインを追加」で `crosia.jp`（`glance.crosia.jp` ではない）。8.3 の戻り先に使うドメインは、先にここへ入れておく決まり |
   | デベロッパーの連絡先情報 | 入っているもののまま |

3. 「保存」

> ロゴを入れると、Google がブランドの確認（ホームページ・プライバシーポリシー・ドメインの持ち主か）を行う。上の Search Console の確認は、このためのもの。
> ブランドの確認とは別の、読み取りの許可（GA4・Search Console）の審査は出さない。そのため、同意画面の前の「確認されていないアプリ」の警告は残る。
> ログインは 8.5 の警告を進めればできるはず。できなかったら、そこで止めて知らせる。

### 8.3 クライアント：本番の戻り先を足す

1. 左の「クライアント」→ Glance の OAuth クライアント（種類は「ウェブ アプリケーション」）を開く
2. 「承認済みのリダイレクト URI」の「URI を追加」→ `https://glance.crosia.jp/api/auth/callback` を入れる
3. 手元の `http://localhost:3100/api/auth/callback` は**消さない**（手元の開発で使う）
4. 「承認済みの JavaScript 生成元」は空のままでよい（ログインはサーバーが受けるので使わない）
5. 「保存」

- クライアント ID とシークレットは変わらない。§3 で `/etc/glance/glance.env` に入れたものをそのまま使う。シークレットを作り直さない（作り直すと、手元と本番の両方で入れ替えが要る）
- 保存してから効くまで、5分〜数時間かかることがある（Google の説明）。8.5 で `redirect_uri_mismatch` が出たら、少し待ってやり直す

### 8.4 対象：本番にする（公開）

1. 左の「対象」を開く
2. 「ユーザーの種類」が「外部」、「公開ステータス」が「テスト中」になっているのを見る。ユーザーの種類は変えない
3. 「アプリを公開」→ 確かめる画面で「確認」
4. 公開ステータスが「本番環境」になればよい

- 審査（検証）を勧める案内が出ても、審査は出さない。「検証センター」は触らない
- 「テストユーザー」の一覧は、本番では使われない。消さなくてよい

### 8.5 本番で1回、同意画面を出してログインする

§4 で写した更新トークンは「テスト」のときにもらったもので、同意から7日で切れる。公開した後にもらい直したものに替える
（公開の前にもらったトークンが公開の後も7日で切れるのか、Google の説明には書かれていない。切れても困らないように、もらい直しておく）。

1. ブラウザで https://glance.crosia.jp/api/auth/login?prompt=consent を開く。
   `prompt=consent` は、同意画面を必ず出す指定。ふつうの「Google でログイン」では、2回目からは Google が更新トークンを返さないので、写した古いものが残る
2. 許可リストに入れた Google アカウントを選ぶ
3. 「このアプリは Google で確認されていません」と出る →「詳細」→「glance.crosia.jp（安全ではないページ）に移動」
   （英語の画面では「Advanced」→「Go to glance.crosia.jp (unsafe)」）
4. 許可の画面で、Google アナリティクスと Search Console の読み取りに**チェックを入れて**（「すべて選択」）→「続行」。
   チェックを外したまま進むと取り込みが動かないので、1 からやり直す
5. Glance の画面に入れればよい。新しい更新トークンが保存され、§9 の取り込みもこれを使う

- `redirect_uri_mismatch` が出たら: 8.3 の URI に打ち間違いが無いか見て（`https`・末尾に `/` を付けない）、数分待ってやり直す
- 「このアカウントは使えません」になったら: `/etc/glance/glance.env` の `GLANCE_ALLOWED_EMAILS` に、そのアドレスが入っているか見る（§3）

---

## 9. 取り込みを確かめる

Search Console・Bing の取り込みは、ログイン中に画面を開いたときに、API（`glance-api`）が裏で行う。毎日のタイマーは使わない
（2026-11-29 利用者の決定。[技術設計書](../docs/01_design/technical_design.md) §6.5）。紐づけごとに1日1回で、失敗した回も数える（翌日にやり直す）。

1. ブラウザで https://glance.crosia.jp/seo を開く（§8.5 でログイン済み）
2. 今日まだ取っていなければ、固定バーの右に「取り込み中…」が出る。終わると消え、数字が読み直される
   （§4 で写したデータの続きの数日分なので、数十秒ほど）
3. 失敗が無いか見る:
   ```bash
   # VPS（ops）
   journalctl -u glance-api --since today --no-pager | grep 取り込み   # 何も出なければ失敗なし
   ```

> Search Console の取り込みは、サイト設定で Search Console を紐づけた人の更新トークンで動く。§8.5 でもらい直した更新トークンが使われる。
> 「紐づけた利用者がいません」「許可リストにいません」などで失敗したら、本番の画面でログインし直し、サイト設定で紐づけ直す。

### 9.1 Cloudflare を紐づける（アクセスの画面）

アクセスの画面（`/access`）の数字は、サイトごとに Cloudflare の API トークンで取る（[設計書](../docs/01_design/data_sources.md) §8）。
トークンは Cloudflare のアカウントごとに1つ作る（サイトごとにアカウントが分かれていれば、それぞれで作る）。

1. Cloudflare にそのアカウントでログインし、右上の人の印 →「マイプロフィール」→「API トークン」→「トークンを作成」→ カスタムトークンを始める。名前は見分けのつくもの（例: `Glance`）
2. 次の3つの「読み取り」に印を付ける
   | 分類 | 名前 | 何に使うか |
   |---|---|---|
   | 分析とログ | アカウント分析 | リクエストの数字 |
   | 分析とログ | Radar | ボットの一覧（UA から運営会社を引く） |
   | DNS とゾーン | レジストラ: ドメイン | ドメインの一覧（サイト設定で選ぶ）と、アカウントの番号 |
3. トークンを作り、出たトークンを写す（表示は1回だけ。チャット・ファイル・コミットには貼らない）
4. https://glance.crosia.jp/settings/sites を開き、サイトの「Cloudflare」の列の「設定する」→ トークンの名前を付けて、写したトークンを貼り、「トークンを保存」
   （使えないトークンなら、ここで断られる。権限を見直す）。出たドメインから、そのサイトのドメインを選んで「保存」
5. https://glance.crosia.jp/access を開く。裏で取り込み（初めは32日分。1サイト数十秒ほど）、終わると数字が出る。固定バーの右に「◯ に取得」が出る
6. 失敗が無いか、§9 の 3. と同じく `journalctl -u glance-api --since today --no-pager | grep 取り込み` で見る

> 名前は、2026-11-29 に Cloudflare の画面（権限を分類ごとに選ぶ形）で確かめたもの。この3つで作ったトークンで、手元で取り込みまで通った（2026-11-30）。
> 「レジストラ: ドメイン」の説明は「Grants read access to Cloudflare Registrar domains」だが、ドメインの一覧（GET /zones）はこれで取れた。
> ゾーンの権限は外せない。アカウント分析と Radar だけでは、Glance がアカウントの番号を知る方法が無い（2026-11-30 に一度外して、取り込みが止まった）。
> トークンは Glance の中で暗号化して持つ。Glance に貼ったら、ほかに残さなくてよい（失くしたら作り直して、サイト設定の「入れ直す」で入れる）。
> 取り込みは、画面を開いたとき、前に取ってから10分たっていれば動く（Search Console・Bing は1日1回のまま）。

---

## 10. 確かめる

1. https://glance.crosia.jp/ を開き（§8.5 でログイン済み）、リアルタイム・SEO・サイト設定が、手元と同じサイト・数字で出る。アクセスは、§9.1 で紐づけたサイトの数字が出る
2. ログインせずに https://glance.crosia.jp/demo（デモ）が出る
3. 許可リストにない Google アカウントでは「このアカウントは使えません」になる
4. クッキーとヘッダー（手元）:
   ```bash
    curl -sI https://glance.crosia.jp/login | grep -iE 'x-frame-options|content-security-policy|x-content-type-options'
   ```

    3つとも出ればよい。ブラウザの開発者ツールで、ログイン後のクッキーが `__Host-glance_session`（Secure）になっていることも見る
5. メモリ: `systemctl status glance-api --no-pager | grep Memory`（約0.15GB の見込み。[roadmap.md](../docs/01_design/roadmap.md) §5）

---

## 11. ふだんの運用

| すること | どうやるか |
|---|---|
| 新しいコードを出す | 手元で `scripts/deploy_prod.sh`（main に push してから） |
| ログインできる人を足す・外す | `EDITOR=nano sudoedit /etc/glance/glance.env` の `GLANCE_ALLOWED_EMAILS` → `sudo systemctl restart glance-api` |
| 取り込みの失敗を見る | `journalctl -u glance-api --since today --no-pager \| grep 取り込み`（失敗だけが出る。成否は DB の取得ログ `sync_runs` にも残る） |
| 取り込みを動かす | 画面を開く（Search Console・Bing は今日まだの紐づけだけ、Cloudflare は前に取ってから10分たったものだけ取る）。同じ日に取り直すとき・表ごとの結果を見たいときは、§6.2 の `glance_run -m glance.sync`（`--site <サイト ID>`・`--source gsc`（`bing`・`cloudflare` も）で絞れる。Search Console の過去分は `--months 16`。新しいサイトは3ヶ月前の月初からしか取らないため）。SEO・アクセスの画面に「取り込み中…」が出ているあいだは、そのソースを動かさない（同じ表を重ねて取らない） |
| API のログを見る | `journalctl -u glance-api -n 100 --no-pager` |
| 暗号化の鍵を入れ替える | [技術設計書](../docs/01_design/technical_design.md) §5 の手順。コマンドは §6.2 の `glance_run -m glance.rekey` |

> 本番でログの段階を DEBUG にしない。Google の SDK のログを開く環境変数（`GOOGLE_SDK_PYTHON_LOGGING_SCOPE`）も設定しない（[技術設計書](../docs/01_design/technical_design.md) §9）。

---

## 12. 戻し方

| どこで | すること |
|---|---|
| デプロイの途中（展開・Python の環境・マイグレーション）で失敗 | 何も切り替わっていない。前のリリースが動いたまま |
| 切り替えた後に、新しいリリースが答えない | `deploy/release.sh` が前のリリースに自動で戻す |
| 切り替えた後に問題が出た | 下のコマンドで、前のリリースに戻して再起動する（数秒） |

```bash
# VPS（ops）。リリースは新しい順に並ぶ。戻したいもの（ふつうは2行目）を選ぶ
sudo ls -1t /srv/glance/releases
sudo ln -sfn /srv/glance/releases/<戻したいリリース> /srv/glance/current
sudo systemctl restart glance-api
```

> マイグレーション（DB のテーブル定義）は自動では戻さない。戻したリリースが新しいテーブル定義で動かないときは、Claude に相談する。

---

## 13. DB のコンテナの運用

Glance の DB のコンテナは、LeadHub の DB とは別に止めたり上げたりできる。

| すること | コマンド（VPS・ops） |
|---|---|
| 様子を見る | `sudo docker compose -f /srv/glance/db/compose.yml ps`、`sudo docker stats --no-stream glance-db`（メモリ） |
| 再起動する | `sudo docker compose -f /srv/glance/db/compose.yml restart`（API と取り込みは、つなぎ直すまで少しの間エラーになる） |
| PostgreSQL 16 の中の版を上げる（16.x） | `sudo docker compose -f /srv/glance/db/compose.yml pull`、続けて `sudo docker compose -f /srv/glance/db/compose.yml up -d` |

> PostgreSQL の大きな版（16 → 17 など）を上げるときは、データの移し替えが要る。手元の `docker-compose.yml` と一緒に、Claude に相談する。
> バックアップは取らない決まり（[インフラ設計書](../docs/01_design/infrastructure_design.md) §7）なので、ボリューム `glance_db_data` を消さない（`docker compose down -v` は使わない）。
