import { formatDaySlot, formatDayTick, formatHourSlot, formatHourTick, formatPercent, formatSigned } from "@/lib/format";
import type { AccessBucket, AccessCompare, AccessPeriod, AccessTotals } from "@/lib/types";

// アクセスの画面の指標の計算と書き方（docs/01_design/screen_design.md §9）

export const PERIODS: { value: AccessPeriod; label: string }[] = [
  { value: "last_24_hours", label: "直近24時間" },
  { value: "last_7_days", label: "直近7日" },
  { value: "last_30_days", label: "直近30日" },
];

export const COMPARES: { value: AccessCompare; label: string }[] = [
  { value: "previous_period", label: "前の期間" },
  { value: "none", label: "比べない" },
];

// グラフで切り替える指標。「ボット」は Cloudflare が本物と確かめたボット（ボット判定のあるもの）、「判定なし」はそれ以外（人と、判定の無いボット）
export type AccessMetric = "requests" | "verified_bots" | "others" | "status_4xx" | "status_5xx" | "blocked" | "challenged";

export const ACCESS_METRIC_LABELS: Record<AccessMetric, string> = {
  requests: "すべて",
  verified_bots: "ボット",
  others: "判定なし",
  status_4xx: "4xx",
  status_5xx: "5xx",
  blocked: "ブロック",
  challenged: "チャレンジ",
};

export function accessValue(t: AccessTotals, metric: AccessMetric): number {
  return metric === "others" ? t.requests - t.verified_bots : t[metric];
}

export function addAccess(list: AccessTotals[]): AccessTotals {
  const total: AccessTotals = { requests: 0, verified_bots: 0, status_4xx: 0, status_5xx: 0, blocked: 0, challenged: 0 };
  for (const t of list) {
    for (const key of Object.keys(total) as (keyof AccessTotals)[]) total[key] += t[key];
  }
  return total;
}

// リクエストに占める割合。リクエストが無ければ null
export function shareOf(part: number, whole: number): number | null {
  return whole ? part / whole : null;
}

export function formatShare(value: number | null): string {
  return value === null ? "—" : formatPercent(value);
}

// 回数の、比べる期間との差（増減率）。比べないときは null。比べる期間に無かったものは「新しい」
export function formatCountChange(now: number, before: number | null | undefined): string | null {
  if (before === null || before === undefined) return null;
  if (before === 0) return now > 0 ? "新しい" : "±0%";
  return formatSigned(((now - before) / before) * 100, 0, "%");
}

// 割合の、比べる期間との差（pt）
export function formatShareChange(now: number | null, before: number | null | undefined): string | null {
  if (before === undefined) return null;
  if (now === null || before === null) return "—";
  return formatSigned((now - before) * 100, 1, "pt");
}

// 増えた順に並べるときの差。比べる期間に無かったものは、今の数をそのまま差にする
export function growth(now: number, before: number | null): number {
  return now - (before ?? now);
}

// ボット判定。Cloudflare が、名乗っているとおりの本物のボットだと確かめたときの種類（verifiedBotCategory）。
// 判定の無いもの（人、登録されていない道具、名乗りだけの偽物）は「—」。知らない種類は英語のまま出す
// 区切りの書き方。目盛りは「14時」「11/23」、区切りは「11月29日（土）14時」「11月23日（日）」
export function bucketFormat(bucket: AccessBucket) {
  return bucket === "hour"
    ? { tick: formatHourTick, slot: formatHourSlot, unit: "1時間ごと" }
    : { tick: formatDayTick, slot: formatDaySlot, unit: "1日ごと" };
}

// Cloudflare がしたこと（ブロック・チャレンジ）の言葉
export const ACTIONS: Record<"block" | "challenge", string> = { block: "ブロック", challenge: "チャレンジ" };

const VERIFIED_LABELS: Record<string, string> = {
  "Search Engine Crawler": "検索エンジン",
  "Search Engine Optimization": "SEO ツール",
  "AI Crawler": "AI のクローラー",
  "AI Search": "AI 検索",
  "AI Assistant": "AI アシスタント",
  "Page Preview": "リンクのプレビュー",
  "Monitoring & Analytics": "監視・分析",
  "Advertising & Marketing": "広告",
  "Feed Fetcher": "フィードの取得",
  "Academic Research": "研究",
  Accessibility: "アクセシビリティ",
  Archiver: "アーカイブ",
  Security: "セキュリティ",
  Other: "その他",
};

export function verifiedLabel(category: string | null): string {
  if (category === null) return "—";
  return VERIFIED_LABELS[category] ?? category;
}
