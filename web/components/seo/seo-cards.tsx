"use client";

import { MiniStats, Stat, SummaryCards } from "@/components/selectable-card";
import { formatCompact, formatNumber } from "@/lib/format";
import { addTotals, ctr, formatChange, formatMetric } from "@/lib/seo-metrics";
import type { SeoEngine, SeoSite, SeoTotals } from "@/lib/types";

// 合計のカードの、クリック・表示回数・CTR（検索・Bing と、Discover のカードで共通）
export function TotalStats({ total, before }: { total: SeoTotals; before: SeoTotals | null }) {
  return (
    <>
      <Stat label="クリック" value={formatNumber(total.clicks)} size="lg" sub={formatChange(total, before, "clicks")} />
      <Stat label="表示回数" value={formatCompact(total.impressions)} size="lg" sub={formatChange(total, before, "impressions")} />
      <Stat label="CTR" value={formatMetric(ctr(total), "ctr")} size="lg" sub={formatChange(total, before, "ctr")} />
    </>
  );
}

// SEO の数字のカード（docs/01_design/screen_design.md §7）。並べ方は共通の SummaryCards
export function SeoCards({
  engine,
  sites,
  selected,
  colors,
  hasCompare,
  onToggle,
  showTotal,
  onToggleTotal,
}: {
  engine: SeoEngine;
  sites: SeoSite[];
  selected: SeoSite[];
  colors: Map<number, string>;
  hasCompare: boolean;
  onToggle: (siteId: number, checked: boolean) => void;
  showTotal: boolean;
  onToggleTotal: (checked: boolean) => void;
}) {
  const total = addTotals(selected.map((s) => s.totals));
  const before = hasCompare ? addTotals(selected.flatMap((s) => s.compare_totals ?? [])) : null;
  return (
    <SummaryCards
      sites={sites}
      selected={selected}
      colors={colors}
      onToggle={onToggle}
      showTotal={showTotal}
      onToggleTotal={onToggleTotal}
      siteTitle="グラフ・クエリ・ページの一覧と合計に入れる"
      total={
        <>
          <TotalStats total={total} before={before} />
          {/* Bing は日ごとの掲載順位が取れないので出さない */}
          {engine === "google" && (
            <Stat
              label="平均掲載順位"
              value={formatMetric(total.position, "position")}
              size="lg"
              sub={formatChange(total, before, "position")}
            />
          )}
        </>
      }
      site={(site) => (
        <>
          <Stat
            label="クリック"
            value={formatNumber(site.totals.clicks)}
            size="md"
            sub={formatChange(site.totals, site.compare_totals, "clicks")}
          />
          <MiniStats
            items={[
              ["表示回数", formatCompact(site.totals.impressions)],
              // Bing は掲載順位の代わりに、インデックス数（期間の最後の日。API の index.indexed。無ければ出さない）
              ...(engine === "google"
                ? [["掲載順位", formatMetric(site.totals.position, "position")] as const]
                : site.index.indexed === null
                  ? []
                  : [["インデックス", formatNumber(site.index.indexed)] as const]),
            ]}
          />
        </>
      )}
    />
  );
}
