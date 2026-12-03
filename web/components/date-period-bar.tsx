"use client";

import type { ReactNode } from "react";

import { BAR_GRID, CONTROL, LabeledSelect, RefreshArea } from "@/components/page-bar";
import { countDays, formatDate, formatRange, formatTime } from "@/lib/format";
import { storedChoice, storedText } from "@/lib/stored";
import type { CompareName, PeriodName, Span } from "@/lib/types";

// 日付で数える画面（SEO・GA4）の固定バー（docs/01_design/screen_design.md §1・§7・§10）。期間・比べる・「更新」と、
// 画面ごとの操作（SEO の Google/Bing は左端の leading、GA4 の言語などは期間の後ろの trailing）。
// 期間の選択肢は画面ごとに渡す（GA4 だけ「今日」「昨日」がある）。
// PC は「左の操作｜右の更新」の下に実際の期間。スマホは操作で1行を使い、「更新」は2行目の右に回す（バーを低く保つ）

export type DateFilter<P extends string = PeriodName> = {
  period: P;
  compare: CompareName;
  start: string; // 指定の期間のときだけ使う
  end: string;
};

export const DEFAULT_DATE_FILTER: DateFilter = { period: "last_28_days", compare: "previous_period", start: "", end: "" };

// 期間の問い合わせ。指定の期間は、始まりと終わりがそろうまで取らない（null）
export function dateParams(filter: DateFilter<string>): URLSearchParams | null {
  const params = new URLSearchParams({ period: filter.period, compare: filter.compare });
  if (filter.period === "custom") {
    if (!filter.start || !filter.end) return null;
    params.set("start", filter.start);
    params.set("end", filter.end);
  }
  return params;
}

// 過去7日・過去28日は、データがある最終日（GA4 は前日）までの7日・28日（2026-12-01 利用者の決定。初めは「直近」と呼んでいた）
export const DATE_PERIODS: { value: PeriodName; label: string }[] = [
  { value: "last_7_days", label: "過去7日" },
  { value: "last_28_days", label: "過去28日" },
  { value: "this_month", label: "今月" },
  { value: "last_month", label: "先月" },
  { value: "custom", label: "指定" },
];

const COMPARES: { value: CompareName; label: string }[] = [
  { value: "previous_period", label: "前の期間" },
  { value: "previous_year", label: "前年" },
  { value: "none", label: "比べない" },
];

// 保存した期間・比べる（lib/stored.ts）を読む。periods は画面の期間の選択肢、fallback は既定
export function readDateFilter<P extends string>(
  stored: Record<string, unknown>,
  periods: { value: P }[],
  fallback: DateFilter<P>,
): DateFilter<P> {
  return {
    period: storedChoice(stored.period, periods.map((p) => p.value), fallback.period),
    compare: storedChoice(stored.compare, COMPARES.map((c) => c.value), fallback.compare),
    start: storedText(stored.start, fallback.start),
    end: storedText(stored.end, fallback.end),
  };
}

// いつのデータか。今日（途中）を含む期間は今日の数字を取り込んだ時刻、そうでなければいつまでのデータか
type ShownData = { period: Span; compare: Span | null; data_until: string | null; fetched_at?: string | null };

function dataLabel(data: ShownData | null): string | null {
  if (!data?.data_until) return null;
  if (data.period.end > data.data_until && data.fetched_at) return `${formatTime(data.fetched_at)} に取り込んだデータ`;
  return `${formatDate(data.data_until)}までのデータ`;
}

export function DatePeriodBar<P extends string>({
  filter,
  periods,
  onChange,
  data,
  loading,
  syncing = false,
  onReload,
  leading,
  trailing,
}: {
  filter: DateFilter<P>;
  periods: { value: P; label: string }[];
  onChange: (next: Partial<DateFilter<P>>) => void;
  data: ShownData | null; // いま出している数字
  loading: boolean;
  syncing?: boolean; // 画面を開いたときの取り込みが動いているか（デモでは出さない）
  onReload: () => void;
  leading?: ReactNode;
  trailing?: ReactNode;
}) {
  function choosePeriod(period: P) {
    // 指定に切り替えたときは、いま出している期間を初めの値にする
    onChange(period === "custom" && data ? { period, start: data.period.start, end: data.period.end } : { period });
  }

  const dataUntil = dataLabel(data);

  return (
    <div className={BAR_GRID}>
      <div className="flex flex-wrap items-center gap-x-3 gap-y-2 [grid-area:controls] sm:gap-x-5">
        {leading}
        <LabeledSelect label="期間" value={filter.period} options={periods} onChange={choosePeriod} />
        {filter.period === "custom" && (
          <div className="flex items-center gap-2">
            <input
              type="date"
              aria-label="期間の始まり"
              className={CONTROL}
              value={filter.start}
              max={data?.data_until ?? undefined}
              onChange={(e) => onChange({ start: e.target.value })}
            />
            〜
            <input
              type="date"
              aria-label="期間の終わり"
              className={CONTROL}
              value={filter.end}
              max={data?.data_until ?? undefined}
              onChange={(e) => onChange({ end: e.target.value })}
            />
          </div>
        )}
        <LabeledSelect label="比べる" value={filter.compare} options={COMPARES} onChange={(compare) => onChange({ compare })} />
        {trailing}
      </div>
      {/* いつまでのデータかは「更新」の隣に置く（リアルタイムの「◯ に取得」と同じ位置） */}
      <RefreshArea syncing={syncing} info={dataUntil} loading={loading} onReload={onReload} />
      {data && (
        <p className="text-xs text-ink-3 [grid-area:range]">
          {formatRange(data.period.start, data.period.end)}（{countDays(data.period.start, data.period.end)}日間）
          {data.compare && `を ${formatRange(data.compare.start, data.compare.end)} と比べる`}
          {/* スマホでは、いつまでのデータかをこの行に回す */}
          {dataUntil && <span className="sm:hidden">（{dataUntil}）</span>}
        </p>
      )}
    </div>
  );
}
