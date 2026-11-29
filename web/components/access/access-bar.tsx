"use client";

import { Button } from "@/components/ui/button";
import { COMPARES, PERIODS } from "@/lib/access-metrics";
import { formatDateTime, formatTime } from "@/lib/format";
import type { Access, AccessCompare, AccessPeriod } from "@/lib/types";

// アクセスの画面の固定バーの中身（docs/01_design/screen_design.md §1・§9）。期間・比べる・いつ取得したか・「更新」。
// 作りは SEO の固定バーと同じ（PC は「左の操作｜右の更新」の下に実際の期間、スマホは「更新」を2行目の右に回す）

const CONTROL = "h-8 rounded-md border border-input bg-surface px-2 text-sm";

export type AccessFilter = { period: AccessPeriod; compare: AccessCompare };
export const DEFAULT_ACCESS_FILTER: AccessFilter = { period: "last_24_hours", compare: "previous_period" };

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
  onReload,
}: {
  filter: AccessFilter;
  onChange: (next: Partial<AccessFilter>) => void;
  data: Access | null;
  loading: boolean;
  onReload: () => void;
}) {
  const fetched = data ? `${formatTime(data.fetched_at)} に取得` : null;
  return (
    <div className="grid grid-cols-[minmax(0,1fr)_auto] items-center gap-x-3 gap-y-1.5 [grid-template-areas:'controls_controls'_'range_refresh'] sm:[grid-template-areas:'controls_refresh'_'range_range']">
      <div className="flex flex-wrap items-center gap-x-3 gap-y-2 [grid-area:controls] sm:gap-x-5">
        <label className="flex items-center gap-2 text-ink-2">
          {/* スマホでは1行に収めるため、名前は読み上げだけにする */}
          <span className="max-sm:sr-only">期間</span>
          <select
            className={CONTROL}
            value={filter.period}
            onChange={(e) => onChange({ period: e.target.value as AccessPeriod })}
          >
            {PERIODS.map((p) => (
              <option key={p.value} value={p.value}>
                {p.label}
              </option>
            ))}
          </select>
        </label>
        <label className="flex items-center gap-2 text-ink-2">
          <span className="max-sm:sr-only">比べる</span>
          <select
            className={CONTROL}
            value={filter.compare}
            onChange={(e) => onChange({ compare: e.target.value as AccessCompare })}
          >
            {COMPARES.map((c) => (
              <option key={c.value} value={c.value}>
                {c.label}
              </option>
            ))}
          </select>
        </label>
      </div>
      {/* いつ取得したかは「更新」の隣に置く（リアルタイムと同じ。本物は、開いたときにその場で Cloudflare に聞く） */}
      <div className="flex items-center gap-3 justify-self-end [grid-area:refresh]">
        {fetched && <span className="text-ink-3 max-sm:hidden">{fetched}</span>}
        <Button onClick={onReload} disabled={loading}>
          {loading ? "取得中…" : "更新"}
        </Button>
      </div>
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
