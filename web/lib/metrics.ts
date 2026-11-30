import { formatDaySlot, formatDayTick, formatHourSlot, formatHourTick, formatPercent, formatSigned } from "@/lib/format";
import type { Bucket } from "@/lib/types";

// 画面をまたいで使う、比べる期間との差・割合・区切りの書き方（アクセス・GA4）

// 全体に占める割合（リクエストに占めるボットの割合など）。全体が 0 なら null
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
  return formatDiff(now === null ? null : now * 100, before == null ? before : before * 100, 1, "pt");
}

// 割り算で出す指標（割合・PV/セッション・滞在時間）の、比べる期間との差（+0.5pt・+0.05・+5秒）。
// 比べないとき（before が undefined）は null。どちらかが割れないとき（null）は「—」
export function formatDiff(now: number | null, before: number | null | undefined, digits: number, unit: string): string | null {
  if (before === undefined) return null;
  if (now === null || before === null) return "—";
  return formatSigned(now - before, digits, unit);
}

// 増えた順に並べるときの差。比べる期間に無かったものは、今の数をそのまま差にする
export function growth(now: number, before: number | null): number {
  return now - (before ?? now);
}

// 区切りの書き方。目盛りは「14時」「11/23」、区切りは「11月29日（土）14時」「11月23日（日）」
export function bucketFormat(bucket: Bucket) {
  return bucket === "hour"
    ? { tick: formatHourTick, slot: formatHourSlot, unit: "1時間ごと" }
    : { tick: formatDayTick, slot: formatDaySlot, unit: "1日ごと" };
}
