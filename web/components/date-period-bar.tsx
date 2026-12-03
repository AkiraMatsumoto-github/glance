"use client";

import type { ReactNode } from "react";

import { CONTROL } from "@/components/page-bar";
import { PeriodBar } from "@/components/period-bar";
import { addDays, countDays, formatPeriod } from "@/lib/format";
import { storedChoice, storedText } from "@/lib/stored";
import type { CompareName, PeriodName, Span } from "@/lib/types";

// 日付で数える画面（SEO・GA4）の固定バー（docs/01_design/screen_design.md §1・§7・§10）。形はアクセスの画面と共通の
// PeriodBar。ここでは、期間の選択肢（画面ごとに渡す。GA4 だけ「今日」「昨日」がある）と、‹ › の間の日付、指定の期間の入力を決める。
// ‹ › は、指定のほかは API の shift（何回前か）で動かし、指定は始まりと終わりの日付をその日数ずつずらす

export type DateFilter<P extends string = PeriodName> = {
  period: P;
  compare: CompareName;
  shift: number; // ‹ › で動かした数（いまの期間から何回前か。0 はいまの期間）
  start: string; // 指定の期間のときだけ使う
  end: string;
};

export const DEFAULT_DATE_FILTER: DateFilter = {
  period: "last_28_days",
  compare: "previous_period",
  shift: 0,
  start: "",
  end: "",
};

// 期間の問い合わせ。指定の期間は、始まりと終わりがそろうまで取らない（null）
export function dateParams(filter: DateFilter<string>): URLSearchParams | null {
  const params = new URLSearchParams({ period: filter.period, compare: filter.compare, shift: String(filter.shift) });
  if (filter.period === "custom") {
    if (!filter.start || !filter.end) return null;
    params.set("start", filter.start);
    params.set("end", filter.end);
  }
  return params;
}

// 7日間・28日間は、データがある最終日（GA4 は前日）までの7日・28日（2026-12-01 利用者の決定）。名前は、スマホで期間の選択の
// 幅を詰めるため短くした（2026-12-03 利用者の決定。初めは「直近7日」、2026-12-01 から「過去7日」と呼んでいた）
export const DATE_PERIODS: { value: PeriodName; label: string }[] = [
  { value: "last_7_days", label: "7日間" },
  { value: "last_28_days", label: "28日間" },
  { value: "this_month", label: "今月" },
  { value: "last_month", label: "先月" },
  { value: "custom", label: "指定" },
];

const COMPARES: { value: CompareName; label: string }[] = [
  { value: "previous_period", label: "前の期間" },
  { value: "previous_year", label: "前年" },
  { value: "none", label: "比べない" },
];

// 保存した期間・比べる（lib/stored.ts）を読む。periods は画面の期間の選択肢、fallback は既定。
// ‹ › で動かした位置は保存しない（usePeriodFilter）
export function readDateFilter<P extends string>(
  stored: Record<string, unknown>,
  periods: { value: P }[],
  fallback: DateFilter<P>,
): DateFilter<P> {
  return {
    period: storedChoice(stored.period, periods.map((p) => p.value), fallback.period),
    compare: storedChoice(stored.compare, COMPARES.map((c) => c.value), fallback.compare),
    shift: 0,
    start: storedText(stored.start, fallback.start),
    end: storedText(stored.end, fallback.end),
  };
}

type ShownData = { period: Span; data_until: string | null }; // いま出している数字の期間と、データがある最終日

export function DatePeriodBar<P extends string>({
  filter,
  periods,
  onChange,
  data,
  loading,
  syncing = false,
  onReload,
  leading,
  filters,
}: {
  filter: DateFilter<P>;
  periods: { value: P; label: string }[];
  onChange: (next: Partial<DateFilter<P>>) => void;
  data: ShownData | null;
  loading: boolean;
  syncing?: boolean; // 画面を開いたときの取り込みが動いているか（デモでは出さない）
  onReload: () => void;
  leading?: ReactNode;
  filters?: ReactNode; // フィルターの中の、画面ごとの絞り込み（GA4 の言語など）
}) {
  const custom = filter.period === "custom";

  function choosePeriod(period: P) {
    // 期間を変えたら、‹ › で動かした位置は戻す。指定に切り替えたときは、いま出している期間を初めの値にする
    onChange(period === "custom" && data ? { period, shift: 0, start: data.period.start, end: data.period.end } : { period, shift: 0 });
  }

  // 指定の期間は、始まりと終わりの日付を、期間の日数ずつずらす
  const filled = Boolean(filter.start && filter.end);
  function moved(step: -1 | 1): { start: string; end: string } {
    const days = countDays(filter.start, filter.end) * step;
    return { start: addDays(filter.start, days), end: addDays(filter.end, days) };
  }

  function shift(step: -1 | 1) {
    onChange(custom ? moved(step) : { shift: filter.shift + step });
  }

  // 指定の期間は、動かした先がデータのある最終日までに収まるときだけ、先へ動かせる
  const canForward = custom ? filled && Boolean(data?.data_until && moved(1).end <= data.data_until) : filter.shift < 0;

  return (
    <PeriodBar
      periods={periods}
      period={filter.period}
      onPeriod={choosePeriod}
      range={
        custom ? (
          <div className="flex items-center gap-1">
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
        ) : (
          data && formatPeriod(data.period.start, data.period.end)
        )
      }
      canBack={!custom || filled}
      canForward={canForward}
      onShift={shift}
      compares={COMPARES}
      compare={filter.compare}
      onCompare={(compare) => onChange({ compare })}
      filters={filters}
      leading={leading}
      syncing={syncing}
      loading={loading}
      onReload={onReload}
    />
  );
}
