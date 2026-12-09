"use client";

import { ArrowDown, ArrowUp } from "lucide-react";
import { type ReactNode, useState } from "react";

import { Button } from "@/components/ui/button";
import { TableCell, TableHead } from "@/components/ui/table";
import { formatNumber } from "@/lib/format";
import { changeValue, formatChangeValue } from "@/lib/metrics";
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

// 「前と比べて」のセル（数の差。並べる値と同じ）
export function ChangeCell({ now, before, className }: { now: number; before: number | null; className?: string }) {
  return <TableCell className={cn(NUM, "text-ink-2", className)}>{formatChangeValue(changeValue(now, before)) ?? "—"}</TableCell>;
}

// 表の幅（docs/01_design/screen_design.md §1「スマホ」。2026-12-09 利用者の決定）。PC は列の幅を決め（table-fixed と、表ごとの
// 幅の下限）、名前の列が残りの幅を使う。スマホは列を中身の幅にし（表の幅の下限もやめる）、横にスクロールする量を減らす。
// 初めはスマホでも PC と同じ幅（560〜960px）で、数の列が中身より広かった
export const FIT_ON_PHONE = "max-sm:min-w-0 max-sm:table-auto";

// 長い名前（タイトル・パス・クエリ・UA・投稿の本文など）のセル。スマホでは、中の各行（名前と、その下の小さな字）の幅を決めて
// 省略する（列を中身の幅にすると、決めないと名前の長さまで広がる）
export const NAME_CELL = "max-sm:*:max-w-44";

// 表の代わりの文（行が無いとき）
export function Empty({ children }: { children: ReactNode }) {
  return <p className="px-4 py-6 text-ink-3">{children}</p>;
}

const LIMIT = 20; // 初めに出す件数。「もっと見る」で API が返した全部（100件まで）
// いくつかのサイトの行を合わせる表（SEO のクエリ・ページ、SNS の投稿）の「もっと見る」の上限。API はサイトごとに上位100件を返す
export const MAX_ROWS = 100;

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

// --- 見出しを押して並べ替える（2026-12-01 利用者の決定。初めは「多い順／増えた順」などの切り替えだった）---------------
// どの画面の表も同じ決まり。同じ見出しをもう一度押すと逆向き。初めに押したときは、数は多い順、名前（文字）は昇順
// （掲載順位のように小さいほうが良いものは、列ごとに first で決める）。並べるのは画面が取った行の中だけ（API は表ごとに
// 上位100件などを返す）。値の無い行（「—」）と、pinned に当たる行（「(その他)」）は、どちらの向きでもいつも最後

export type SortDir = "desc" | "asc";

export type SortColumn<R> = {
  value: (row: R) => number | string | null; // 並べる値。null は「—」
  first?: SortDir; // 初めに押したときの向き（省くと多い順）
};

export type Sorter = { key: string; dir: SortDir; toggle: (key: string) => void };

function compareValues(a: number | string, b: number | string): number {
  return typeof a === "number" && typeof b === "number" ? a - b : String(a).localeCompare(String(b), "ja");
}

// columns は並べられる列（キー → 値）。initial は初めの並び（多い順）。いまの列が無くなったら（比べるのをやめたなど）、
// initial に戻る
export function useSort<R>(columns: Record<string, SortColumn<R>>, initial: string) {
  const [state, setState] = useState<{ key: string; dir: SortDir }>({ key: initial, dir: columns[initial].first ?? "desc" });
  const current = columns[state.key] ? state : { key: initial, dir: columns[initial].first ?? "desc" };
  const sorter: Sorter = {
    ...current,
    toggle: (key) =>
      setState(
        current.key === key ? { key, dir: current.dir === "desc" ? "asc" : "desc" } : { key, dir: columns[key].first ?? "desc" },
      ),
  };
  function sort(rows: R[], pinned?: (row: R) => boolean): R[] {
    const column = columns[current.key];
    const sign = current.dir === "desc" ? -1 : 1;
    return rows
      .map((row) => ({ row, value: column.value(row), last: pinned?.(row) ?? false }))
      .sort(
        (a, b) =>
          Number(a.last) - Number(b.last) ||
          Number(a.value === null) - Number(b.value === null) ||
          (a.value !== null && b.value !== null ? sign * compareValues(a.value, b.value) : 0),
      )
      .map(({ row }) => row);
  }
  return { sorter, sort };
}

// 押すと並べ替える見出し。並べている列には向きの矢印を出す
export function SortHead({
  column,
  sorter,
  className,
  title,
  children,
}: {
  column: string;
  sorter: Sorter;
  className?: string;
  title?: string; // ホバーの説明（「前と比べて」は差で並べる、など）
  children: ReactNode;
}) {
  const active = sorter.key === column;
  const Icon = sorter.dir === "desc" ? ArrowDown : ArrowUp;
  return (
    <TableHead className={className} aria-sort={active ? (sorter.dir === "desc" ? "descending" : "ascending") : "none"}>
      <button
        type="button"
        title={title}
        className={cn("inline-flex items-center gap-0.5 rounded-sm hover:text-ink", active && "text-ink")}
        onClick={() => sorter.toggle(column)}
      >
        {children}
        {active && <Icon className="size-3.5 shrink-0" aria-hidden />}
      </button>
    </TableHead>
  );
}

// サイトの列で並べるときの値。サイトの並び順（設定で決めた順。名前の順ではない）。sites に無ければ null
export function siteOrder(sites: { site_id: number }[], siteId: number | null): number | null {
  const i = sites.findIndex((s) => s.site_id === siteId);
  return i < 0 ? null : i;
}

// 「前と比べて」の見出しのホバーの説明（並べるのは数の差。lib/metrics.ts の changeValue）
export const CHANGE_SORT_TITLE = "押すと、前と比べた差（数）の大きい順に並べ替える";
