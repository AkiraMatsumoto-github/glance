"use client";

import { type Category, DEVICES, ShareBars, deviceOf } from "@/components/share-bars";
import type { Ga4, Ga4Site, Share, SiteShares } from "@/lib/types";

// GA4 のサイトごとの内訳（docs/01_design/screen_design.md §10）。デバイス・新規/リピーターを、
// サイトごとの割合の帯で並べる（リアルタイムの画面の帯と同じ部品。2026-11-30 利用者の依頼）。
// 参照元/メディアは区分が多く、帯の濃淡では見分けられないので、チャネルと同じ表にする（2026-11-30 利用者の決定）

const UNIT = "セッション";
const EMPTY = "この期間のセッションはありません";

const VISITORS: Category[] = [
  { key: "new", label: "新規" },
  { key: "returning", label: "リピーター" },
  { key: "other", label: "不明" }, // (not set)
];

function sessions(rows: Share[]) {
  return rows.map((r) => ({ key: r.key, value: r.sessions }));
}

export function ShareSection({ data, sites, colors }: { data: Ga4; sites: Ga4Site[]; colors: Map<number, string> }) {
  const shares = new Map<number, SiteShares>(data.shares.map((s) => [s.site_id, s]));
  const rowsOf = (pick: (s: SiteShares) => Share[]) => (site: Ga4Site) => {
    const s = shares.get(site.site_id);
    return s ? sessions(pick(s)) : [];
  };
  return (
    <div className="space-y-5">
      <ShareBars
        title="デバイス（セッションの割合）"
        unit={UNIT}
        empty={EMPTY}
        sites={sites}
        colors={colors}
        categories={DEVICES}
        categoryOf={deviceOf}
        rowsOf={rowsOf((s) => s.device)}
      />
      <ShareBars
        title="新規/リピーター（セッションの割合）"
        unit={UNIT}
        empty={EMPTY}
        sites={sites}
        colors={colors}
        categories={VISITORS}
        categoryOf={(key) => (key === "new" || key === "returning" ? key : "other")}
        rowsOf={rowsOf((s) => s.new_vs_returning)}
      />
    </div>
  );
}
