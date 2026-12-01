import {
  formatDaySlot,
  formatDayTick,
  formatHourSlot,
  formatHourTick,
  formatNumber,
  formatPercent,
  formatSigned,
} from "@/lib/format";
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

// 「前と比べて」の列で並べるときの値。数の差で並べる（2026-12-01 利用者の決定。増減率で並べると、1→3 のような小さな行が
// 上に来て、大きく動いた行が埋もれるため）。比べる期間に無かったもの（新しい。before が 0）は、今の数がそのまま差。
// 比べないとき・比べられないとき・数が無いとき（null）は null（どちらの向きでも最後）
export function changeValue(now: number | null, before: number | null | undefined): number | null {
  return now === null || before === null || before === undefined ? null : now - before;
}

// 表の「前と比べて」の書き方（数の差。+111・-3・±0）。並べる値（changeValue）をそのまま出す（2026-12-01 利用者の決定。
// 初めは増減率を出していて、差で並べると見た目と順番がずれた）。前の期間に無かった行も、今の数を「+509」のように出す。
// 値が無ければ null（画面は「—」）。カードの数字は、今までどおり増減率（formatCountChange）
export function formatChangeValue(diff: number | null): string | null {
  if (diff === null) return null;
  if (diff === 0) return "±0";
  return `${diff > 0 ? "+" : "-"}${formatNumber(Math.abs(diff))}`;
}

// 区切りの書き方。目盛りは「14時」「11/23」、区切りは「11月29日（土）14時」「11月23日（日）」
export function bucketFormat(bucket: Bucket) {
  return bucket === "hour"
    ? { tick: formatHourTick, slot: formatHourSlot, unit: "1時間ごと" }
    : { tick: formatDayTick, slot: formatDaySlot, unit: "1日ごと" };
}
