import type { AccessCompare, AccessPeriod, AccessTotals } from "@/lib/types";

// アクセスの画面の指標の計算と書き方（docs/01_design/screen_design.md §9）

// 期間の名前は、スマホで期間の選択の幅を詰めるため短くした（2026-12-03 利用者の決定。初めは「直近24時間」など）
export const PERIODS: { value: AccessPeriod; label: string }[] = [
  { value: "last_24_hours", label: "24時間" },
  { value: "last_7_days", label: "7日間" },
  { value: "last_30_days", label: "30日間" },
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

// ボット判定。Cloudflare が、名乗っているとおりの本物のボットだと確かめたときの種類（verifiedBotCategory）。
// 判定の無いもの（人、登録されていない道具、名乗りだけの偽物）は「—」。知らない種類は英語のまま出す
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
