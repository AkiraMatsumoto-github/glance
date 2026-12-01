"use client";

import { useState } from "react";

import { Section } from "@/components/section";
import { Segmented } from "@/components/segmented";
import { SiteMatrix } from "@/components/site-matrix";
import { selectedSum } from "@/components/site-selection";
import { GA4_METRICS, type Ga4Metric, addCounts, formatMetricDiff, formatMetricValue, metricValue } from "@/lib/ga4-metrics";
import { changeValue } from "@/lib/metrics";
import type { FlowRow } from "@/lib/types";

// GA4 の流入の表（docs/01_design/screen_design.md §10）。チャネルと参照元/メディアで使う。
// 行がチャネル・参照元/メディア、列が各サイトと合計（作りはアクセスのクローラーの表と共通の SiteMatrix）。
// 指標は PV・セッション・滞在時間（セッションあたり）（2026-11-30 利用者の決定）。
// 名前は GA4 のまま（英語）。「前と比べて」は、数は差（+111）、滞在時間は秒の差（2026-12-01 から。初めは数は増減率）。見出しを押すと並べ替え（初めは選んだ指標の
// 合計の多い順）、多いときは上位20件と「もっと見る」（どちらも SiteMatrix）。
// 列・合計・「前と比べて」・並び順は、上のカードで選んだサイトだけで出す（2026-11-30 利用者の依頼。
// 選んだサイトに比べられないサイトがあれば、「前と比べて」は「—」）。
// 行を押すと、中身のダイアログ（flow-dialog.tsx）を開く

export function FlowTable({
  title,
  rows,
  sites,
  hasCompare,
  colors,
  onOpen,
}: {
  title: string; // 表の題と、名前の列の見出し（チャネル・参照元/メディア）
  rows: FlowRow[];
  sites: { site_id: number; name: string }[]; // 上のカードで選んだサイト（サイトの並び順）。列・合計・「前と比べて」に入れる
  hasCompare: boolean;
  colors: Map<number, string>;
  onOpen: (key: string) => void; // 行を押すと中身（サイトごとの推移とランディングページ）を開く
}) {
  const [metric, setMetric] = useState<Ga4Metric>("page_views");
  // 合計と「前と比べて」は、選んだサイトの数を足す（初めは全サイトの合計で、カードの選択と連動していなかった）
  const picked = rows
    .map((row) => ({ row, ...selectedSum(row.sites, sites, addCounts) }))
    // 選んだサイトにセッションの無い行は出さない
    .filter(({ total }) => total.sessions > 0);
  return (
    <Section title={title} controls={<Segmented label="指標" options={GA4_METRICS} value={metric} onChange={setMetric} />}>
      <SiteMatrix
        head={title}
        sites={sites}
        colors={colors}
        rows={picked}
        rowKey={({ row }) => row.key}
        label={({ row }) => ({ name: row.key })}
        value={({ row }, siteId) => {
          const site = row.sites.find((s) => s.site_id === siteId);
          return site ? metricValue(site, metric) : null;
        }}
        total={({ total }) => metricValue(total, metric)}
        format={(v) => formatMetricValue(v, metric)}
        change={
          hasCompare
            ? {
                text: ({ total, before }) => formatMetricDiff(total, before, metric),
                value: ({ total, before }) => changeValue(metricValue(total, metric), before === null ? null : metricValue(before, metric)),
              }
            : null
        }
        empty="この期間のセッションはありません。"
        onOpen={({ row }) => onOpen(row.key)}
      />
    </Section>
  );
}
