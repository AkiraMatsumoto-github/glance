"use client";

import { useState } from "react";

import { Segmented } from "@/components/segmented";
import { COMPARE_OPACITY, DateLineChart, siteRows, siteSeries } from "@/components/date-line-chart";
import { SeriesLegend } from "@/components/series-legend";
import { SelectPrompt } from "@/components/site-selection";
import { Checkbox } from "@/components/ui/checkbox";
import {
  METRIC_LABELS,
  type SeoMetric,
  addTotals,
  formatMetric,
  formatMetricAxis,
  metricValue,
} from "@/lib/seo-metrics";
import type { SeoEngine, SeoSite } from "@/lib/types";

// SEO の画面の「日ごとの推移」（docs/01_design/screen_design.md §7）。選んだサイトと合計の線

export function DailySection({
  engine,
  sites,
  colors,
  showTotal,
  hasCompare,
}: {
  engine: SeoEngine;
  sites: SeoSite[]; // 選んだサイト
  colors: Map<number, string>;
  showTotal: boolean;
  hasCompare: boolean;
}) {
  const [metric, setMetric] = useState<SeoMetric>("clicks");
  // 比べる期間の破線を重ねるか。線が倍になって読みにくくなるので、初めは重ねない
  const [overlayCompare, setOverlayCompare] = useState(false);
  const showCompare = hasCompare && overlayCompare;
  // Bing は日ごとの掲載順位がなく、推移はクリックと表示回数だけ（CTR も出さない）
  const metrics: SeoMetric[] = engine === "bing" ? ["clicks", "impressions"] : ["clicks", "impressions", "ctr", "position"];
  const chartMetric = metrics.includes(metric) ? metric : "clicks";

  const series = siteSeries(sites, colors, showCompare, showTotal);

  return (
    <section className="rounded-xl border bg-surface">
      <div className="border-b px-4 py-3">
        <div className="flex flex-wrap items-center gap-3">
          <h2 className="text-base font-medium">日ごとの推移</h2>
          <Segmented
            label="指標"
            options={metrics.map((m) => ({ value: m, label: METRIC_LABELS[m] }))}
            value={chartMetric}
            onChange={setMetric}
          />
          {/* 比べないときは、重ねるものがないので出さない */}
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
            rows={siteRows(
              sites,
              (s) => s.daily,
              (s) => s.compare_daily,
              (d) => d.date,
              (d) => metricValue(d, chartMetric),
              (days) => metricValue(addTotals(days), chartMetric),
              showCompare,
            )}
            series={series}
            title={METRIC_LABELS[chartMetric]}
            format={(v) => formatMetric(v, chartMetric)}
            axisFormat={(v) => formatMetricAxis(v, chartMetric)}
            // 掲載順位も、数字が小さいほど下に描く（縦軸を逆にしない。2026-11-27 利用者の決定）
            fitToValues={chartMetric === "position"}
          />
        ) : (
          <SelectPrompt />
        )}
      </div>
    </section>
  );
}
