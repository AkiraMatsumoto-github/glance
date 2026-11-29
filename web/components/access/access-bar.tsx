"use client";

import { BAR_GRID, CONTROL, RefreshArea } from "@/components/page-bar";
import { COMPARES, PERIODS } from "@/lib/access-metrics";
import { formatDateTime, formatTime } from "@/lib/format";
import type { Access, AccessCompare, AccessPeriod } from "@/lib/types";

// アクセスの画面の固定バーの中身（docs/01_design/screen_design.md §1・§9）。期間・比べる・取り込み中・いつ取得したか・「更新」。
// 作りは SEO の固定バーと同じ（PC は「左の操作｜右の更新」の下に実際の期間、スマホは「更新」を2行目の右に回す）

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
