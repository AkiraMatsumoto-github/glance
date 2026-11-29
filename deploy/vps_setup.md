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
| §9 | 毎日の取り込みを始める | VPS |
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
| サービス | `glance-api`（API と画面。127.0.0.1:8101）・`glance-cloudflared`（Tunnel）・`glance-sync.timer`（毎日の取り込み） | — |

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
scp deploy/systemd/glance-api.service deploy/systemd/glance-sync.service deploy/systemd/glance-sync.timer \
    deploy/systemd/glance-cloudflared.service <サーバー名>:/tmp/
```

```bash
# VPS（ops）
command -v cloudflared   # /usr/bin/cloudflared でなければ、glance-cloudflared.service の ExecStart をその場所に直す
sudo install -m 644 /tmp/glance-api.service /tmp/glance-sync.service /tmp/glance-sync.timer \
    /tmp/glance-cloudflared.service /etc/systemd/system/
rm /tmp/glance-api.service /tmp/glance-sync.service /tmp/glance-sync.timer /tmp/glance-cloudflared.service
sudo systemctl daemon-reload
sudo systemctl enable glance-api
```

まだ起動しない（リリースが無い）。最初のデプロイ（§6）が起動する。Tunnel は §7、毎日の取り込みは §9 で始める。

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

- 更新トークンが7日で切れなくなる（「テスト」のままだと、同意から7日で切れ、毎日の取り込みが止まる）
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

> ロゴを入れた本番のアプリは、Google の説明では審査（ブランドの確認）の対象になる。審査は出さない。
> 審査を通るまで、同意画面にはロゴとアプリ名が出ず、ドメインだけが出る。ログインは 8.5 の警告を進めればできるはず。できなかったら、そこで止めて知らせる。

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

## 9. 毎日の取り込みを始める

```bash
# VPS（ops）
sudo systemctl enable --now glance-sync.timer
systemctl list-timers glance-sync.timer      # 次に動く時刻（毎日 6:00 ごろ。日本時間）

# すぐ1回動かして確かめる（写したデータの続き、直近の数日分なので数分で終わる）
sudo systemctl start glance-sync
journalctl -u glance-sync -n 50 --no-pager   # 表ごとに「OK」が並べばよい
```

> Search Console の取り込みは、サイト設定で Search Console を紐づけた人の更新トークンで動く。§8.5 でもらい直した更新トークンが使われる。
> 「紐づけた利用者がいません」「許可リストにいません」などで失敗したら、本番の画面でログインし直し、サイト設定で紐づけ直す。

---

## 10. 確かめる

1. https://glance.crosia.jp/ を開き（§8.5 でログイン済み）、リアルタイム・SEO・サイト設定が、手元と同じサイト・数字で出る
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
| ログインできる人を足す・外す | `EDITOR=nano sudoedit /etc/glance/glance.env` の `GLANCE_ALLOWED_EMAILS` → `sudo systemctl restart glance-api`（取り込みは毎回読むので再起動は要らない） |
| 取り込みの様子を見る | `journalctl -u glance-sync -n 100 --no-pager`、`systemctl status glance-sync` |
| 取り込みを今すぐ動かす | `sudo systemctl start glance-sync` |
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
