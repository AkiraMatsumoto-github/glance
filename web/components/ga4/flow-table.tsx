"use client";

import { useState } from "react";

import { Section } from "@/components/section";
import { Segmented } from "@/components/segmented";
import { SiteMatrix } from "@/components/site-matrix";
import { SelectPrompt, selectedCounts } from "@/components/site-selection";
import { useExpand } from "@/components/table-parts";
import { GA4_METRICS, type Ga4Metric, addCounts, formatMetricChange, formatMetricValue, metricValue } from "@/lib/ga4-metrics";
import type { FlowRow } from "@/lib/types";

// GA4 の流入の表（docs/01_design/screen_design.md §10）。チャネルと参照元/メディアで使う。
// 行がチャネル・参照元/メディア、列が各サイトと合計（作りはアクセスのクローラーの表と共通の SiteMatrix）。
// 指標は PV・セッション・滞在時間（セッションあたり）（2026-11-30 利用者の決定）。
// 名前は GA4 のまま（英語）。「前と比べて」は、数は増減率、滞在時間は秒の差。多いときは上位20件と「もっと見る」。
// 列・合計・「前と比べて」・並び順は、上のカードで選んだサイトだけで出す（2026-11-30 利用者の依頼）。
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
    .map((row) => {
      const mine = selectedCounts(row.sites, sites);
      return { row, total: addCounts(mine), before: hasCompare ? addCounts(mine.flatMap((s) => s.compare ?? [])) : null };
    })
    // 選んだサイトにセッションの無い行は出さない
    .filter(({ total }) => total.sessions > 0)
    // 選んだ指標の合計の多い順（同じなら API の並び）
    .sort((a, b) => (metricValue(b.total, metric) ?? 0) - (metricValue(a.total, metric) ?? 0));
  const { shown, more } = useExpand(picked);
  return (
    <Section title={title} controls={<Segmented label="指標" options={GA4_METRICS} value={metric} onChange={setMetric} />}>
      {sites.length === 0 ? (
        <SelectPrompt />
      ) : (
        <>
          <SiteMatrix
            head={title}
            sites={sites}
            colors={colors}
            rows={shown}
            rowKey={({ row }) => row.key}
            label={({ row }) => ({ name: row.key })}
            value={({ row }, siteId) => {
              const site = row.sites.find((s) => s.site_id === siteId);
              return site ? metricValue(site, metric) : null;
            }}
            total={({ total }) => metricValue(total, metric)}
            format={(v) => formatMetricValue(v, metric)}
            change={hasCompare ? ({ total, before }) => formatMetricChange(total, before, metric) : null}
            empty="この期間のセッションはありません。"
            onOpen={({ row }) => onOpen(row.key)}
          />
          {more}
        </>
      )}
    </Section>
  );
}
