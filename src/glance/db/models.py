"""テーブルの定義（database_design.md §2）。"""

from datetime import date, datetime
from enum import IntEnum
from typing import Literal

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    SmallInteger,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class Base(DeclarativeBase):
    pass


class Tenant(Base):
    """顧客（データを分ける単位）。いまは利用者1人に1つで、初めてログインしたときに作る（名前はその人のメールアドレス）。

    マイグレーションで作った「自社」には、この決まりの前からいた利用者が入っている（2026-11-28 利用者の決定）。
    """

    __tablename__ = "tenants"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(200))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class User(Base):
    """利用者。Google でログインした人（technical_design.md §4）。"""

    __tablename__ = "users"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    tenant_id: Mapped[int] = mapped_column(ForeignKey("tenants.id"), index=True)
    google_sub: Mapped[str] = mapped_column(String(255), unique=True)
    email: Mapped[str] = mapped_column(String(320))
    # 更新トークン（Fernet で暗号化したもの）。Google でログインしたときに入る（フェイクのログインでは空）
    refresh_token_encrypted: Mapped[str | None] = mapped_column(Text)
    scopes: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    last_login_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class LoginSession(Base):
    """ログインのセッション。ID そのものは持たず、ハッシュだけを持つ。"""

    __tablename__ = "sessions"

    id_hash: Mapped[str] = mapped_column(String(64), primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class Site(Base):
    """サイト。並び順はリアルタイムの表・グラフの色の順になる。

    Search Console・Bing の紐づけ先は、接続設定（connections）の target に持つ。
    """

    __tablename__ = "sites"
    __table_args__ = (UniqueConstraint("tenant_id", "ga4_property_id"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    tenant_id: Mapped[int] = mapped_column(ForeignKey("tenants.id"), index=True)
    name: Mapped[str] = mapped_column(String(200))
    sort_order: Mapped[int] = mapped_column(Integer)
    timezone: Mapped[str] = mapped_column(String(64))
    ga4_property_id: Mapped[str | None] = mapped_column(String(32))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class BingKey(Base):
    """Bing の API キー。顧客ごとに複数持て、サイトごとにどれを使うか選ぶ（data_sources.md §4）。

    キーそのものは画面に出さず、名前と末尾4文字だけを出す。
    """

    __tablename__ = "bing_keys"
    __table_args__ = (UniqueConstraint("tenant_id", "name"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    tenant_id: Mapped[int] = mapped_column(ForeignKey("tenants.id"), index=True)
    name: Mapped[str] = mapped_column(String(100))
    # 項目の名前は Cloudflare のトークンとそろえる（glance/keys.py で同じに扱う）。DB の列は key_encrypted
    secret_encrypted: Mapped[str] = mapped_column("key_encrypted", Text)  # Fernet で暗号化したもの
    last4: Mapped[str] = mapped_column(String(4))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class CloudflareToken(Base):
    """Cloudflare の API トークン（アクセスの画面。screen_design.md §9）。顧客ごとに複数持て、サイトごとにどれを使うか選ぶ。

    Cloudflare のアカウントごとに1つ作る（権限は アカウント分析・Radar・レジストラ: ドメインの読み取り。deploy/vps_setup.md §9.1）。
    トークンそのものは画面に出さず、名前と末尾4文字だけを出す。
    """

    __tablename__ = "cloudflare_tokens"
    __table_args__ = (UniqueConstraint("tenant_id", "name"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    tenant_id: Mapped[int] = mapped_column(ForeignKey("tenants.id"), index=True)
    name: Mapped[str] = mapped_column(String(100))
    # Fernet で暗号化したもの。項目の名前は Bing のキーとそろえる（glance/keys.py）。DB の列は token_encrypted
    secret_encrypted: Mapped[str] = mapped_column("token_encrypted", Text)
    last4: Mapped[str] = mapped_column(String(4))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class BufferKey(Base):
    """Buffer の API キー（SNS の画面。sns_design.md §4）。顧客ごとに複数持て、サイトごとにどれを使うか選ぶ。

    個人用の API キー（Buffer の Settings → API で作る）。投稿の数字は、個人用のキーでしか読めない。
    キーそのものは画面に出さず、名前と末尾4文字だけを出す。
    """

    __tablename__ = "buffer_keys"
    __table_args__ = (UniqueConstraint("tenant_id", "name"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    tenant_id: Mapped[int] = mapped_column(ForeignKey("tenants.id"), index=True)
    name: Mapped[str] = mapped_column(String(100))
    # Fernet で暗号化したもの。項目の名前は Bing のキーとそろえる（glance/keys.py）。DB の列は key_encrypted
    secret_encrypted: Mapped[str] = mapped_column("key_encrypted", Text)
    last4: Mapped[str] = mapped_column(String(4))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


Source = Literal["gsc", "bing", "cloudflare", "ga4", "buffer"]  # 取り込むソース


class Connection(Base):
    """データ接続。ソースごとに1行で、この行があれば紐づけている。紐づけを外すと消す。

    target は紐づけ先（Search Console・Bing のサイトの URL、Cloudflare はドメイン（ゾーンの名前）、GA4 はプロパティ ID（サイトの
    ga4_property_id と同じ。取得ログの紐づけ先とそろえるため。0007 までに作った GA4 の行は、0008 で埋めた）、Buffer は組織の ID）。
    Google（GA4・Search Console）は、どの利用者の更新トークンで API を呼ぶかを持つ。
    Bing・Cloudflare・Buffer は、どのキー・トークンで API を呼ぶかを持つ（使っているキー・トークンは消せない）。
    """

    __tablename__ = "connections"
    __table_args__ = (
        UniqueConstraint("site_id", "source"),
        CheckConstraint("source = 'ga4' OR target IS NOT NULL", name="ck_connections_target"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    site_id: Mapped[int] = mapped_column(ForeignKey("sites.id", ondelete="CASCADE"))
    source: Mapped[str] = mapped_column(String(16))  # ga4 / gsc / bing / cloudflare / buffer
    auth_method: Mapped[str] = mapped_column(String(16))  # google / api_key
    target: Mapped[str | None] = mapped_column(Text)
    user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    bing_key_id: Mapped[int | None] = mapped_column(ForeignKey("bing_keys.id", ondelete="RESTRICT"))
    cloudflare_token_id: Mapped[int | None] = mapped_column(ForeignKey("cloudflare_tokens.id", ondelete="RESTRICT"))
    buffer_key_id: Mapped[int | None] = mapped_column(ForeignKey("buffer_keys.id", ondelete="RESTRICT"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


# --- 取り込み（data_sources.md §1・§3・§4、database_design.md §4・§5） ---------------------------
# どのデータの表も、サイトを削除したら一緒に消す（database_design.md §2）。紐づけを外しても消さない


def _site_fk() -> Mapped[int]:
    return mapped_column(ForeignKey("sites.id", ondelete="CASCADE"), primary_key=True)


class SyncRun(Base):
    """取得ログ。サイト・ソース・表・対象期間・行数・成否。取り終えたかの判断（glance/sync/auto.py）と、次に取る範囲に使う。"""

    __tablename__ = "sync_runs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    site_id: Mapped[int] = mapped_column(ForeignKey("sites.id", ondelete="CASCADE"), index=True)
    source: Mapped[str] = mapped_column(String(16))  # gsc / bing / cloudflare / ga4 / buffer
    table_name: Mapped[str] = mapped_column(String(64))
    # 取った先（Search Console・Bing のサイトの URL）。紐づけ先を変えたら、前の先の数字を消して取り直すのに使う
    target: Mapped[str | None] = mapped_column(Text)
    start_date: Mapped[date | None] = mapped_column(Date)
    end_date: Mapped[date | None] = mapped_column(Date)
    rows: Mapped[int] = mapped_column(Integer, default=0)
    ok: Mapped[bool] = mapped_column(Boolean)
    error: Mapped[str | None] = mapped_column(Text)
    note: Mapped[str | None] = mapped_column(Text)  # 成功したが、知らせておくこと（件数の上限に達した、など）
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    finished_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class _Ga4Metrics:
    """GA4 の共通の指標（database_design.md §3）。エンゲージメント時間は秒。"""

    sessions: Mapped[int] = mapped_column(Integer)
    engaged_sessions: Mapped[int] = mapped_column(Integer)
    page_views: Mapped[int] = mapped_column(Integer)
    engagement_seconds: Mapped[int] = mapped_column(Integer)
    key_events: Mapped[int] = mapped_column(Integer)


class Ga4DailyTotal(_Ga4Metrics, Base):
    """GA4 の全体（日付×言語×ランディングページ）。全体の数字・ランディングページの表はここから出す（database_design.md §3）。
    ランディングページは、日ごとにセッションの多い順に上位300と、残りを足した「(その他)」。(not set) はいつも残す。"""

    __tablename__ = "ga4_totals"

    site_id: Mapped[int] = _site_fk()
    date: Mapped[date] = mapped_column(Date, primary_key=True)
    language: Mapped[str] = mapped_column(Text, primary_key=True)
    landing_page: Mapped[str] = mapped_column(Text, primary_key=True)


class Ga4DailyPage(Base):
    """GA4 の閲覧ページ（日付×ページ×タイトル×言語）。日ごとに PV の多い順に上位300ページと、残りを足した「(その他)」（タイトルは空）。"""

    __tablename__ = "ga4_pages"

    site_id: Mapped[int] = _site_fk()
    date: Mapped[date] = mapped_column(Date, primary_key=True)
    page: Mapped[str] = mapped_column(Text, primary_key=True)
    page_title: Mapped[str] = mapped_column(Text, primary_key=True)
    language: Mapped[str] = mapped_column(Text, primary_key=True)
    page_views: Mapped[int] = mapped_column(Integer)
    engagement_seconds: Mapped[int] = mapped_column(Integer)


class Ga4DailyAudience(_Ga4Metrics, Base):
    """GA4 のオーディエンス（日付×チャネル×デバイス×新規/リピーター×国×言語×ランディングページ）。
    チャネル・デバイス・新規/リピーター・国の数はここから出す。ランディングページは全体の表と同じ上位300と「(その他)」。
    地域は持たない（1つのセッションが複数の地域に数えられ、合計が全体より約1割多くなったため。2026-12-01 利用者の決定）。"""

    __tablename__ = "ga4_audience"

    site_id: Mapped[int] = _site_fk()
    date: Mapped[date] = mapped_column(Date, primary_key=True)
    channel: Mapped[str] = mapped_column(Text, primary_key=True)
    device: Mapped[str] = mapped_column(Text, primary_key=True)
    new_vs_returning: Mapped[str] = mapped_column(Text, primary_key=True)
    country: Mapped[str] = mapped_column(Text, primary_key=True)
    language: Mapped[str] = mapped_column(Text, primary_key=True)
    landing_page: Mapped[str] = mapped_column(Text, primary_key=True)


class Ga4DailyUtmDevice(_Ga4Metrics, Base):
    """GA4 の UTM×デバイス（日付×参照元×メディア×キャンペーン×term×content×デバイス×言語×ランディングページ）。
    参照元/メディアの数はここから出す。チャネルは持たない（軸が9個を超えるため。database_design.md §3）。"""

    __tablename__ = "ga4_utm_device"

    site_id: Mapped[int] = _site_fk()
    date: Mapped[date] = mapped_column(Date, primary_key=True)
    source: Mapped[str] = mapped_column(Text, primary_key=True)
    medium: Mapped[str] = mapped_column(Text, primary_key=True)
    campaign: Mapped[str] = mapped_column(Text, primary_key=True)
    term: Mapped[str] = mapped_column(Text, primary_key=True)
    content: Mapped[str] = mapped_column(Text, primary_key=True)
    device: Mapped[str] = mapped_column(Text, primary_key=True)
    language: Mapped[str] = mapped_column(Text, primary_key=True)
    landing_page: Mapped[str] = mapped_column(Text, primary_key=True)


class Ga4DailyEvent(Base):
    """GA4 のイベント（日付×イベント名×チャネル×デバイス×言語×ランディングページ）。"""

    __tablename__ = "ga4_events"

    site_id: Mapped[int] = _site_fk()
    date: Mapped[date] = mapped_column(Date, primary_key=True)
    event_name: Mapped[str] = mapped_column(Text, primary_key=True)
    channel: Mapped[str] = mapped_column(Text, primary_key=True)
    device: Mapped[str] = mapped_column(Text, primary_key=True)
    language: Mapped[str] = mapped_column(Text, primary_key=True)
    landing_page: Mapped[str] = mapped_column(Text, primary_key=True)
    event_count: Mapped[int] = mapped_column(Integer)


class Ga4Users(Base):
    """GA4 のユーザー数（期間の単位×期間の始まり×内訳の種類×内訳の値×言語）。database_design.md §3。
    いまは画面のカードに使う、日ごと（period=day）の全体（breakdown=total、値は空）だけを取る。"""

    __tablename__ = "ga4_users"

    site_id: Mapped[int] = _site_fk()
    period: Mapped[str] = mapped_column(String(8), primary_key=True)  # day / week / month
    date: Mapped[date] = mapped_column(Date, primary_key=True)  # 期間の始まり
    breakdown: Mapped[str] = mapped_column(String(32), primary_key=True)  # total / channel / device / new_vs_returning / country
    breakdown_value: Mapped[str] = mapped_column(Text, primary_key=True)
    language: Mapped[str] = mapped_column(Text, primary_key=True)
    users: Mapped[int] = mapped_column(Integer)
    new_users: Mapped[int] = mapped_column(Integer)
    active_users: Mapped[int] = mapped_column(Integer)


class Ga4Hourly(_Ga4Metrics, Base):
    """GA4 の1時間ごと（日時×チャネル×参照元×メディア×キャンペーン×デバイス×言語×ランディングページなしか）。昨日までの14日と今日だけ持つ。"""

    __tablename__ = "ga4_hourly"

    site_id: Mapped[int] = _site_fk()
    hour: Mapped[datetime] = mapped_column(DateTime(timezone=True), primary_key=True)  # 時の始まり（日本時間）
    channel: Mapped[str] = mapped_column(Text, primary_key=True)
    source: Mapped[str] = mapped_column(Text, primary_key=True)
    medium: Mapped[str] = mapped_column(Text, primary_key=True)
    campaign: Mapped[str] = mapped_column(Text, primary_key=True)
    device: Mapped[str] = mapped_column(Text, primary_key=True)
    language: Mapped[str] = mapped_column(Text, primary_key=True)
    no_landing: Mapped[bool] = mapped_column(Boolean, primary_key=True)  # ランディングページなし（(not set)）のセッションか


class _GscCounts:
    """GSC の指標のうち、どの検索タイプにもあるもの。"""

    clicks: Mapped[int] = mapped_column(Integer)
    impressions: Mapped[int] = mapped_column(Integer)


class _GscMetrics(_GscCounts):
    """検索（web）の指標。掲載順位は「順位×表示回数」も持ち、集計では表示回数の重みつき平均にする（database_design.md §6）。"""

    position: Mapped[float] = mapped_column(Float)
    position_weighted: Mapped[float] = mapped_column(Float)


class GscSite(_GscMetrics, Base):
    """サイト全体（日付×国×デバイス）。サイト全体の数字はここから出す（database_design.md §4）。"""

    __tablename__ = "gsc_site"

    site_id: Mapped[int] = _site_fk()
    date: Mapped[date] = mapped_column(Date, primary_key=True)
    country: Mapped[str] = mapped_column(String(16), primary_key=True)
    device: Mapped[str] = mapped_column(String(16), primary_key=True)


class GscPage(_GscMetrics, Base):
    """ページ（日付×ページ×デバイス）。ページはパスにそろえる（database_design.md §7）。"""

    __tablename__ = "gsc_page"

    site_id: Mapped[int] = _site_fk()
    date: Mapped[date] = mapped_column(Date, primary_key=True)
    page: Mapped[str] = mapped_column(Text, primary_key=True)
    device: Mapped[str] = mapped_column(String(16), primary_key=True)


class GscQueryPage(_GscMetrics, Base):
    """クエリ×ページ（日付）。伏せられたクエリと、月ごとに整理した少ないクエリは入らない（data_sources.md §3）。"""

    __tablename__ = "gsc_query_page"

    site_id: Mapped[int] = _site_fk()
    date: Mapped[date] = mapped_column(Date, primary_key=True)
    query: Mapped[str] = mapped_column(Text, primary_key=True)
    page: Mapped[str] = mapped_column(Text, primary_key=True)


class GscDiscoverPage(_GscCounts, Base):
    """ディスカバーのページ（日付×ページ）。掲載順位は無い。検索（web）の表とは足さない（database_design.md §4）。"""

    __tablename__ = "gsc_discover_page"

    site_id: Mapped[int] = _site_fk()
    date: Mapped[date] = mapped_column(Date, primary_key=True)
    page: Mapped[str] = mapped_column(Text, primary_key=True)


class BingSiteDaily(Base):
    """Bing のサイト全体の日次（GetRankAndTrafficStats）。raw は API が返した1件そのもの（後から取り直せないため）。"""

    __tablename__ = "bing_site_daily"

    site_id: Mapped[int] = _site_fk()
    date: Mapped[date] = mapped_column(Date, primary_key=True)
    clicks: Mapped[int] = mapped_column(Integer)
    impressions: Mapped[int] = mapped_column(Integer)
    raw: Mapped[dict] = mapped_column(JSONB)


class BingPageWeekly(Base):
    """Bing のページ別の週次（GetPageStats。上位100ページのみ）。week は API が返す週の日付。"""

    __tablename__ = "bing_page_weekly"

    site_id: Mapped[int] = _site_fk()
    week: Mapped[date] = mapped_column(Date, primary_key=True)
    page: Mapped[str] = mapped_column(Text, primary_key=True)
    clicks: Mapped[int] = mapped_column(Integer)
    impressions: Mapped[int] = mapped_column(Integer)
    position: Mapped[float | None] = mapped_column(Float)  # 表示されたときの平均掲載順位
    raw: Mapped[dict] = mapped_column(JSONB)


class BingCrawlDaily(Base):
    """Bing のクロールの日次（GetCrawlStats）。インデックス数・被リンク数はその日の在庫なので足さない。"""

    __tablename__ = "bing_crawl_daily"

    site_id: Mapped[int] = _site_fk()
    date: Mapped[date] = mapped_column(Date, primary_key=True)
    crawled: Mapped[int] = mapped_column(Integer)
    indexed: Mapped[int] = mapped_column(Integer)
    backlinks: Mapped[int] = mapped_column(Integer)
    crawl_errors: Mapped[int] = mapped_column(Integer)
    raw: Mapped[dict] = mapped_column(JSONB)


class SitemapUrl(Base):
    """サイトマップに載っている URL（パスにそろえる）。取り込みのたびに入れ替える（前回読めなかったら前のまま）。

    検索に出たページ（gsc_page で imp 1回以上）と突き合わせて、インデックスの目安を出す（screen_design.md §7）。
    """

    __tablename__ = "sitemap_urls"

    site_id: Mapped[int] = _site_fk()
    path: Mapped[str] = mapped_column(Text, primary_key=True)


# --- アクセス（Cloudflare。screen_design.md §9、data_sources.md §8、database_design.md §10）-----------------------
# IP は取らない（2026-11-29 利用者の決定）。数は Cloudflare の抜き取りからの推計。
# granularity は "day"（1日ごと。ずっと持つ。at はその日の0時（日本時間））と "hour"（1時間ごと。直近48時間だけ持ち、
# 取り込むたびに入れ替える。at はその時の始まり）。action は Cloudflare がしたこと（CfAction）


class CfAction(IntEnum):
    """Cloudflare がしたこと（securityAction を3つにまとめたもの。glance/sync/cloudflare.py の action_code）。"""

    NONE = 0
    BLOCK = 1
    CHALLENGE = 2  # チャレンジを出した（通った・飛ばしたものは NONE）


class CfAgent(Base):
    """UA とボット判定の組（同じ UA でも、ボット判定の有無・種類で別の行。名乗りだけの偽物と見分けるため）。"""

    __tablename__ = "cf_agents"
    __table_args__ = (UniqueConstraint("user_agent", "verified"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_agent: Mapped[str] = mapped_column(Text)
    verified: Mapped[str] = mapped_column(String(64))  # Cloudflare の verifiedBotCategory。判定が無ければ ""


class CfPath(Base):
    __tablename__ = "cf_paths"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    path: Mapped[str] = mapped_column(Text, unique=True)


class _CfBucket:
    site_id: Mapped[int] = _site_fk()
    granularity: Mapped[str] = mapped_column(String(4), primary_key=True)  # day / hour
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True), primary_key=True)


class CfSiteStat(_CfBucket, Base):
    """サイトの合計（期間の全部のリクエスト。上位で切らない）。"""

    __tablename__ = "cf_site_stats"

    requests: Mapped[int] = mapped_column(Integer)
    verified_bots: Mapped[int] = mapped_column(Integer)  # ボット判定のあるもの
    status_4xx: Mapped[int] = mapped_column(Integer)
    status_5xx: Mapped[int] = mapped_column(Integer)
    blocked: Mapped[int] = mapped_column(Integer)
    challenged: Mapped[int] = mapped_column(Integer)


class CfAgentStat(_CfBucket, Base):
    """UA ごと（ステータス・対応ごと）。ほぼ全部を持つ（1日に数百件）。"""

    __tablename__ = "cf_agent_stats"

    agent_id: Mapped[int] = mapped_column(ForeignKey("cf_agents.id"), primary_key=True)
    status: Mapped[int] = mapped_column(SmallInteger, primary_key=True)
    action: Mapped[int] = mapped_column(SmallInteger, primary_key=True)
    requests: Mapped[int] = mapped_column(Integer)


class CfPageStat(_CfBucket, Base):
    """ページごと（ステータス・対応ごと）。多い順に上位だけを持つ（glance/sync/cloudflare.py）。"""

    __tablename__ = "cf_page_stats"

    path_id: Mapped[int] = mapped_column(ForeignKey("cf_paths.id"), primary_key=True)
    status: Mapped[int] = mapped_column(SmallInteger, primary_key=True)
    action: Mapped[int] = mapped_column(SmallInteger, primary_key=True)
    requests: Mapped[int] = mapped_column(Integer)


class CfCrossStat(_CfBucket, Base):
    """UA×ページ（ステータスごと）。行を押したときの「来たページ」「来た UA」に使う。多い順に上位だけを持つ。"""

    __tablename__ = "cf_cross_stats"

    agent_id: Mapped[int] = mapped_column(ForeignKey("cf_agents.id"), primary_key=True)
    path_id: Mapped[int] = mapped_column(ForeignKey("cf_paths.id"), primary_key=True)
    status: Mapped[int] = mapped_column(SmallInteger, primary_key=True)
    requests: Mapped[int] = mapped_column(Integer)


class RadarBot(Base):
    """Cloudflare Radar のボットの一覧（GET /radar/bots。BotBase）。UA から運営会社を引くのに使う。全員で共通。

    1日1回、アクセスの取り込みのときに取り直す（全部入れ替える）。UA の型（patterns）の無いボットも持つ。
    """

    __tablename__ = "radar_bots"

    slug: Mapped[str] = mapped_column(String(200), primary_key=True)
    name: Mapped[str] = mapped_column(Text)
    operator: Mapped[str] = mapped_column(Text)
    categories: Mapped[list] = mapped_column(JSONB)
    patterns: Mapped[list] = mapped_column(JSONB)
    fetched_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


# --- SNS の画面（Buffer。sns_design.md §7、database_design.md §11） ------------------------------


class BufferPost(Base):
    """Buffer で送った投稿と、今の数字（投稿ごとに最新の値だけを持つ。取り込むたびに書き換える）。

    取り込むのは X と Threads の投稿だけ。network は x / threads（Buffer の channelService の twitter / threads）。
    views は X のインプレッションと Threads の閲覧数。clicks は X だけ、quotes は Threads だけ（もう片方は None）。
    path と utm_source は、本文の中のサイトの URL から取り出したもの（記事への流入を GA4 で数えるのに使う。無ければ None）。
    """

    __tablename__ = "buffer_posts"
    __table_args__ = (Index("ix_buffer_posts_site_sent", "site_id", "sent_at"),)

    site_id: Mapped[int] = _site_fk()
    post_id: Mapped[str] = mapped_column(Text, primary_key=True)
    channel_id: Mapped[str] = mapped_column(Text)
    network: Mapped[str] = mapped_column(String(16))
    sent_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    text: Mapped[str] = mapped_column(Text)
    path: Mapped[str | None] = mapped_column(Text)
    utm_source: Mapped[str | None] = mapped_column(Text)
    external_link: Mapped[str | None] = mapped_column(Text)
    views: Mapped[int] = mapped_column(Integer)
    reactions: Mapped[int] = mapped_column(Integer)
    comments: Mapped[int] = mapped_column(Integer)
    reposts: Mapped[int] = mapped_column(Integer)
    clicks: Mapped[int | None] = mapped_column(Integer)
    quotes: Mapped[int | None] = mapped_column(Integer)
