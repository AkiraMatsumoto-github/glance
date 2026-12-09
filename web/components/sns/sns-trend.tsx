"use client";

import { useState } from "react";

import { Segmented } from "@/components/segmented";
import { TrendSection } from "@/components/trend-section";
import { formatCompact, formatNumber } from "@/lib/format";
import { METRICS, METRIC_LABELS, type SnsMetric, addTotals } from "@/lib/sns-metrics";
import type { SnsSite } from "@/lib/types";

// SNS の画面の推移（docs/01_design/sns_design.md §3）。投稿日ごとに、その日に送った投稿の数字を足す。作りは共通の TrendSection
export function SnsTrend({
  sites,
  colors,
  showTotal,
  hasCompare,
}: {
  sites: SnsSite[]; // 選んだサイト
  colors: Map<number, string>;
  showTotal: boolean;
  hasCompare: boolean;
}) {
  const [metric, setMetric] = useState<SnsMetric>("views");
  return (
    <TrendSection
      title="推移"
      note="投稿日ごと"
      controls={
        <Segmented label="指標" options={METRICS.map((m) => ({ value: m, label: METRIC_LABELS[m] }))} value={metric} onChange={setMetric} />
      }
      sites={sites}
      colors={colors}
      showTotal={showTotal}
      hasCompare={hasCompare}
      points={(s) => s.daily}
      comparePoints={(s) => s.compare_daily}
      time={(d) => d.date}
      value={(d) => d[metric]}
      total={(days) => addTotals(days)[metric]}
      chart={{ format: formatNumber, axisFormat: formatCompact }}
    />
  );
}
