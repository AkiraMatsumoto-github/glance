"use client";

import { SiteName } from "@/components/site-name";
import { FIT_ON_PHONE, NAME_CELL, type SortColumn, SortHead, siteOrder, useSort } from "@/components/table-parts";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { formatNumber } from "@/lib/format";
import type { OkSite, PageRow } from "@/lib/types";
import { NUM, cn } from "@/lib/utils";

const LIMIT = 20;

type Row = PageRow & { site: OkSite };

// いま見られているページ。選んだサイトのページをまとめて PV の多い順に20件（docs/01_design/screen_design.md §3）。
// API はサイトごとの上位20件を返すので、どのサイトの組み合わせでも上位20件はこの中に入る。
// その20件を、見出しを押して並べ替える（初めは PV の多い順。table-parts.tsx の useSort）
export function TopPages({ sites, colors }: { sites: OkSite[]; colors: Map<number, string> }) {
  const columns: Record<string, SortColumn<Row>> = {
    title: { value: (r) => r.title, first: "asc" },
    site: { value: (r) => siteOrder(sites, r.site.site_id), first: "asc" },
    page_views: { value: (r) => r.page_views },
    active_users: { value: (r) => r.active_users },
  };
  const { sorter, sort } = useSort(columns, "page_views");
  const rows = sort(
    sites
      .flatMap((site) => site.top_pages.map((page) => ({ ...page, site })))
      .sort((a, b) => b.page_views - a.page_views || b.active_users - a.active_users)
      .slice(0, LIMIT),
  );

  if (rows.length === 0) {
    return <p className="px-4 py-6 text-ink-3">直近30分に見られたページはありません。</p>;
  }
  return (
    // スマホでは、列を中身の幅にし、タイトルは幅を決めて省略して、表を横にスクロールさせる
    <Table className={cn("min-w-[640px] table-fixed", FIT_ON_PHONE)}>
      <TableHeader>
        <TableRow>
          <TableHead className="w-10 pl-4">#</TableHead>
          <SortHead column="title" sorter={sorter}>
            タイトル
          </SortHead>
          <SortHead column="site" sorter={sorter} className="w-36">
            サイト
          </SortHead>
          <SortHead column="page_views" sorter={sorter} className={`w-20 ${NUM}`}>
            PV 30分
          </SortHead>
          <SortHead column="active_users" sorter={sorter} className={`w-20 ${NUM} pr-4`}>
            UU 30分
          </SortHead>
        </TableRow>
      </TableHeader>
      <TableBody>
        {rows.map((row, i) => (
          <TableRow key={`${row.site.site_id}-${row.title}`}>
            <TableCell className="pl-4 text-ink-3 tabular-nums">{i + 1}</TableCell>
            {/* タイトルは文字として出す。長いものは省略し、ホバーで全文 */}
            <TableCell className={NAME_CELL} title={row.title}>
              <div className="truncate">{row.title}</div>
            </TableCell>
            <TableCell>
              <SiteName name={row.site.name} color={colors.get(row.site.site_id)} />
            </TableCell>
            <TableCell className={NUM}>{formatNumber(row.page_views)}</TableCell>
            <TableCell className={`${NUM} pr-4`}>{formatNumber(row.active_users)}</TableCell>
          </TableRow>
        ))}
      </TableBody>
    </Table>
  );
}
