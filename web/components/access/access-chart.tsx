"use client";

import { useState } from "react";

import { Segmented } from "@/components/segmented";
import { TrendSection } from "@/components/trend-section";
import { ACCESS_METRIC_LABELS, type AccessMetric, accessValue, addAccess } from "@/lib/access-metrics";
import { formatCompact, formatNumber } from "@/lib/format";
import { bucketFormat } from "@/lib/metrics";
import type { Access, AccessSite } from "@/lib/types";

// アクセスの画面の「リクエストの推移」（docs/01_design/screen_design.md §9）。作りは共通の TrendSection。
// 24時間は1時間ごと、7日間・30日間は1日ごと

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
  // 24時間は時（14時）、7日間・30日間は日付（11/23）の目盛り
  const { tick, slot, unit } = bucketFormat(data.bucket);

  return (
    <TrendSection
      title="リクエストの推移"
      note={unit}
      controls={
        // 指標が7つあるので、狭い画面では折り返さずに横にスクロールさせる
        <div className="max-w-full overflow-x-auto [&_button]:whitespace-nowrap">
          <Segmented
            label="指標"
            options={METRICS.map((m) => ({ value: m, label: ACCESS_METRIC_LABELS[m] }))}
            value={metric}
            onChange={setMetric}
          />
        </div>
      }
      sites={sites}
      colors={colors}
      showTotal={showTotal}
      hasCompare={data.compare !== null}
      points={(s) => s.series}
      comparePoints={(s) => s.compare_series}
      time={(p) => p.time}
      value={(p) => accessValue(p, metric)}
      total={(points) => accessValue(addAccess(points), metric)}
      chart={{
        title: metric === "requests" ? "リクエスト" : ACCESS_METRIC_LABELS[metric],
        format: formatNumber,
        axisFormat: formatCompact,
        tickFormat: tick,
        headFormat: slot,
      }}
    />
  );
}
