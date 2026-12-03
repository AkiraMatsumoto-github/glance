"use client";

import { PeriodBar } from "@/components/period-bar";
import { COMPARES, PERIODS } from "@/lib/access-metrics";
import { formatPeriod, jstDate } from "@/lib/format";
import { storedChoice } from "@/lib/stored";
import type { Access, AccessCompare, AccessPeriod, Span } from "@/lib/types";

// アクセスの画面の固定バーの中身（docs/01_design/screen_design.md §1・§9）。形は SEO・GA4 と共通の PeriodBar。
// ‹ › は、API の shift（何回前か）で、期間の長さずつ動かす

export type AccessFilter = {
  period: AccessPeriod;
  compare: AccessCompare;
  shift: number; // ‹ › で動かした数（今で終わる期間から何回前か。0 は今で終わる期間）
};
export const DEFAULT_ACCESS_FILTER: AccessFilter = { period: "last_24_hours", compare: "previous_period", shift: 0 };

// 保存した条件を読む（lib/stored.ts。画面を移っても、読み込み直しても、前の条件で開く。2026-12-01 利用者の決定）。
// ‹ › で動かした位置は保存しない（usePeriodFilter）
export function readAccessFilter(stored: Record<string, unknown>): AccessFilter {
  return {
    period: storedChoice(stored.period, PERIODS.map((p) => p.value), DEFAULT_ACCESS_FILTER.period),
    compare: storedChoice(stored.compare, COMPARES.map((c) => c.value), DEFAULT_ACCESS_FILTER.compare),
    shift: 0,
  };
}

export function accessQuery(filter: AccessFilter): string {
  return new URLSearchParams({ period: filter.period, compare: filter.compare, shift: String(filter.shift) }).toString();
}

// 期間の日付（時刻は出さない）。終わりはその時刻の直前までなので、1ミリ秒前の日
function formatSpan(span: Span): string {
  return formatPeriod(jstDate(span.start), jstDate(new Date(Date.parse(span.end) - 1).toISOString()));
}

export function AccessBar({
  filter,
  onChange,
  data,
  loading,
  syncing = false,
  onReload,
}: {
  filter: AccessFilter;
  onChange: (next: Partial<AccessFilter>) => void;
  data: Access | null;
  loading: boolean;
  syncing?: boolean; // Cloudflare の取り込みが動いているか（デモでは出さない）
  onReload: () => void;
}) {
  return (
    <PeriodBar
      periods={PERIODS}
      period={filter.period}
      // 期間を変えたら、‹ › で動かした位置は戻す
      onPeriod={(period) => onChange({ period, shift: 0 })}
      range={data && formatSpan(data.period)}
      canBack
      canForward={filter.shift < 0}
      onShift={(step) => onChange({ shift: filter.shift + step })}
      compares={COMPARES}
      compare={filter.compare}
      onCompare={(compare) => onChange({ compare })}
      syncing={syncing}
      loading={loading}
      onReload={onReload}
    />
  );
}
