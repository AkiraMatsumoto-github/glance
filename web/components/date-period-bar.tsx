"use client";

import type { ReactNode } from "react";

import { BAR_GRID, CONTROL, LabeledSelect, RefreshArea } from "@/components/page-bar";
import { countDays, formatDate, formatRange } from "@/lib/format";
import type { CompareName, PeriodName, Span } from "@/lib/types";

// 日付で数える画面（SEO・GA4）の固定バー（docs/01_design/screen_design.md §1・§7・§10）。期間・比べる・「更新」と、
// 画面ごとの操作（SEO の Google/Bing は左端の leading、GA4 の言語などは期間の後ろの trailing）。
// PC は「左の操作｜右の更新」の下に実際の期間。スマホは操作で1行を使い、「更新」は2行目の右に回す（バーを低く保つ）

export type DateFilter = {
  period: PeriodName;
  compare: CompareName;
  start: string; // 指定の期間のときだけ使う
  end: string;
};

export const DEFAULT_DATE_FILTER: DateFilter = { period: "last_28_days", compare: "previous_period", start: "", end: "" };

// 期間の問い合わせ。指定の期間は、始まりと終わりがそろうまで取らない（null）
export function dateParams(filter: DateFilter): URLSearchParams | null {
  const params = new URLSearchParams({ period: filter.period, compare: filter.compare });
  if (filter.period === "custom") {
    if (!filter.start || !filter.end) return null;
    params.set("start", filter.start);
    params.set("end", filter.end);
  }
  return params;
}

const PERIODS: { value: PeriodName; label: string }[] = [
  { value: "last_7_days", label: "直近7日" },
  { value: "last_28_days", label: "直近28日" },
  { value: "this_month", label: "今月" },
  { value: "last_month", label: "先月" },
  { value: "custom", label: "指定" },
];

const COMPARES: { value: CompareName; label: string }[] = [
  { value: "previous_period", label: "前の期間" },
  { value: "previous_year", label: "前年" },
  { value: "none", label: "比べない" },
];

export function DatePeriodBar({
  filter,
  onChange,
  data,
  loading,
  syncing = false,
  onReload,
  leading,
  trailing,
}: {
  filter: DateFilter;
  onChange: (next: Partial<DateFilter>) => void;
  data: { period: Span; compare: Span | null; data_until: string | null } | null; // いま出している数字
  loading: boolean;
  syncing?: boolean; // 画面を開いたときの取り込みが動いているか（デモでは出さない）
  onReload: () => void;
  leading?: ReactNode;
  trailing?: ReactNode;
}) {
  function choosePeriod(period: PeriodName) {
    // 指定に切り替えたときは、いま出している期間を初めの値にする
    onChange(period === "custom" && data ? { period, start: data.period.start, end: data.period.end } : { period });
  }

  const dataUntil = data?.data_until ? `${formatDate(data.data_until)}までのデータ` : null;

  return (
    <div className={BAR_GRID}>
      <div className="flex flex-wrap items-center gap-x-3 gap-y-2 [grid-area:controls] sm:gap-x-5">
        {leading}
        <LabeledSelect label="期間" value={filter.period} options={PERIODS} onChange={choosePeriod} />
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
