import { formatCompact, formatDayTick, formatDuration, formatHourTick, formatNumber } from "@/lib/format";
import { changeValue, formatChangeValue, formatCountChange, formatDiff } from "@/lib/metrics";
import type { Bucket, Ga4Counts, Ga4Language, Ga4Totals } from "@/lib/types";

// GA4 の画面の指標の計算と書き方（docs/01_design/screen_design.md §10）

// 推移・流入の表で切り替える指標（2026-11-30 利用者の決定。カードと同じく PV・セッション・滞在時間）。
// 滞在時間はセッションあたり、ほかは数
export type Ga4Metric = "page_views" | "sessions" | "engagement_time";

export const GA4_METRICS: { value: Ga4Metric; label: string }[] = [
  { value: "page_views", label: "PV" },
  { value: "sessions", label: "セッション" },
  { value: "engagement_time", label: "滞在時間" },
];

export function addCounts(list: Ga4Counts[]): Ga4Counts {
  const sum = (key: keyof Ga4Counts) => list.reduce((n, t) => n + t[key], 0);
  return { page_views: sum("page_views"), sessions: sum("sessions"), engagement_seconds: sum("engagement_seconds") };
}

export function addTotals(list: Ga4Totals[]): Ga4Totals {
  return { ...addCounts(list), users: list.reduce((n, t) => n + t.users, 0) };
}

// セッションあたりの数（PV/セッション・滞在時間）。セッションが無ければ null
function perSession(value: number, sessions: number): number | null {
  return sessions ? value / sessions : null;
}

export function pagesPerSession(t: { page_views: number; sessions: number }): number | null {
  return perSession(t.page_views, t.sessions);
}

// 滞在時間（秒）。GA4 のエンゲージメント時間を、セッションで割ったもの
export function secondsPerSession(t: { engagement_seconds: number; sessions: number }): number | null {
  return perSession(t.engagement_seconds, t.sessions);
}

const PAGES_DIGITS = 2; // PV/セッションの小数の桁

export function formatPagesPerSession(value: number | null): string {
  return value === null ? "—" : value.toFixed(PAGES_DIGITS);
}

export function formatPagesChange(now: number | null, before: number | null | undefined): string | null {
  return formatDiff(now, before, PAGES_DIGITS, "");
}

export function formatSeconds(value: number | null): string {
  return value === null ? "—" : formatDuration(value);
}

// 滞在時間の差（+5秒）
export function formatSecondsChange(now: number | null, before: number | null | undefined): string | null {
  return formatDiff(now, before, 0, "秒");
}

export function metricValue(c: Ga4Counts, metric: Ga4Metric): number | null {
  return metric === "engagement_time" ? secondsPerSession(c) : c[metric];
}

export function formatMetricValue(value: number, metric: Ga4Metric): string {
  return metric === "engagement_time" ? formatDuration(value) : formatNumber(value);
}

// 縦軸の目盛り
export function formatMetricAxis(value: number, metric: Ga4Metric): string {
  return metric === "engagement_time" ? formatDuration(value) : formatCompact(value);
}

// 推移の目盛り（推移とチャネルの中身で共通）。1時間ごとでも、何日にもまたがるときは日付（時だけでは何日かわからない）。
// 1日の中だけ（今日・昨日）は時刻
export function trendTick(bucket: Bucket, times: string[]): (iso: string) => string {
  const days = new Set(times.map(formatDayTick)).size;
  return bucket === "hour" && days <= 1 ? formatHourTick : formatDayTick;
}

// 表の「前と比べて」（流入の表）。数は差（+111）、滞在時間は秒の差（+5秒）。並べる値（changeValue）と同じ順になる。
// 比べないとき・比べられないときは null
export function formatMetricDiff(now: Ga4Counts, before: Ga4Counts | null, metric: Ga4Metric): string | null {
  if (before === null) return null;
  if (metric === "engagement_time") return formatSecondsChange(secondsPerSession(now), secondsPerSession(before));
  return formatChangeValue(changeValue(now[metric], before[metric]));
}

// カードの「前と比べて」。数は増減率、滞在時間は秒の差。比べないときは null
export function formatMetricChange(now: Ga4Counts, before: Ga4Counts | null, metric: Ga4Metric): string | null {
  if (before === null) return null;
  if (metric === "engagement_time") return formatSecondsChange(secondsPerSession(now), secondsPerSession(before));
  return formatCountChange(now[metric], before[metric]);
}

// 言語のフィルター。決まった選び方のあとに、期間に来た言語を GA4 の名前のまま並べる（日本語は「日本語」と同じなので除く）
const JAPANESE = "Japanese";
export const LANGUAGE_CHOICES: { value: Ga4Language; label: string }[] = [
  { value: "japanese", label: "日本語" },
  { value: "not_japanese", label: "日本語以外" },
  { value: "all", label: "すべて" },
];

export function languageOptions(languages: string[]): { value: Ga4Language; label: string }[] {
  return [...LANGUAGE_CHOICES, ...languages.filter((l) => l !== JAPANESE).map((l) => ({ value: l, label: l }))];
}
