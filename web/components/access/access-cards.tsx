"use client";

import { CARD_CLICKABLE, Stat, Toggle } from "@/components/selectable-card";
import {
  addAccess,
  formatCountChange,
  formatShare,
  formatShareChange,
  shareOf,
} from "@/lib/access-metrics";
import { TOTAL_COLOR, formatNumber } from "@/lib/format";
import type { AccessSite, AccessTotals } from "@/lib/types";
import { cn } from "@/lib/utils";

// アクセスの数字のカード（docs/01_design/screen_design.md §9）。作りは SEO と同じで、上に選んだサイトの合計を横いっぱいに、
// その下にサイトごとのカードを並べる。チェックボックスが、出すサイトの選択とグラフの凡例を兼ねる。小さな字は比べる期間との差。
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
    <div className="space-y-3">
      <div className={CARD_CLICKABLE + " p-5"}>
        <div className="flex flex-wrap items-baseline gap-x-3 gap-y-1">
          <Toggle
            name="合計"
            color={TOTAL_COLOR}
            checked={showTotal}
            onChange={onToggleTotal}
            title="グラフに合計の線を出す"
            className="text-base"
          />
          <span className="text-xs text-ink-3">選んだ {selected.length} サイト</span>
        </div>
        <div className="mt-3 flex flex-wrap items-end gap-x-10 gap-y-3">
          <Stat label="リクエスト" value={formatNumber(total.requests)} size="lg" sub={formatCountChange(total.requests, before?.requests)} />
          <Stat label="ボット判定あり" value={formatShare(now.bots)} size="lg" sub={formatShareChange(now.bots, prev?.bots)} />
          <Stat label="4xx の割合" value={formatShare(now.s4xx)} size="lg" sub={formatShareChange(now.s4xx, prev?.s4xx)} />
          <Stat label="5xx の割合" value={formatShare(now.s5xx)} size="lg" sub={formatShareChange(now.s5xx, prev?.s5xx)} />
          <Stat label="ブロック" value={formatNumber(total.blocked)} size="lg" sub={formatCountChange(total.blocked, before?.blocked)} />
          <Stat
            label="チャレンジ（出した数）"
            value={formatNumber(total.challenged)}
            size="lg"
            sub={formatCountChange(total.challenged, before?.challenged)}
          />
        </div>
      </div>

      <div className="grid grid-cols-2 gap-3 md:grid-cols-3 xl:grid-cols-5">
        {sites.map((site) => {
          const checked = selected.includes(site);
          const s = shares(site.totals);
          return (
            <div key={site.site_id} className={cn(CARD_CLICKABLE, "flex min-w-0 flex-col gap-3 p-4")}>
              <Toggle
                name={site.name}
                color={colors.get(site.site_id)}
                checked={checked}
                onChange={(value) => onToggle(site.site_id, value)}
                title="グラフと合計に入れる"
              />
              {/* 外したサイトは、数字を薄くして「合計などに入っていない」ことを示す */}
              <div className={cn("space-y-3", !checked && "opacity-50")}>
                <Stat
                  label="リクエスト"
                  value={formatNumber(site.totals.requests)}
                  size="md"
                  sub={formatCountChange(site.totals.requests, site.compare_totals?.requests)}
                />
                <dl className="grid grid-cols-[auto_1fr] gap-x-2 gap-y-0.5 text-xs text-ink-3 tabular-nums">
                  <dt>ボット判定あり</dt>
                  <dd>{formatShare(s.bots)}</dd>
                  <dt>4xx</dt>
                  <dd>{formatShare(s.s4xx)}</dd>
                  <dt>ブロック</dt>
                  <dd>{formatNumber(site.totals.blocked)}</dd>
                  <dt>チャレンジ</dt>
                  <dd>{formatNumber(site.totals.challenged)}</dd>
                </dl>
              </div>
            </div>
          );
        })}
      </div>
    </div>
  );
}
