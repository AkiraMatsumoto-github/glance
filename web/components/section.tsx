import type { ReactNode } from "react";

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
    <section className="rounded-xl border bg-surface">
      <div className="flex flex-wrap items-center gap-x-3 gap-y-2 border-b px-4 py-3">
        <h2 className="text-base font-medium">{title}</h2>
        {note && <span className="text-xs text-ink-3">{note}</span>}
        {controls && <div className="ml-auto flex max-w-full flex-wrap gap-2 overflow-x-auto [&_button]:whitespace-nowrap">{controls}</div>}
      </div>
      {children}
    </section>
  );
}
