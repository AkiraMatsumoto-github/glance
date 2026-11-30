"use client";

import { type ReactNode, useState } from "react";

import { Segmented } from "@/components/segmented";
import { Button } from "@/components/ui/button";
import { TableCell } from "@/components/ui/table";
import { formatNumber } from "@/lib/format";
import { formatCountChange, growth } from "@/lib/metrics";
import { NUM, cn } from "@/lib/utils";

// 表で共通に使う部品（アクセス・GA4 の表と、SEO のクエリ・ページの一覧）

// 押すと中身を開く行。行のどこを押しても開く（2026-11-29 利用者の依頼。名前だけのリンクにしない）。
// キーボードと読み上げのために、名前のセルにはボタンを置く。ボタンを押すと、行の onClick に伝わって開く
export const OPEN_ROW = "cursor-pointer hover:bg-hover has-[:focus-visible]:bg-hover";

export function OpenButton({ children }: { children: ReactNode }) {
  return (
    <button type="button" className="max-w-full truncate text-left font-medium outline-none">
      {children}
    </button>
  );
}

// 回数のセル。0 は薄くし、数のあるところに目が行くようにする
export function Count({ value, className }: { value: number; className?: string }) {
  return <TableCell className={cn(NUM, value === 0 && "text-ink-3", className)}>{formatNumber(value)}</TableCell>;
}

// 「前と比べて」のセル（回数の増減率）
export function ChangeCell({ now, before, className }: { now: number; before: number | null; className?: string }) {
  return <TableCell className={cn(NUM, "text-ink-2", className)}>{formatCountChange(now, before) ?? "—"}</TableCell>;
}

// 表の代わりの文（行が無いとき）
export function Empty({ children }: { children: ReactNode }) {
  return <p className="px-4 py-6 text-ink-3">{children}</p>;
}

const LIMIT = 20; // 初めに出す件数。「もっと見る」で API が返した全部（100件まで）

// 上位20件と「もっと見る」
export function useExpand<T>(rows: T[]) {
  const [expanded, setExpanded] = useState(false);
  const more =
    rows.length > LIMIT ? (
      <div className="border-t px-4 py-2">
        <Button variant="ghost" size="sm" onClick={() => setExpanded(!expanded)}>
          {expanded ? `上位${LIMIT}件に戻す` : `もっと見る（${rows.length}件まで）`}
        </Button>
      </div>
    ) : null;
  return { shown: expanded ? rows : rows.slice(0, LIMIT), more };
}

export type Order = "count" | "growth";

// 多い順か、増えた順。増えた順は差の大きい順で、比べる期間に無かったもの（新しい）も、今の数を差として入れる。
// 増えていないものは出さない
export function sortByOrder<T>(rows: T[], order: Order, now: (row: T) => number, before: (row: T) => number | null): T[] {
  if (order === "count") return [...rows].sort((a, b) => now(b) - now(a));
  const gain = (r: T) => growth(now(r), before(r));
  return rows.filter((r) => gain(r) > 0).sort((a, b) => gain(b) - gain(a));
}

export function OrderSwitch({ order, onChange }: { order: Order; onChange: (o: Order) => void }) {
  return (
    <Segmented
      label="並べ方"
      options={[
        { value: "count", label: "多い順" },
        { value: "growth", label: "増えた順" },
      ]}
      value={order}
      onChange={onChange}
    />
  );
}
