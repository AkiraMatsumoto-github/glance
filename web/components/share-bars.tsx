"use client";

import { useState } from "react";

import { PANEL } from "@/components/section";
import { formatNumber } from "@/lib/format";

// 内訳の帯グラフ（100% の積み上げ）。サイトごとに1本並べ、区分の割合を比べる（design_guideline.md §5）。
// リアルタイム（デバイス・国の UU）と GA4（参照元/メディア・デバイス・新規/リピーターのセッション）で使う。
// 割合は、区分の数を足した数に対する割合。
// 区分の色は墨色の濃淡で、サイトの色とは混ぜない。濃い2段は白い文字、薄い2段は墨色の文字
const SHADES = [
  { fill: "var(--share-1)", text: "#ffffff" },
  { fill: "var(--share-2)", text: "#ffffff" },
  { fill: "var(--share-3)", text: "var(--ink)" },
  { fill: "var(--share-4)", text: "var(--ink)" },
];
const LABEL_MIN_SHARE = 0.12; // これより細い区分には、帯の中に割合を書かない（凡例とホバーのカードで読む）

export type Category = { key: string; label: string };
export type ShareRow = { key: string; value: number };
type Site = { site_id: number; name: string };

const OTHER: Category = { key: "other", label: "その他" };

// デバイスの区分（リアルタイム・GA4 で同じ。GA4 の deviceCategory の値）。smart tv などは「その他」
export const DEVICES: Category[] = [
  { key: "mobile", label: "スマホ" },
  { key: "desktop", label: "PC" },
  { key: "tablet", label: "タブレット" },
  OTHER,
];

export function deviceOf(key: string): string {
  return DEVICES.some((d) => d.key === key) ? key : OTHER.key;
}

// 選んだサイトを合わせて多い順に top 個の区分と、残りの「その他」（リアルタイムの国）。どのサイトの帯も同じ区分・同じ濃さにする
export function topCategories<S>(sites: S[], rowsOf: (site: S) => ShareRow[], top: number, label: (key: string) => string) {
  const totals = new Map<string, number>();
  for (const site of sites) {
    for (const row of rowsOf(site)) totals.set(row.key, (totals.get(row.key) ?? 0) + row.value);
  }
  const keys = [...totals.entries()]
    .sort((a, b) => b[1] - a[1])
    .slice(0, top)
    .map(([key]) => key);
  return {
    categories: [...keys.map((key) => ({ key, label: label(key) })), OTHER],
    categoryOf: (key: string) => (keys.includes(key) ? key : OTHER.key),
  };
}

function percent(share: number): string {
  return `${Math.round(share * 100)}%`;
}

type Hover = {
  site: string;
  category: string;
  shade: string;
  value: number;
  share: number;
  x: number; // 帯の並びの左上からの位置（px）
  y: number;
  flip: boolean; // 右端に近いときは、カーソルの左に出す
};

// ホバーで出すカード。折れ線グラフのカードと同じ見た目にする（design_guideline.md §5）
function HoverCard({ hover, unit }: { hover: Hover; unit: string }) {
  return (
    <div
      className="pointer-events-none absolute z-20 min-w-44 rounded-xl border bg-surface px-3 py-2.5 text-xs leading-normal shadow-pop"
      style={{
        left: hover.x,
        top: hover.y,
        transform: `translate(${hover.flip ? "calc(-100% - 12px)" : "12px"}, 12px)`,
      }}
    >
      <div className="mb-2 flex items-center gap-1.5 font-medium text-ink">
        <span className="size-2.5 shrink-0 rounded-[3px]" style={{ backgroundColor: hover.shade }} />
        {hover.category}
        <span className="font-normal text-ink-3">（{hover.site}）</span>
      </div>
      <dl className="grid grid-cols-[auto_1fr] gap-x-4">
        <dt className="text-ink-2">{unit}</dt>
        <dd className="text-right font-medium text-ink tabular-nums">
          {formatNumber(hover.value)}
          <span className="ml-1 font-normal text-ink-3">（{percent(hover.share)}）</span>
        </dd>
      </dl>
    </div>
  );
}

export function ShareBars<S extends Site>({
  title,
  note,
  unit,
  empty,
  sites,
  colors,
  categories,
  categoryOf,
  rowsOf,
}: {
  title: string;
  note?: string;
  unit: string; // 数の名前（ホバーのカード。UU・セッション）
  empty: string; // 数の無いサイトの帯の代わりの文
  sites: S[];
  colors: Map<number, string>;
  // 区分の並び（4つまで。最後は「その他」など）。帯もこの順に左から並べる
  categories: Category[];
  // API の行の key を、どの区分に入れるか
  categoryOf: (key: string) => string;
  rowsOf: (site: S) => ShareRow[];
}) {
  const [hover, setHover] = useState<Hover | null>(null);

  return (
    <section className={PANEL}>
      <div className="border-b px-4 py-3">
        <h2 className="text-base font-medium">{title}</h2>
        <ul className="mt-1.5 flex flex-wrap gap-x-4 gap-y-1 text-xs text-ink-2">
          {categories.map((category, i) => (
            <li key={category.key} className="flex items-center gap-1.5">
              <span className="size-2.5 shrink-0 rounded-[3px]" style={{ backgroundColor: SHADES[i].fill }} />
              {category.label}
            </li>
          ))}
        </ul>
      </div>
      <ul className="relative space-y-3 px-4 py-4" onMouseLeave={() => setHover(null)}>
        {sites.map((site) => {
          const values = new Map<string, number>();
          for (const row of rowsOf(site)) {
            const key = categoryOf(row.key);
            values.set(key, (values.get(key) ?? 0) + row.value);
          }
          const total = [...values.values()].reduce((a, b) => a + b, 0);
          // 読み上げでは、帯全体を「区分 割合」の並びとして読む
          const description = categories
            .filter((c) => (values.get(c.key) ?? 0) > 0)
            .map((c) => `${c.label} ${percent((values.get(c.key) ?? 0) / total)}`)
            .join("、");
          return (
            <li key={site.site_id} className="flex items-center gap-3">
              <span className="flex w-32 shrink-0 items-center gap-2 truncate sm:w-40">
                <span className="size-2.5 shrink-0 rounded-full" style={{ backgroundColor: colors.get(site.site_id) }} />
                <span className="truncate" title={site.name}>
                  {site.name}
                </span>
              </span>
              {total === 0 ? (
                <span className="text-ink-3">{empty}</span>
              ) : (
                // 区分の間に 2px のすき間を空け、細い区分でも区切りがわかるようにする
                <div
                  className="flex h-6 min-w-0 flex-1 gap-0.5"
                  role="img"
                  aria-label={`${site.name}の${title}: ${description}`}
                >
                  {categories.map((category, i) => {
                    const value = values.get(category.key) ?? 0;
                    if (value === 0) return null;
                    const share = value / total;
                    return (
                      <div
                        key={category.key}
                        className="flex items-center overflow-hidden px-1.5 text-xs leading-none tabular-nums first:rounded-l-[4px] last:rounded-r-[4px]"
                        style={{ flexGrow: value, flexBasis: 0, backgroundColor: SHADES[i].fill, color: SHADES[i].text }}
                        onMouseMove={(event) => {
                          const list = event.currentTarget.closest("ul");
                          if (!list) return;
                          const rect = list.getBoundingClientRect();
                          const x = event.clientX - rect.left;
                          setHover({
                            site: site.name,
                            category: category.label,
                            shade: SHADES[i].fill,
                            value,
                            share,
                            x,
                            y: event.clientY - rect.top,
                            flip: x > rect.width - 220,
                          });
                        }}
                      >
                        {share >= LABEL_MIN_SHARE && percent(share)}
                      </div>
                    );
                  })}
                </div>
              )}
            </li>
          );
        })}
        {hover && <HoverCard hover={hover} unit={unit} />}
      </ul>
      {note && <p className="border-t px-4 py-2.5 text-xs leading-normal text-ink-3">{note}</p>}
    </section>
  );
}
