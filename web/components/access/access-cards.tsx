"use client";

import { MiniStats, Stat, SummaryCards } from "@/components/selectable-card";
import { addAccess } from "@/lib/access-metrics";
import { formatNumber } from "@/lib/format";
import { formatCountChange, formatShare, formatShareChange, shareOf } from "@/lib/metrics";
import type { AccessSite, AccessTotals } from "@/lib/types";

// アクセスの数字のカード（docs/01_design/screen_design.md §9）。並べ方は共通の SummaryCards。
// 怪しいかどうかの印は付けない（判断は人がする。2026-11-29 利用者の決定）

function shares(t: AccessTotals) {
  return {
    bots: shareOf(t.verified_bots, t.requests),
    s4xx: shareOf(t.status_4xx, t.requests),
    s5xx: shareOf(t.status_5xx, t.requests),
  };
}

export function AccessCards({
  sites,
  selected,
  colors,
  hasCompare,
  onToggle,
  showTotal,
  onToggleTotal,
}: {
  sites: AccessSite[];
  selected: AccessSite[];
  colors: Map<number, string>;
  hasCompare: boolean;
  onToggle: (siteId: number, checked: boolean) => void;
  showTotal: boolean;
  onToggleTotal: (checked: boolean) => void;
}) {
  const total = addAccess(selected.map((s) => s.totals));
  const before = hasCompare ? addAccess(selected.flatMap((s) => s.compare_totals ?? [])) : null;
  const now = shares(total);
  const prev = before ? shares(before) : undefined;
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
          <Stat label="リクエスト" value={formatNumber(total.requests)} size="lg" sub={formatCountChange(total.requests, before?.requests)} />
          <Stat label="ボット" value={formatShare(now.bots)} size="lg" sub={formatShareChange(now.bots, prev?.bots)} />
          <Stat label="4xx" value={formatShare(now.s4xx)} size="lg" sub={formatShareChange(now.s4xx, prev?.s4xx)} />
          <Stat label="5xx" value={formatShare(now.s5xx)} size="lg" sub={formatShareChange(now.s5xx, prev?.s5xx)} />
          <Stat label="ブロック" value={formatNumber(total.blocked)} size="lg" sub={formatCountChange(total.blocked, before?.blocked)} />
          <Stat
            label="チャレンジ"
            value={formatNumber(total.challenged)}
            size="lg"
            sub={formatCountChange(total.challenged, before?.challenged)}
          />
        </>
      }
      site={(site) => {
        const s = shares(site.totals);
        return (
          <>
            <Stat
              label="リクエスト"
              value={formatNumber(site.totals.requests)}
              size="md"
              sub={formatCountChange(site.totals.requests, site.compare_totals?.requests)}
            />
            <MiniStats
              items={[
                ["ボット", formatShare(s.bots)],
                ["4xx", formatShare(s.s4xx)],
                ["ブロック", formatNumber(site.totals.blocked)],
                ["チャレンジ", formatNumber(site.totals.challenged)],
              ]}
            />
          </>
        );
      }}
    />
  );
}
