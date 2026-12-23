// API の応答の型（docs/01_design/technical_design.md §6）

export type Me = { email: string };

// 画面を開いたときの取り込み（POST・GET /api/sync）。この顧客の、取り込みが動いているソースと、ソースごとの
// 取り込みが終わった回数（API を起動してから。GA4 の「更新」は、今日を取り終えた所と昨日を取り終えた所で1回ずつ増える）
export type SyncSource = "gsc" | "bing" | "cloudflare" | "ga4" | "buffer";
export type SyncStatus = { running: SyncSource[]; finished: Record<SyncSource, number> };

// Search Console・Bing・Cloudflare・Buffer の紐づけ先と、Bing・Cloudflare・Buffer で使うキー・トークン。紐づけていないものは null
export type SiteLinks = {
  gsc_site_url: string | null;
  bing_site_url: string | null;
  bing_key_id: number | null;
  cloudflare_zone: string | null; // Cloudflare（アクセスの画面）のドメイン
  cloudflare_token_id: number | null;
  buffer_organization: string | null; // Buffer（SNS の画面）の組織の ID
  buffer_key_id: number | null;
};

// 紐づけ先の1つ（Bing・Cloudflare・Buffer のキーで見られるもの）。value を紐づけ先として保存し、画面には label を出す
// （Bing・Cloudflare はどちらも同じ。Buffer は組織の ID と、名前と中の SNS）
export type LinkTarget = { value: string; label: string };

export type Site = {
  id: number;
  name: string;
  ga4_property_id: string | null;
  links: SiteLinks;
};

// GA4 のプロパティと同じドメインの Search Console のサイト（見つからなければ null）と、選べるサイト
export type SearchConsoleMatch = { site_url: string | null; candidates: string[] };
export type GaProperty = {
  property_id: string;
  name: string;
  added: boolean;
  // 追加済みのとき・Search Console のサイトの一覧を取れないとき（API を有効にしていないなど）は null
  search_console: SearchConsoleMatch | null;
};
// サイトの Search Console の紐づけ先（current）、同じドメインのサイト（suggested）、選べるサイト
export type GscChoice = { current: string | null; suggested: string | null; candidates: string[] };
// Bing の API キー・Cloudflare の API トークン。キーそのものは返らず、名前と末尾4文字だけ
export type SavedKey = { id: number; name: string; last4: string };
export type GaAccount = { account_id: string; name: string; properties: GaProperty[] };

export type Totals = { page_views: number; active_users: number; key_events: number };
export type MinuteRow = { minutes_ago: number; page_views: number; active_users: number };
export type PageRow = { title: string; page_views: number; active_users: number };
// key は deviceCategory の値（mobile など）か、countryId（JP など）。ユーザーの属性なので UU だけ
export type BreakdownRow = { key: string; active_users: number };
export type EventRow = { name: string; event_count: number };

export type RealtimeErrorKind = "timeout" | "permission_denied" | "quota" | "error";

export type RealtimeSite =
  | {
      site_id: number;
      name: string;
      status: "ok";
      last_30_min: Totals;
      per_minute: MinuteRow[];
      top_pages: PageRow[];
      devices: BreakdownRow[];
      countries: BreakdownRow[];
      events: EventRow[];
    }
  | { site_id: number; name: string; status: "error"; error: RealtimeErrorKind };

export type OkSite = Extract<RealtimeSite, { status: "ok" }>;

export type Realtime = {
  fetched_at: string;
  sites: RealtimeSite[];
};

export type Metric = "page_views" | "active_users";

// 日付で数える画面（SEO・GA4）の期間と比べる期間（src/glance/periods.py）
export type PeriodName = "last_7_days" | "last_28_days" | "this_month" | "last_month" | "custom";
// GA4 の画面の期間。SEO と同じ選び方に、今日（途中）と昨日を足したもの（今日の数字があるのは GA4 だけ。2026-12-01 利用者の決定。
// 昨日は 2026-12-03 利用者の依頼）
export type Ga4PeriodName = PeriodName | "today" | "yesterday";
export type CompareName = "previous_period" | "previous_year" | "none";
export type Span = { start: string; end: string };
// 推移の区切り（アクセス・GA4）
export type Bucket = "hour" | "day";

// SEO（docs/01_design/technical_design.md §6.3）。Google と Bing で同じ形。Bing は掲載順位が null、クエリが空
export type SeoEngine = "google" | "bing";

export type SeoTotals = { clicks: number; impressions: number; position: number | null };
export type SeoDay = SeoTotals & { date: string };
// compare_clicks は、比べる期間のクリック。比べないとき・比べる期間に数字がないときは null。
// position は、表示回数の重みつき平均（Bing で順位が分からないものは null）
type SeoItem = { clicks: number; impressions: number; position: number | null; compare_clicks: number | null };
export type SeoQuery = SeoItem & { query: string };
// タイトルは、GA4 のページの表に同じパスがあるときだけ（無ければ null。パスを出す）
export type SeoPage = SeoItem & { title: string | null; path: string };
// indexed はその日のインデックス数（在庫なので足さない）。数字のない日は null
export type CrawlDay = { date: string; crawled: number | null; indexed: number | null; errors: number | null };

// インデックスの目安。サイトマップの URL 数（まだ読めていなければ null）と並べる。
// indexed は、Google は期間中に検索に1回でも出た（imp 1回以上の）ページのうちサイトマップにあるものの数
// （サイトマップを読めていなければ null）、Bing は Bing のインデックス数（期間の最後の日）。
// pages_shown（サイトマップに無いものも含めた数）と daily（日ごとの検索に出たページ数）は Google だけ
export type SeoIndex = {
  sitemap_urls: number | null;
  sitemap_checked_at: string | null;
  indexed: number | null;
  pages_shown: number | null;
  daily: { date: string; pages: number }[] | null;
};

// Google の Discover の数字（掲載順位は無いので null）。検索の数字とは足さない
export type SeoDiscover = {
  totals: SeoTotals;
  compare_totals: SeoTotals | null;
  daily: SeoDay[];
  compare_daily: SeoDay[] | null;
  pages: SeoPage[];
};

export type SeoSite = {
  site_id: number;
  name: string;
  totals: SeoTotals;
  compare_totals: SeoTotals | null;
  daily: SeoDay[];
  compare_daily: SeoDay[] | null;
  queries: SeoQuery[];
  pages: SeoPage[];
  crawl: CrawlDay[] | null;
  index: SeoIndex;
  discover: SeoDiscover | null; // Google だけ
};

export type Seo = {
  engine: SeoEngine;
  period: Span;
  compare: Span | null; // 比べないときは null
  data_until: string | null; // 取り込んだ数字がある最終日。まだ何も取り込んでいなければ null
  sites: SeoSite[];
};

// SNS（Buffer の投稿。docs/01_design/sns_design.md §3）。本物（/api/sns…）とデモ（/api/demo/sns…）は同じ形。
// 数字はどれも、その期間に送った投稿の今の値（投稿ごとに最新の値だけを持つ）。時刻は ISO 形式
export type SnsNetwork = "x" | "threads";
export type SnsNetworkFilter = "all" | SnsNetwork;
// views は表示（X のインプレッションと Threads の閲覧数）。inflow は記事への流入（GA4 のセッション）で、
// 数えられる投稿（UTM あり・GA4 連携あり）が1つも無ければ null
export type SnsTotals = { posts: number; views: number; reactions: number; comments: number; inflow: number | null };
export type SnsDay = SnsTotals & { date: string };
// clicks は X だけ、quotes は Threads だけ（もう片方は null）。url は X・Threads の投稿の URL（デモは null）
export type SnsPost = {
  id: string;
  network: SnsNetwork;
  sent_at: string;
  text: string;
  path: string | null;
  url: string | null;
  views: number;
  reactions: number;
  comments: number;
  reposts: number;
  clicks: number | null;
  quotes: number | null;
  inflow: number | null;
};
export type SnsSite = {
  site_id: number;
  name: string;
  totals: SnsTotals;
  compare_totals: SnsTotals | null;
  daily: SnsDay[];
  compare_daily: SnsDay[] | null;
  posts: SnsPost[]; // 表示の多い順に100件
};
export type Sns = {
  network: SnsNetworkFilter;
  period: Span;
  compare: Span | null;
  data_until: string | null;
  sites: SnsSite[];
};
// 投稿の行を押したときの中身。inflow_daily は投稿の日からの記事への流入（数えられなければ null）。
// sibling は、同じ記事をもう片方の SNS に送った投稿
export type SnsPostItem = {
  site_id: number;
  site_name: string;
  post: SnsPost;
  inflow_daily: { date: string; sessions: number }[] | null;
  sibling: SnsPost | null;
};

// アクセス（Cloudflare のリクエスト。docs/01_design/technical_design.md §6.6）。本物（/api/access…）とデモ（/api/demo/access…）は同じ形。
// 回数は Cloudflare の抜き取りからの推計。時刻は日本時間の ISO 形式
export type AccessPeriod = "last_24_hours" | "last_7_days" | "last_30_days";
export type AccessCompare = "previous_period" | "none";
export type AccessTotals = {
  requests: number;
  verified_bots: number; // Cloudflare が本物と確かめたボット
  status_4xx: number;
  status_5xx: number;
  blocked: number;
  challenged: number; // チャレンジを出した数（通ったかは Free プランでは取れない）
};
export type AccessPoint = AccessTotals & { time: string };
export type AccessSite = {
  site_id: number;
  name: string;
  totals: AccessTotals;
  compare_totals: AccessTotals | null;
  series: AccessPoint[];
  compare_series: AccessPoint[] | null;
};
export type Access = {
  period: Span;
  compare: Span | null;
  bucket: Bucket;
  fetched_at: string | null; // 本物は、いちばん新しく取り込んだ時刻。まだ取り込んでいなければ null
  sites: AccessSite[];
};
// UA ごと。同じ UA でも、ボット判定の有無で別の行。verified はボット判定の種類（英語）、無ければ null
export type AccessAgentRow = {
  key: string;
  name: string;
  user_agent: string;
  verified: string | null;
  requests: number;
  compare_requests: number | null;
  status_403: number;
  status_404: number;
  blocked: number;
  challenged: number;
};
export type AccessPageRow = { path: string; requests: number; status_403: number; status_404: number };
export type AccessSiteDetail = { agents: AccessAgentRow[]; pages: AccessPageRow[] };
export type AccessItemKind = "agent" | "page";
export type ItemPoint = { time: string; requests: number };
export type StatusCount = { status: number; action: "block" | "challenge" | null; count: number }; // 返したステータスの内訳
export type AccessItem = {
  title: string;
  verified: string | null;
  totals: { requests: number; status_4xx: number; blocked: number; challenged: number };
  compare_requests: number | null;
  first_seen: string; // 最初にリクエストのあった区切りの始まり
  last_seen: string; // 最後にリクエストのあった区切りの始まり
  series: ItemPoint[];
  statuses: StatusCount[];
  agents: { key: string; name: string; user_agent: string; verified: string | null; requests: number }[]; // key で UA の中身を聞く
  pages: { path: string; status: number; requests: number }[];
};

// 行 × サイトの表（アクセスのクローラー・GA4 の流入）の、行の1つのサイトの数。全サイトを、サイトの並び順で持つ。
// compare は比べる期間のそのサイトの数（比べない・比べられないときは null）。合計と「前と比べて」は、画面で選んだサイトの数を足して出す
export type SiteCounts<C> = C & { site_id: number; compare: C | null };

// クローラー（UA を Cloudflare Radar のボットの一覧で運営会社にまとめたもの。…/crawlers）。
// key は運営会社の名前、一覧に無いボット（判定はあるが一覧に合わないもの）は "other"
export type CrawlerCounts = {
  requests: number;
  unverified_requests: number; // ボット判定の無い分（会社のボットの UA を名乗るのに判定が無い。偽物の疑い）
  blocked: number;
  challenged: number;
};
export type CrawlerRow = {
  key: string;
  title: string; // 運営会社の名前、または「一覧に無いボット」
  bots: string[];
  sites: SiteCounts<CrawlerCounts>[];
};
export type AccessCrawlers = { crawlers: CrawlerRow[] };
export type CrawlerItem = {
  title: string;
  bots: string[];
  totals: CrawlerCounts;
  compare_requests: number | null;
  bucket: Bucket;
  sites: { site_id: number; name: string; requests: number; series: ItemPoint[]; compare_series: ItemPoint[] | null }[];
  statuses: StatusCount[];
  agents: { name: string; user_agent: string; verified: string | null; requests: number }[];
};

// GA4（docs/01_design/technical_design.md §6.7）。本物（/api/ga4…）とデモ（/api/demo/ga4…）は同じ形。
// 数字は、言語のフィルターと「ランディングページなしを除く」を当てたあとのもの
export type Ga4RowKind = "landing" | "page" | "country" | "event";
// 上位に入らなかった分をまとめた行の key（ランディングページ・閲覧ページの表）
export const OTHER_KEY = "(その他)";
// 言語のフィルター。決まった選び方のほかは、GA4 の言語の名前（English など）で1つの言語を選ぶ
export type Ga4Language = "all" | "japanese" | "not_japanese" | (string & {});
// 推移・カード・流入の表の数。engagement_seconds はエンゲージメント時間（秒）の合計（滞在時間は、セッションで割って出す）
export type Ga4Counts = { page_views: number; sessions: number; engagement_seconds: number };
export type Ga4Point = Ga4Counts & { time: string };
export type Ga4Totals = Ga4Counts & { users: number }; // users は延べ（日ごとの人数の足し算）
export type Ga4Site = {
  site_id: number;
  name: string;
  totals: Ga4Totals;
  // 比べないとき・比べられないとき（本物で、比べる期間の初日より前に取り込んだ数字が無い）は null
  compare_totals: Ga4Totals | null;
  series: Ga4Point[];
  compare_series: Ga4Point[] | null;
};
// 流入の表（チャネル・参照元/メディア × サイト）の1行
export type FlowRow = {
  key: string; // チャネル（Organic Search など）・参照元/メディア（google / organic など）。GA4 の値のまま（英語）
  sites: SiteCounts<Ga4Counts>[];
};
export type Share = { key: string; sessions: number };
export type SiteShares = { site_id: number; device: Share[]; new_vs_returning: Share[] };
export type Ga4 = {
  period: Span;
  compare: Span | null;
  bucket: Bucket;
  data_until: string | null; // 丸1日の数字がある最終日（今日は途中なので昨日まで）。本物で、まだ何も取り込んでいなければ null
  hourly_from: string; // 1時間ごとの数字がある最初の日（期間も比べる期間もこの日から後のときだけ、1時間ごとを選べる）
  languages: string[]; // 1つ選べる言語（期間のセッションの多い順）
  sites: Ga4Site[];
  channels: FlowRow[]; // 全サイトのセッションの多い順
  source_medium: FlowRow[]; // 全サイトのセッションの多い順。サイトごとの上位100件を合わせたもの
  shares: SiteShares[]; // サイトの並び順
};
// 値は、ランディングページ・国はセッション、閲覧ページは PV、イベントは回数。
// page_views・engagement_seconds はランディングページ・国だけ。site_id は「(その他)」の行だけ null
export type Ga4Row = {
  site_id: number | null;
  key: string;
  title: string | null;
  value: number;
  compare_value: number | null; // 比べない・比べられないときは null。比べる期間に無ければ 0
  page_views: number | null;
  engagement_seconds: number | null;
};
export type Ga4Rows = { kind: Ga4RowKind; rows: Ga4Row[] };
// チャネル・参照元/メディアの行を押したときの中身（…/flows/item）
export type FlowKind = "channel" | "source_medium";
export type FlowPoint = { time: string; sessions: number };
export type FlowItem = {
  bucket: Bucket;
  totals: Ga4Counts; // 選んだサイトの合計
  compare_totals: Ga4Counts | null; // 比べないとき・選んだサイトに比べられないサイトがあるときは null
  sites: { site_id: number; name: string; series: FlowPoint[]; compare_series: FlowPoint[] | null }[]; // 選んだサイト
  landing: Ga4Row[]; // そこから入ったランディングページ（選んだサイト。表と同じ形）
};
