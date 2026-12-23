"use client";

import { useState } from "react";

import { PANEL } from "@/components/section";
import { SelectPrompt } from "@/components/site-selection";
import { SeriesLegend } from "@/components/series-legend";
import { SiteName } from "@/components/site-name";
import {
  CHANGE_SORT_TITLE,
  FIT_ON_PHONE,
  MAX_ROWS,
  NAME_CELL,
  type SortColumn,
  SortHead,
  siteOrder,
  useSort,
} from "@/components/table-parts";
import { Button } from "@/components/ui/button";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { formatNumber } from "@/lib/format";
import { formatChangeValue } from "@/lib/metrics";
import { ctr, formatMetric } from "@/lib/seo-metrics";
import type { SeoSite } from "@/lib/types";
import { NUM, cn } from "@/lib/utils";

// クエリ・ページ・Discover のページの一覧（docs/01_design/screen_design.md §7）。選んだサイトをまとめて、クリックの多い順に20件。
// 「もっと見る」で100件まで。見出しを押すと、その列で並べ替える（table-parts.tsx の useSort。2026-12-01 から。
// 初めは「すべて／増えた／減った」の切り替えだった）。「前と比べて」はクリックの差で並べる。
// API はサイトごとの上位100件を返すので、どのサイトの組み合わせでも上位100件はこの中に入る

const LIMIT = 20;

type Row = {
  key: string;
  name: string;
  path: string | null;
  site: SeoSite;
  clicks: number;
  impressions: number;
  position: number | null;
  change: number | null; // 比べる期間との差。比べないとき・比べる期間にそのサイトの数字が無いときは null
};

type Kind = "query" | "page" | "discover";

const TITLES: Record<Kind, string> = { query: "クエリ", page: "ページ", discover: "Discover のページ" };

function rowsOf(kind: Kind, sites: SeoSite[]): Row[] {
  return sites.flatMap((site) => {
    const items =
      kind === "query"
        ? site.queries.map((q) => ({ ...q, name: q.query, path: null }))
        : // タイトルが無ければ（本物は今は無い）、パスを名前にする
          (kind === "page" ? site.pages : (site.discover?.pages ?? [])).map((p) => ({ ...p, name: p.title ?? p.path, path: p.title ? p.path : null }));
    return items.map((item) => ({
      key: `${site.site_id}:${item.path ?? item.name}`,
      name: item.name,
      path: item.path,
      site,
      clicks: item.clicks,
      impressions: item.impressions,
      position: item.position,
      change: item.compare_clicks === null ? null : item.clicks - item.compare_clicks,
    }));
  });
}

// 並べられる列。初めはクリックの多い順（同じなら表示回数の多い順になるよう、表示回数の順に並べた行を渡す）。
// 掲載順位は小さい（上位の）順から
const COLUMNS: Record<string, SortColumn<Row>> = {
  name: { value: (r) => r.name, first: "asc" },
  clicks: { value: (r) => r.clicks },
  impressions: { value: (r) => r.impressions },
  ctr: { value: (r) => ctr(r) },
  position: { value: (r) => r.position, first: "asc" },
};


export function RankingTable({
  kind,
  sites,
  colors,
  hasCompare,
}: {
  kind: Kind;
  sites: SeoSite[];
  colors: Map<number, string>;
  hasCompare: boolean;
}) {
  const [expanded, setExpanded] = useState(false);
  const title = TITLES[kind];
  const hasPosition = kind !== "discover"; // Discover には掲載順位が無い
  // 「前と比べて」は、比べるときだけ並べられる（比べるのをやめたら、初めの並びに戻る）
  const columns: Record<string, SortColumn<Row>> = {
    ...COLUMNS,
    site: { value: (r) => siteOrder(sites, r.site.site_id), first: "asc" },
    ...(hasCompare && { change: { value: (r: Row) => r.change } }),
  };
  const { sorter, sort } = useSort(columns, "clicks");
  const rows = sort(rowsOf(kind, sites).sort((a, b) => b.impressions - a.impressions));
  const shown = rows.slice(0, expanded ? MAX_ROWS : LIMIT);

  return (
    <section className={PANEL}>
      <div className="border-b px-4 py-3">
        <div className="flex flex-wrap items-center gap-x-3 gap-y-2">
          <h2 className="text-base font-medium">{title}</h2>
        </div>
        {sites.length > 0 && <SeriesLegend sites={sites} colors={colors} />}
      </div>

      {sites.length === 0 ? (
        <SelectPrompt />
      ) : shown.length === 0 ? (
        <p className="px-4 py-6 text-ink-3">この期間に表示された{title}はありません。</p>
      ) : (
        <>
          {/* スマホでは、列を中身の幅にし、名前は幅を決めて省略して、表を横にスクロールさせる */}
          <Table className={cn("min-w-[760px] table-fixed", FIT_ON_PHONE)}>
            <TableHeader>
              <TableRow>
                <TableHead className="w-10 pl-4">#</TableHead>
                <SortHead column="name" sorter={sorter}>
                  {kind === "query" ? "クエリ" : "ページ（タイトル / パス）"}
                </SortHead>
                <SortHead column="site" sorter={sorter} className="w-36">
                  サイト
                </SortHead>
                <SortHead column="clicks" sorter={sorter} className={`w-20 ${NUM}`}>
                  クリック
                </SortHead>
                {hasCompare && (
                  <SortHead column="change" sorter={sorter} className={`w-24 ${NUM}`} title={CHANGE_SORT_TITLE}>
                    前と比べて
                  </SortHead>
                )}
                <SortHead column="impressions" sorter={sorter} className={`w-20 ${NUM}`}>
                  表示回数
                </SortHead>
                <SortHead column="ctr" sorter={sorter} className={cn("w-16", NUM, !hasPosition && "w-20 pr-4")}>
                  CTR
                </SortHead>
                {hasPosition && (
                  <SortHead column="position" sorter={sorter} className={`w-20 ${NUM} pr-4`}>
                    掲載順位
                  </SortHead>
                )}
              </TableRow>
            </TableHeader>
            <TableBody>
              {shown.map((row, i) => (
                <TableRow key={row.key}>
                  <TableCell className="pl-4 text-ink-3 tabular-nums">{i + 1}</TableCell>
                  {/* 長いものは省略し、ホバーで全文 */}
                  <TableCell className={NAME_CELL} title={row.path ? `${row.name}\n${row.path}` : row.name}>
                    <div className="truncate">{row.name}</div>
                    {row.path && <div className="truncate text-xs text-ink-3">{row.path}</div>}
                  </TableCell>
                  <TableCell>
                    <SiteName name={row.site.name} color={colors.get(row.site.site_id)} />
                  </TableCell>
                  <TableCell className={NUM}>{formatNumber(row.clicks)}</TableCell>
                  {hasCompare && (
                    <TableCell
                      className={`${NUM} text-ink-2`}
                      title={row.change === null ? "比べる期間の数字がありません" : undefined}
                    >
                      {formatChangeValue(row.change) ?? "—"}
                    </TableCell>
                  )}
                  <TableCell className={NUM}>{formatNumber(row.impressions)}</TableCell>
                  <TableCell className={cn(NUM, !hasPosition && "pr-4")}>{formatMetric(ctr(row), "ctr")}</TableCell>
                  {hasPosition && <TableCell className={`${NUM} pr-4`}>{formatMetric(row.position, "position")}</TableCell>}
                </TableRow>
              ))}
            </TableBody>
          </Table>
          {rows.length > LIMIT && (
            <div className="border-t px-4 py-2">
              <Button variant="ghost" size="sm" onClick={() => setExpanded(!expanded)}>
                {expanded ? `上位${LIMIT}件に戻す` : `もっと見る（${Math.min(rows.length, MAX_ROWS)}件まで）`}
              </Button>
            </div>
          )}
        </>
      )}
    </section>
  );
}
