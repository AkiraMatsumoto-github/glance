"use client";

import { useState } from "react";

import { Section } from "@/components/section";
import { Segmented } from "@/components/segmented";
import { SiteMatrix } from "@/components/site-matrix";
import { useExpand } from "@/components/table-parts";
import { GA4_METRICS, type Ga4Metric, formatMetricChange, formatMetricValue, metricValue } from "@/lib/ga4-metrics";
import type { FlowRow, Ga4 } from "@/lib/types";

// GA4 の流入の表（docs/01_design/screen_design.md §10）。チャネルと参照元/メディアで使う。
// 行がチャネル・参照元/メディア、列が各サイトと合計（作りはアクセスのクローラーの表と共通の SiteMatrix）。
// 指標は PV・セッション・滞在時間（セッションあたり）（2026-11-30 利用者の決定）。
// 名前は GA4 のまま（英語）。「前と比べて」は、数は増減率、滞在時間は秒の差。多いときは上位20件と「もっと見る」。
// 行を押すと、中身のダイアログ（flow-dialog.tsx）を開く

export function FlowTable({
  title,
  rows,
  data,
  colors,
  onOpen,
}: {
  title: string; // 表の題と、名前の列の見出し（チャネル・参照元/メディア）
  rows: FlowRow[];
  data: Ga4;
  colors: Map<number, string>;
  onOpen: (key: string) => void; // 行を押すと中身（サイトごとの推移とランディングページ）を開く
}) {
  const [metric, setMetric] = useState<Ga4Metric>("page_views");
  // 選んだ指標の合計の多い順（同じなら API の並び）
  const sorted = [...rows].sort((a, b) => (metricValue(b.totals, metric) ?? 0) - (metricValue(a.totals, metric) ?? 0));
  const { shown, more } = useExpand(sorted);
  return (
    <Section title={title} controls={<Segmented label="指標" options={GA4_METRICS} value={metric} onChange={setMetric} />}>
      <SiteMatrix
        head={title}
        sites={data.sites}
        colors={colors}
        rows={shown}
        rowKey={(row) => row.key}
        label={(row) => ({ name: row.key })}
        value={(row, siteId) => {
          const site = row.sites.find((s) => s.site_id === siteId);
          return site ? metricValue(site, metric) : null;
        }}
        total={(row) => metricValue(row.totals, metric)}
        format={(v) => formatMetricValue(v, metric)}
        change={data.compare ? (row) => formatMetricChange(row.totals, row.compare_totals, metric) : null}
        empty="この期間のセッションはありません。"
        onOpen={(row) => onOpen(row.key)}
      />
      {more}
    </Section>
  );
}
