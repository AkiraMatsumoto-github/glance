import type { SnsNetwork, SnsPost, SnsTotals } from "@/lib/types";

// SNS の指標の名前と計算（docs/01_design/sns_design.md §3）

// 推移で切り替える指標。X と Threads の両方にあるもの（クリックは X だけ、引用は Threads だけなので、ダイアログだけに出す）。
// リポストは推移とカードに出さない（2026-12-09 利用者の決定。投稿の表とダイアログには出す）
export type SnsMetric = "views" | "reactions" | "comments" | "inflow";

export const METRICS: SnsMetric[] = ["views", "reactions", "comments", "inflow"];

export const METRIC_LABELS: Record<SnsMetric, string> = {
  views: "表示",
  reactions: "いいね",
  comments: "返信",
  inflow: "記事への流入",
};

export const NETWORK_LABELS: Record<SnsNetwork, string> = { x: "X", threads: "Threads" };

// サイト（または日）を足す。記事への流入は、数えられるもの（null でないもの）だけを足し、1つも無ければ null
export function addTotals(list: SnsTotals[]): SnsTotals {
  const counted = list.flatMap((t) => (t.inflow === null ? [] : [t.inflow]));
  return {
    posts: list.reduce((n, t) => n + t.posts, 0),
    views: list.reduce((n, t) => n + t.views, 0),
    reactions: list.reduce((n, t) => n + t.reactions, 0),
    comments: list.reduce((n, t) => n + t.comments, 0),
    inflow: counted.length > 0 ? counted.reduce((n, v) => n + v, 0) : null,
  };
}

// 投稿の本文の1行目（表とダイアログの題）
export function firstLine(post: SnsPost): string {
  return post.text.split("\n")[0];
}
