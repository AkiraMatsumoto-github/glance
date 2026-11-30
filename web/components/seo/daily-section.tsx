"use client";

import { useState } from "react";

import { Segmented } from "@/components/segmented";
import { TrendSection } from "@/components/trend-section";
import {
  METRIC_LABELS,
  type SeoMetric,
  addTotals,
  formatMetric,
  formatMetricAxis,
  metricValue,
} from "@/lib/seo-metrics";
import type { SeoEngine, SeoSite } from "@/lib/types";

// SEO の画面の「日ごとの推移」（docs/01_design/screen_design.md §7）。作りは共通の TrendSection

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
  // Bing は日ごとの掲載順位がなく、推移はクリックと表示回数だけ（CTR も出さない）
  const metrics: SeoMetric[] = engine === "bing" ? ["clicks", "impressions"] : ["clicks", "impressions", "ctr", "position"];
  const chartMetric = metrics.includes(metric) ? metric : "clicks";

  return (
    <TrendSection
      title="日ごとの推移"
      controls={
        <Segmented
          label="指標"
          options={metrics.map((m) => ({ value: m, label: METRIC_LABELS[m] }))}
          value={chartMetric}
          onChange={setMetric}
        />
      }
      sites={sites}
      colors={colors}
      showTotal={showTotal}
      hasCompare={hasCompare}
      points={(s) => s.daily}
      comparePoints={(s) => s.compare_daily}
      time={(d) => d.date}
      value={(d) => metricValue(d, chartMetric)}
      total={(days) => metricValue(addTotals(days), chartMetric)}
      chart={{
        title: METRIC_LABELS[chartMetric],
        format: (v) => formatMetric(v, chartMetric),
        axisFormat: (v) => formatMetricAxis(v, chartMetric),
        // 掲載順位も、数字が小さいほど下に描く（縦軸を逆にしない。2026-11-27 利用者の決定）
        fitToValues: chartMetric === "position",
      }}
    />
  );
}
