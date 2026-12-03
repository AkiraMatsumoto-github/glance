"use client";

import { useState } from "react";

import { Segmented } from "@/components/segmented";
import { TrendSection } from "@/components/trend-section";
import { formatDate } from "@/lib/format";
import {
  GA4_METRICS,
  type Ga4Metric,
  addCounts,
  formatMetricAxis,
  formatMetricValue,
  metricValue,
  trendTick,
} from "@/lib/ga4-metrics";
import { bucketFormat } from "@/lib/metrics";
import type { Bucket, Ga4, Ga4Site } from "@/lib/types";

// GA4 の画面の「推移」（docs/01_design/screen_design.md §10）。作りは共通の TrendSection。
// [日ごと｜1時間ごと] と指標。1時間ごとは、期間も比べる期間も、1時間ごとの数字がある日（hourly_from）から後のときだけ選べる

export function Ga4Trend({
  data,
  sites,
  colors,
  showTotal,
  bucket,
  onBucket,
}: {
  data: Ga4;
  sites: Ga4Site[]; // 選んだサイト
  colors: Map<number, string>;
  showTotal: boolean;
  bucket: Bucket;
  onBucket: (bucket: Bucket) => void;
}) {
  const [metric, setMetric] = useState<Ga4Metric>("page_views");
  // 目盛りは、1時間ごとでも日付（何日にもまたがるので、時だけでは何日かわからない。1日の中だけ（今日・昨日）は時刻）。
  // ホバーのカードは区切りの書き方
  const { slot } = bucketFormat(data.bucket);
  const hourly = data.period.start >= data.hourly_from && (data.compare === null || data.compare.start >= data.hourly_from);
  const label = GA4_METRICS.find((m) => m.value === metric)?.label ?? "";

  return (
    <TrendSection
      title="推移"
      controls={
        <div className="flex max-w-full flex-wrap gap-2 overflow-x-auto [&_button]:whitespace-nowrap">
          <Segmented
            label="区切り"
            options={[
              { value: "day", label: "日ごと" },
              {
                value: "hour",
                label: "1時間ごと",
                // 選んでいる間は押せるままにする（期間を変えて選べなくなったときは、理由がお知らせに出る）
                disabled: !hourly && bucket !== "hour",
                title: hourly ? undefined : `1時間ごとは、比べる期間も含めて${formatDate(data.hourly_from)}から後のときだけ選べます`,
              },
            ]}
            value={bucket}
            onChange={onBucket}
          />
          <Segmented label="指標" options={GA4_METRICS} value={metric} onChange={setMetric} />
        </div>
      }
      sites={sites}
      colors={colors}
      showTotal={showTotal}
      hasCompare={data.compare !== null}
      points={(s) => s.series}
      comparePoints={(s) => s.compare_series}
      time={(p) => p.time}
      value={(p) => metricValue(p, metric)}
      total={(points) => metricValue(addCounts(points), metric)}
      chart={{
        title: label,
        format: (v) => formatMetricValue(v, metric),
        axisFormat: (v) => formatMetricAxis(v, metric),
        tickFormat: trendTick(data.bucket, data.sites[0]?.series.map((p) => p.time) ?? []),
        headFormat: slot,
      }}
    />
  );
}
