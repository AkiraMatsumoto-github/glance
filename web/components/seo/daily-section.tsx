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
import type { SeoSite } from "@/lib/types";

// SEO の画面の「日ごとの推移」（docs/01_design/screen_design.md §7）。検索（Bing）と Discover で使う。作りは共通の TrendSection

export function DailySection({
  title,
  metrics,
  sites,
  colors,
  showTotal,
  hasCompare,
}: {
  title: string;
  metrics: SeoMetric[]; // 切り替える指標（初めは先頭のもの）
  sites: Pick<SeoSite, "site_id" | "name" | "daily" | "compare_daily">[]; // 選んだサイト
  colors: Map<number, string>;
  showTotal: boolean;
  hasCompare: boolean;
}) {
  const [metric, setMetric] = useState<SeoMetric>(metrics[0]);
  // Google から Bing に切り替えて、選んでいた指標が無くなったら先頭のものにする
  const chartMetric = metrics.includes(metric) ? metric : metrics[0];

  return (
    <TrendSection
      title={title}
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
        format: (v) => formatMetric(v, chartMetric),
        axisFormat: (v) => formatMetricAxis(v, chartMetric),
        // 掲載順位も、数字が小さいほど下に描く（縦軸を逆にしない。2026-11-27 利用者の決定）
        fitToValues: chartMetric === "position",
      }}
    />
  );
}
