"use client";

import type { ReactNode } from "react";

import { Checkbox } from "@/components/ui/checkbox";
import { TOTAL_COLOR } from "@/lib/format";
import { cn } from "@/lib/utils";

// 数字のカードの部品（docs/01_design/design_guideline.md §6）。リアルタイム・SEO・アクセス・GA4 の画面で共通に使う

export const CARD = "relative rounded-xl border bg-surface";
// 押せるカードは、ホバーで面を灰色にする
export const CARD_CLICKABLE = `${CARD} cursor-pointer transition-colors hover:bg-hover`;

// 指標名と数字。大きな数字は、幅をそろえない数字のまま出す（design_guideline.md §3）。
// sub には、比べる期間との差などを小さく添える
export function Stat({
  label,
  value,
  size,
  sub,
}: {
  label: string;
  value: ReactNode;
  size: "lg" | "md" | "sm";
  sub?: ReactNode;
}) {
  return (
    <div>
      <div className="text-xs text-ink-3">{label}</div>
      <div
        className={cn(
          "leading-tight text-ink",
          size === "lg" && "text-4xl font-semibold",
          size === "md" && "text-2xl font-semibold",
          size === "sm" && "text-base font-medium",
        )}
      >
        {value}
      </div>
      {sub && <div className="mt-0.5 text-xs text-ink-2">{sub}</div>}
    </div>
  );
}

// 色の付いたチェックボックスと名前。枠と塗りを線の色にする。
// 名前（ラベル）の当たり判定を、疑似要素でカード全体に広げる（カードは relative にする）。
// カード全体をラベルにすると、読み上げの名前が数字まで含んだ長い文になるため、この形にする
export function Toggle({
  name,
  color,
  checked,
  disabled,
  onChange,
  title,
  className,
}: {
  name: string;
  color: string | undefined;
  checked: boolean;
  disabled?: boolean;
  onChange: (checked: boolean) => void;
  title?: string;
  className?: string;
}) {
  return (
    <label
      className={cn(
        "flex min-w-0 items-center gap-2 font-medium",
        // 薄くした数字（opacity）より上に出すため z-10 にする
        !disabled && "cursor-pointer after:absolute after:inset-0 after:z-10 after:rounded-xl after:content-['']",
        className,
      )}
      title={title}
    >
      <Checkbox
        checked={checked}
        disabled={disabled}
        onCheckedChange={onChange}
        style={{ borderColor: color, backgroundColor: checked ? color : undefined, color: "white" }}
      />
      <span className="truncate" title={name}>
        {name}
      </span>
    </label>
  );
}

// サイトのカードの、小さな字の数字の並び（名前と値の2列）
export function MiniStats({ items }: { items: (readonly [label: string, value: ReactNode])[] }) {
  return (
    <dl className="grid grid-cols-[auto_1fr] gap-x-2 gap-y-0.5 text-xs text-ink-3 tabular-nums">
      {items.map(([label, value]) => (
        <div key={label} className="contents">
          <dt>{label}</dt>
          <dd>{value}</dd>
        </div>
      ))}
    </dl>
  );
}

// 数字のカードの並び（SEO・アクセス・GA4。screen_design.md §7・§9・§10）。上に選んだサイトの合計を横いっぱいに、
// その下にサイトごとのカードを並べる。カードのチェックボックスが、出すサイトの選択とグラフの凡例を兼ねる。
// total・site には Stat などの数字を渡す。小さな字は比べる期間との差
export function SummaryCards<S extends { site_id: number; name: string }>({
  sites,
  selected,
  colors,
  onToggle,
  showTotal,
  onToggleTotal,
  siteTitle,
  total,
  site,
}: {
  sites: S[];
  selected: S[];
  colors: Map<number, string>;
  onToggle: (siteId: number, checked: boolean) => void;
  showTotal: boolean;
  onToggleTotal: (checked: boolean) => void;
  siteTitle: string; // サイトのチェックボックスのホバーの説明（選ぶと何に入るか）
  total: ReactNode;
  site: (site: S) => ReactNode;
}) {
  return (
    <div className="space-y-3">
      {/* 合計。チェックボックスはグラフの合計の線 */}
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
        <div className="mt-3 flex flex-wrap items-start gap-x-10 gap-y-3">{total}</div>
      </div>

      <div className="grid grid-cols-2 gap-3 md:grid-cols-3 xl:grid-cols-5">
        {sites.map((s) => {
          const checked = selected.includes(s);
          return (
            <div key={s.site_id} className={cn(CARD_CLICKABLE, "flex min-w-0 flex-col gap-3 p-4")}>
              <Toggle
                name={s.name}
                color={colors.get(s.site_id)}
                checked={checked}
                onChange={(value) => onToggle(s.site_id, value)}
                title={siteTitle}
              />
              {/* 外したサイトは、数字を薄くして「合計などに入っていない」ことを示す */}
              <div className={cn("space-y-3", !checked && "opacity-50")}>{site(s)}</div>
            </div>
          );
        })}
      </div>
    </div>
  );
}
