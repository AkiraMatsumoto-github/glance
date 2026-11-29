"use client";

import { useState } from "react";

import { Segmented } from "@/components/segmented";
import { COMPARE_OPACITY, DateLineChart, siteRows, siteSeries } from "@/components/date-line-chart";
import { SeriesLegend } from "@/components/series-legend";
import { SelectPrompt } from "@/components/site-selection";
import { Checkbox } from "@/components/ui/checkbox";
import { ACCESS_METRIC_LABELS, type AccessMetric, accessValue, addAccess, bucketFormat } from "@/lib/access-metrics";
import { formatCompact, formatNumber } from "@/lib/format";
import type { Access, AccessSite } from "@/lib/types";

// アクセスの画面の「リクエストの推移」（docs/01_design/screen_design.md §9）。作りは SEO の日ごとの推移と同じで、
// 選んだサイトと合計の線。直近24時間は1時間ごと、7日・30日は1日ごと。比べる期間は、何番目の区切りかでそろえて破線で重ねる

const METRICS: AccessMetric[] = ["requests", "verified_bots", "others", "status_4xx", "status_5xx", "blocked", "challenged"];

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
  // 直近24時間は時（14時）、7日・30日は日付（11/23）の目盛り
  const { tick, slot, unit } = bucketFormat(data.bucket);
  const chartRows = siteRows(
    sites,
    (s) => s.series,
    (s) => s.compare_series,
    (p) => p.time,
    (p) => accessValue(p, metric),
    (points) => accessValue(addAccess(points), metric),
    showCompare,
  );

  const series = siteSeries(sites, colors, showCompare, showTotal);

  return (
    <section className="rounded-xl border bg-surface">
      <div className="border-b px-4 py-3">
        <div className="flex flex-wrap items-center gap-3">
          <h2 className="text-base font-medium">リクエストの推移</h2>
          <span className="text-xs text-ink-3">{unit}</span>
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
            tickFormat={tick}
            headFormat={slot}
          />
        ) : (
          <SelectPrompt />
        )}
      </div>
    </section>
  );
}
