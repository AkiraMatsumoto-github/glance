"use client";

import { MiniStats, Stat, SummaryCards } from "@/components/selectable-card";
import { formatCompact, formatNumber } from "@/lib/format";
import { formatCountChange } from "@/lib/metrics";
import { addTotals } from "@/lib/sns-metrics";
import type { SnsSite, SnsTotals } from "@/lib/types";

// SNS の数字のカード（docs/01_design/sns_design.md §3）。並べ方は共通の SummaryCards。
// 合計は、投稿の数・表示・いいね・返信・記事への流入（リポストは出さない。2026-12-09 利用者の決定）。サイトのカードは表示を大きく出す

// 記事への流入。数えられないとき（UTM が無い・GA4 を連携していない）は「—」
function inflowText(t: SnsTotals): string {
  return t.inflow === null ? "—" : formatNumber(t.inflow);
}

export function SnsCards({
  sites,
  selected,
  colors,
  hasCompare,
  onToggle,
  showTotal,
  onToggleTotal,
}: {
  sites: SnsSite[];
  selected: SnsSite[];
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
      siteTitle="グラフ・投稿の一覧と合計に入れる"
      total={
        <>
          <Stat label="投稿" value={formatNumber(total.posts)} size="lg" sub={formatCountChange(total.posts, before?.posts)} />
          <Stat label="表示" value={formatCompact(total.views)} size="lg" sub={formatCountChange(total.views, before?.views)} />
          <Stat label="いいね" value={formatNumber(total.reactions)} size="lg" sub={formatCountChange(total.reactions, before?.reactions)} />
          <Stat label="返信" value={formatNumber(total.comments)} size="lg" sub={formatCountChange(total.comments, before?.comments)} />
          <Stat
            label="記事への流入"
            value={inflowText(total)}
            size="lg"
            sub={total.inflow === null ? null : formatCountChange(total.inflow, before?.inflow)}
          />
        </>
      }
      site={(site) => (
        <>
          <Stat
            label="表示"
            value={formatCompact(site.totals.views)}
            size="md"
            sub={formatCountChange(site.totals.views, site.compare_totals?.views)}
          />
          <MiniStats
            items={[
              ["投稿", formatNumber(site.totals.posts)],
              ["いいね", formatNumber(site.totals.reactions)],
              ["返信", formatNumber(site.totals.comments)],
              ["流入", inflowText(site.totals)],
            ]}
          />
        </>
      )}
    />
  );
}
