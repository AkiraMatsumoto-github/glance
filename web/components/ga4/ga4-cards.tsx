"use client";

import { MiniStats, Stat, SummaryCards } from "@/components/selectable-card";
import { addBefore } from "@/components/site-selection";
import { formatCompact, formatNumber } from "@/lib/format";
import {
  addTotals,
  formatPagesChange,
  formatPagesPerSession,
  formatSeconds,
  formatSecondsChange,
  pagesPerSession,
  secondsPerSession,
} from "@/lib/ga4-metrics";
import { formatCountChange } from "@/lib/metrics";
import type { Ga4Site } from "@/lib/types";

// GA4 の数字のカード（docs/01_design/screen_design.md §10）。並べ方は共通の SummaryCards。
// PV・セッション・PV/セッション・UU（延べ。日ごとの人数の足し算）・滞在時間（セッションあたりのエンゲージメント時間）の順
// （2026-11-30 利用者の決定）。合計の「前と比べて」は、選んだどのサイトも比べられるときだけ出す
export function Ga4Cards({
  sites,
  selected,
  colors,
  hasCompare,
  onToggle,
  showTotal,
  onToggleTotal,
}: {
  sites: Ga4Site[];
  selected: Ga4Site[];
  colors: Map<number, string>;
  hasCompare: boolean;
  onToggle: (siteId: number, checked: boolean) => void;
  showTotal: boolean;
  onToggleTotal: (checked: boolean) => void;
}) {
  const total = addTotals(selected.map((s) => s.totals));
  const before = hasCompare ? addBefore(selected.map((s) => s.compare_totals), addTotals) : null;
  const pages = pagesPerSession(total);
  const seconds = secondsPerSession(total);
  return (
    <SummaryCards
      sites={sites}
      selected={selected}
      colors={colors}
      onToggle={onToggle}
      showTotal={showTotal}
      onToggleTotal={onToggleTotal}
      siteTitle="グラフと合計に入れる"
      total={
        <>
          <Stat label="PV" value={formatCompact(total.page_views)} size="lg" sub={formatCountChange(total.page_views, before?.page_views)} />
          <Stat label="セッション" value={formatNumber(total.sessions)} size="lg" sub={formatCountChange(total.sessions, before?.sessions)} />
          <Stat
            label="PV/セッション"
            value={formatPagesPerSession(pages)}
            size="lg"
            sub={formatPagesChange(pages, before ? pagesPerSession(before) : undefined)}
          />
          <Stat label="UU（延べ）" value={formatCompact(total.users)} size="lg" sub={formatCountChange(total.users, before?.users)} />
          <Stat
            label="滞在時間（平均）"
            value={formatSeconds(seconds)}
            size="lg"
            sub={formatSecondsChange(seconds, before ? secondsPerSession(before) : undefined)}
          />
        </>
      }
      site={(site) => (
        <>
          <Stat
            label="PV"
            value={formatNumber(site.totals.page_views)}
            size="md"
            sub={formatCountChange(site.totals.page_views, site.compare_totals?.page_views)}
          />
          <MiniStats
            items={[
              ["セッション", formatNumber(site.totals.sessions)],
              ["PV/セッション", formatPagesPerSession(pagesPerSession(site.totals))],
              ["UU", formatCompact(site.totals.users)],
              ["滞在時間", formatSeconds(secondsPerSession(site.totals))],
            ]}
          />
        </>
      )}
    />
  );
}
