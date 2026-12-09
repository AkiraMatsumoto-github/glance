import type { ReactNode } from "react";

// 節（表・グラフ）の面（docs/01_design/design_guideline.md §4）。PC は枠と角の丸みのある白い面。スマホは画面の端から端まで
// 広げ、上下の線だけで区切る（2026-12-09 利用者の決定。初めはスマホでも左右に余白（16px）と枠を取っていて、その分（34px）
// 表とグラフが狭く、表を横にスクロールする量が多かった）。左右は、中身（page-bar.tsx の PageBody）のスマホの左右の余白を打ち消す。
// 数字のカード（selectable-card.tsx）は、選ぶための部品なので、スマホでもカードのまま
export const PANEL = "rounded-xl border bg-surface max-sm:-mx-4 max-sm:rounded-none max-sm:border-x-0";

// 画面の節の枠（題・説明・右の操作と、中身）。表の節で共通に使う
export function Section({
  title,
  note,
  controls,
  children,
}: {
  title: string;
  note?: string;
  controls?: ReactNode;
  children: ReactNode;
}) {
  return (
    <section className={PANEL}>
      <div className="flex flex-wrap items-center gap-x-3 gap-y-2 border-b px-4 py-3">
        <h2 className="text-base font-medium">{title}</h2>
        {note && <span className="text-xs text-ink-3">{note}</span>}
        {controls && <div className="ml-auto flex max-w-full flex-wrap gap-2 overflow-x-auto [&_button]:whitespace-nowrap">{controls}</div>}
      </div>
      {children}
    </section>
  );
}
