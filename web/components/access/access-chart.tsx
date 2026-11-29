"use client";

import { useState } from "react";

import { Segmented } from "@/components/segmented";
import { COMPARE_OPACITY, type DateRow, DateLineChart, type Series } from "@/components/seo/date-line-chart";
import { SeriesLegend } from "@/components/series-legend";
import { SelectPrompt } from "@/components/site-selection";
import { Checkbox } from "@/components/ui/checkbox";
import { ACCESS_METRIC_LABELS, type AccessMetric, accessValue, addAccess } from "@/lib/access-metrics";
import {
  TOTAL_COLOR,
  TOTAL_KEY,
  formatCompact,
  formatDayTick,
  formatDaySlot,
  formatHourSlot,
  formatHourTick,
  formatNumber,
} from "@/lib/format";
import type { Access, AccessSite } from "@/lib/types";

// アクセスの画面の「リクエストの推移」（docs/01_design/screen_design.md §9）。作りは SEO の日ごとの推移と同じで、
// 選んだサイトと合計の線。直近24時間・7日は1時間ごと、30日は1日ごと。比べる期間は、何番目の区切りかでそろえて破線で重ねる

const METRICS: AccessMetric[] = ["requests", "verified_bots", "others", "status_4xx", "status_5xx", "blocked", "challenged"];
// 区切りがこれより多いと、各値の点で線が読みにくいので点を付けない（7日の1時間ごとは168）
const MAX_DOTS = 60;

function rows(sites: AccessSite[], metric: AccessMetric, withCompare: boolean): DateRow[] {
  const points = sites[0]?.series ?? [];
  return points.map((point, i) => {
    const row: DateRow = { date: point.time, compare_date: withCompare ? sites[0].compare_series?.[i]?.time : null };
    for (const site of sites) {
      row[`s${site.site_id}`] = accessValue(site.series[i], metric);
      const before = site.compare_series?.[i];
      if (withCompare && before) row[`s${site.site_id}_cmp`] = accessValue(before, metric);
    }
    row[TOTAL_KEY] = accessValue(addAccess(sites.map((s) => s.series[i])), metric);
    if (row.compare_date) {
      row[`${TOTAL_KEY}_cmp`] = accessValue(addAccess(sites.flatMap((s) => s.compare_series?.[i] ?? [])), metric);
    }
    return row;
  });
}

export function AccessChart({
  data,
  sites,
  colors,
  showTotal,
}: {
  data: Access;
  sites: AccessSite[]; // 選んだサイト
  colors: Map<number, string>;
  showTotal: boolean;
}) {
  const [metric, setMetric] = useState<AccessMetric>("requests");
  // 比べる期間の破線を重ねるか。線が倍になって読みにくくなるので、初めは重ねない
  const [overlayCompare, setOverlayCompare] = useState(false);
  const hasCompare = data.compare !== null;
  const showCompare = hasCompare && overlayCompare;
  const hourly = data.bucket === "hour";
  const chartRows = rows(sites, metric, showCompare);
  // 直近24時間は時（14時）、7日・30日は日付（11/23）の目盛り（7日に時まで付けると、端の目盛りが切れる）
  const tickFormat = hourly && chartRows.length <= 24 ? formatHourTick : formatDayTick;

  const series: Series[] = [
    ...sites.map((s) => ({
      key: `s${s.site_id}`,
      name: s.name,
      color: colors.get(s.site_id),
      compareKey: showCompare ? `s${s.site_id}_cmp` : undefined,
    })),
    ...(showTotal
      ? [{ key: TOTAL_KEY, name: "合計", color: TOTAL_COLOR, compareKey: showCompare ? `${TOTAL_KEY}_cmp` : undefined, total: true }]
      : []),
  ];

  return (
    <section className="rounded-xl border bg-surface">
      <div className="border-b px-4 py-3">
        <div className="flex flex-wrap items-center gap-3">
          <h2 className="text-base font-medium">リクエストの推移</h2>
          <span className="text-xs text-ink-3">{hourly ? "1時間ごと" : "1日ごと"}</span>
          {/* 指標が7つあるので、狭い画面では折り返さずに横にスクロールさせる */}
          <div className="max-w-full overflow-x-auto [&_button]:whitespace-nowrap">
            <Segmented
              label="指標"
              options={METRICS.map((m) => ({ value: m, label: ACCESS_METRIC_LABELS[m] }))}
              value={metric}
              onChange={setMetric}
            />
          </div>
          {hasCompare && (
            <label className="ml-auto flex cursor-pointer items-center gap-2 text-sm text-ink-2">
              <Checkbox checked={overlayCompare} onCheckedChange={setOverlayCompare} />
              比べる期間を重ねる
            </label>
          )}
        </div>
        {sites.length > 0 && (
          <SeriesLegend sites={sites} colors={colors} showTotal={showTotal}>
            {showCompare && (
              <li className="flex items-center gap-1.5">
                <span className="w-4 border-t-2 border-dashed border-ink-3" style={{ opacity: COMPARE_OPACITY }} aria-hidden />
                比べる期間
              </li>
            )}
          </SeriesLegend>
        )}
      </div>
      <div className="px-2 py-4">
        {sites.length > 0 ? (
          <DateLineChart
            rows={chartRows}
            series={series}
            title={metric === "requests" ? "リクエスト" : ACCESS_METRIC_LABELS[metric]}
            format={formatNumber}
            axisFormat={formatCompact}
            tickFormat={tickFormat}
            headFormat={hourly ? formatHourSlot : formatDaySlot}
            dots={chartRows.length <= MAX_DOTS}
          />
        ) : (
          <SelectPrompt />
        )}
      </div>
    </section>
  );
}
