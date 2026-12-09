"use client";

import type { ReactNode } from "react";

import { SelectPrompt } from "@/components/site-selection";
import { SiteName } from "@/components/site-name";
import {
  CHANGE_SORT_TITLE,
  Empty,
  FIT_ON_PHONE,
  NAME_CELL,
  OPEN_ROW,
  OpenButton,
  type SortColumn,
  SortHead,
  useExpand,
  useSort,
} from "@/components/table-parts";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { NUM, cn } from "@/lib/utils";

// 行 × サイトの表（docs/01_design/screen_design.md §9・§10）。行はアクセスのクローラー・GA4 のチャネル、列は各サイトと合計と「前と比べて」。
// 「前と比べて」は、どの指標でも出す（指標で列の数が変わると、名前の列の幅が変わるため。2026-11-29）。
// 列のサイトは上のカードで選んだサイトで、1つも選んでいなければ表の代わりに「サイトを選んでください」。
// 見出しを押すと、その列で並べ替える（初めは合計の多い順。table-parts.tsx の useSort）。並べたあと、上位20件と「もっと見る」

type Site = { site_id: number; name: string };

// 数のセル。0 と「—」は薄くし、数のあるところに目が行くようにする
function ValueCell({ value, format, className }: { value: number | null; format: (value: number) => string; className?: string }) {
  return (
    <TableCell className={cn(NUM, (value === null || value === 0) && "text-ink-3", className)}>
      {value === null ? "—" : format(value)}
    </TableCell>
  );
}

export function SiteMatrix<R>({
  head,
  sites,
  colors,
  rows,
  rowKey,
  label,
  value,
  total,
  format,
  change,
  empty,
  onOpen,
}: {
  head: string; // 名前の列の見出し
  sites: Site[];
  colors: Map<number, string>;
  rows: R[];
  rowKey: (row: R) => string;
  label: (row: R) => { name: string; sub?: string }; // 名前と、その下の小さな字（ホバーで全文）
  value: (row: R, siteId: number) => number | null; // null は「—」（割合で、元の数が 0 のとき）
  total: (row: R) => number | null;
  format: (value: number) => string;
  // 「前と比べて」。text は出す文、value は並べる値（数の差。lib/metrics.ts の changeValue）。比べないときは null（列を出さない）
  change: { text: (row: R) => string | null; value: (row: R) => number | null } | null;
  empty: ReactNode;
  onOpen?: (row: R) => void; // 行を押すと中身を開く表だけ
}) {
  const columns: Record<string, SortColumn<R>> = {
    name: { value: (row) => label(row).name, first: "asc" },
    total: { value: total },
    ...Object.fromEntries(sites.map((s) => [`site:${s.site_id}`, { value: (row: R) => value(row, s.site_id) }])),
    ...(change && { change: { value: change.value } }),
  };
  const { sorter, sort } = useSort(columns, "total");
  const { shown, more } = useExpand(sort(rows));
  if (sites.length === 0) return <SelectPrompt />;
  if (rows.length === 0) return <Empty>{empty}</Empty>;
  return (
    <>
      <Table className={cn("min-w-[960px] table-fixed", FIT_ON_PHONE)}>
        <TableHeader>
          <TableRow>
            <TableHead className="w-10 pl-4">#</TableHead>
            <SortHead column="name" sorter={sorter}>
              {head}
            </SortHead>
            {sites.map((s) => (
              <SortHead key={s.site_id} column={`site:${s.site_id}`} sorter={sorter} className={`w-28 ${NUM}`}>
                <SiteName name={s.name} color={colors.get(s.site_id)} />
              </SortHead>
            ))}
            <SortHead column="total" sorter={sorter} className={`w-24 ${NUM}`}>
              合計
            </SortHead>
            {change && (
              <SortHead column="change" sorter={sorter} className={`w-24 ${NUM} pr-4`} title={CHANGE_SORT_TITLE}>
                前と比べて
              </SortHead>
            )}
          </TableRow>
        </TableHeader>
        <TableBody>
          {shown.map((row, i) => {
            const { name, sub } = label(row);
            return (
              <TableRow key={rowKey(row)} className={onOpen && OPEN_ROW} onClick={onOpen && (() => onOpen(row))}>
                <TableCell className="pl-4 text-ink-3 tabular-nums">{i + 1}</TableCell>
                <TableCell className={NAME_CELL} title={sub ? `${name}\n${sub}` : name}>
                  {onOpen ? <OpenButton>{name}</OpenButton> : <div className="truncate font-medium">{name}</div>}
                  {sub && <div className="truncate text-xs text-ink-3">{sub}</div>}
                </TableCell>
                {sites.map((s) => (
                  <ValueCell key={s.site_id} value={value(row, s.site_id)} format={format} />
                ))}
                <ValueCell value={total(row)} format={format} className={cn("font-medium", !change && "pr-4")} />
                {change && <TableCell className={`${NUM} pr-4 text-ink-2`}>{change.text(row) ?? "—"}</TableCell>}
              </TableRow>
            );
          })}
        </TableBody>
      </Table>
      {more}
    </>
  );
}
