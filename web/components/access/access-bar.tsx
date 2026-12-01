"use client";

import { BAR_GRID, LabeledSelect, RefreshArea } from "@/components/page-bar";
import { COMPARES, PERIODS } from "@/lib/access-metrics";
import { formatDateTime, formatTime } from "@/lib/format";
import { storedChoice } from "@/lib/stored";
import type { Access, AccessCompare, AccessPeriod } from "@/lib/types";

// アクセスの画面の固定バーの中身（docs/01_design/screen_design.md §1・§9）。期間・比べる・取り込み中・いつ取得したか・「更新」。
// 作りは SEO の固定バーと同じ（PC は「左の操作｜右の更新」の下に実際の期間、スマホは「更新」を2行目の右に回す）

export type AccessFilter = { period: AccessPeriod; compare: AccessCompare };
export const DEFAULT_ACCESS_FILTER: AccessFilter = { period: "last_24_hours", compare: "previous_period" };

// 保存した条件を読む（lib/stored.ts。画面を移っても、読み込み直しても、前の条件で開く。2026-12-01 利用者の決定）
export function readAccessFilter(stored: Record<string, unknown>): AccessFilter {
  return {
    period: storedChoice(stored.period, PERIODS.map((p) => p.value), DEFAULT_ACCESS_FILTER.period),
    compare: storedChoice(stored.compare, COMPARES.map((c) => c.value), DEFAULT_ACCESS_FILTER.compare),
  };
}

export function accessQuery(filter: AccessFilter): string {
  return new URLSearchParams(filter).toString();
}

function formatSpan(span: { start: string; end: string }): string {
  return `${formatDateTime(span.start)}〜${formatDateTime(span.end)}`;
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
  const fetched = data?.fetched_at ? `${formatTime(data.fetched_at)} に取得` : null;
  return (
    <div className={BAR_GRID}>
      <div className="flex flex-wrap items-center gap-x-3 gap-y-2 [grid-area:controls] sm:gap-x-5">
        <LabeledSelect label="期間" value={filter.period} options={PERIODS} onChange={(period) => onChange({ period })} />
        <LabeledSelect label="比べる" value={filter.compare} options={COMPARES} onChange={(compare) => onChange({ compare })} />
      </div>
      {/* いつ取得したか（本物は、いちばん新しく取り込んだ時刻）は「更新」の隣に置く（リアルタイムと同じ） */}
      <RefreshArea syncing={syncing} info={fetched} loading={loading} onReload={onReload} />
      {data && (
        <p className="text-xs text-ink-3 [grid-area:range]">
          {formatSpan(data.period)}
          {data.compare && ` を ${formatSpan(data.compare)} と比べる`}
          {fetched && <span className="sm:hidden">（{fetched}）</span>}
        </p>
      )}
    </div>
  );
}
