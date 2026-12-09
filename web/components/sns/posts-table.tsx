"use client";

import { Section } from "@/components/section";
import { SiteName } from "@/components/site-name";
import { SelectPrompt } from "@/components/site-selection";
import {
  Count,
  Empty,
  FIT_ON_PHONE,
  MAX_ROWS,
  NAME_CELL,
  OPEN_ROW,
  OpenButton,
  type SortColumn,
  SortHead,
  siteOrder,
  useExpand,
  useSort,
} from "@/components/table-parts";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { formatShortMinute } from "@/lib/format";
import { NETWORK_LABELS, firstLine } from "@/lib/sns-metrics";
import type { SnsPost, SnsSite } from "@/lib/types";
import { NUM, cn } from "@/lib/utils";

// 投稿の一覧（docs/01_design/sns_design.md §3）。選んだサイトの投稿をまとめて、表示の多い順に20件。「もっと見る」で100件まで。
// 見出しを押すと、その列で並べ替える（table-parts.tsx の useSort）。行のどこを押しても、投稿の中身（ダイアログ）を開く。
// API はサイトごとに表示の上位100件を返すので、どのサイトの組み合わせでも上位100件はこの中に入る

type Row = SnsPost & { site: SnsSite };

export function PostsTable({
  sites,
  colors,
  showNetwork,
  onOpen,
}: {
  sites: SnsSite[]; // 選んだサイト
  colors: Map<number, string>;
  showNetwork: boolean; // ［すべて］のときだけ、SNS の列を出す
  onOpen: (postId: string) => void;
}) {
  const showSite = sites.length > 1;
  // 並べられる列は、出している列だけ（列を出さなくなったら、初めの並びに戻る）
  const columns: Record<string, SortColumn<Row>> = {
    sent_at: { value: (r) => r.sent_at },
    text: { value: (r) => firstLine(r), first: "asc" },
    views: { value: (r) => r.views },
    reactions: { value: (r) => r.reactions },
    comments: { value: (r) => r.comments },
    reposts: { value: (r) => r.reposts },
    inflow: { value: (r) => r.inflow },
    ...(showSite && { site: { value: (r) => siteOrder(sites, r.site.site_id), first: "asc" } }),
    ...(showNetwork && { network: { value: (r) => NETWORK_LABELS[r.network], first: "asc" } }),
  };
  const { sorter, sort } = useSort(columns, "views");
  const rows = sites.flatMap((site) => site.posts.map((post) => ({ ...post, site })));
  // 初めは表示の多い順（同じなら新しい順）に並べた行を渡す
  const sorted = sort(rows.sort((a, b) => b.views - a.views || b.sent_at.localeCompare(a.sent_at))).slice(0, MAX_ROWS);
  const { shown, more } = useExpand(sorted);

  return (
    <Section title="投稿">
      {sites.length === 0 ? (
        <SelectPrompt />
      ) : shown.length === 0 ? (
        <Empty>この期間に送った投稿はありません。</Empty>
      ) : (
        <>
          {/* スマホでは、列を中身の幅にし、本文は幅を決めて省略して、表を横にスクロールさせる */}
          <Table className={cn("min-w-[960px] table-fixed", FIT_ON_PHONE)}>
            <TableHeader>
              <TableRow>
                <TableHead className="w-10 pl-4">#</TableHead>
                <SortHead column="sent_at" sorter={sorter} className="w-28">
                  送信日時
                </SortHead>
                {showSite && (
                  <SortHead column="site" sorter={sorter} className="w-36">
                    サイト
                  </SortHead>
                )}
                {showNetwork && (
                  <SortHead column="network" sorter={sorter} className="w-20">
                    SNS
                  </SortHead>
                )}
                <SortHead column="text" sorter={sorter}>
                  投稿（本文 / 記事のパス）
                </SortHead>
                <SortHead column="views" sorter={sorter} className={`w-20 ${NUM}`}>
                  表示
                </SortHead>
                <SortHead column="reactions" sorter={sorter} className={`w-16 ${NUM}`}>
                  いいね
                </SortHead>
                <SortHead column="comments" sorter={sorter} className={`w-16 ${NUM}`}>
                  返信
                </SortHead>
                <SortHead column="reposts" sorter={sorter} className={`w-20 ${NUM}`}>
                  リポスト
                </SortHead>
                <SortHead column="inflow" sorter={sorter} className={`w-16 ${NUM} pr-4`}>
                  流入
                </SortHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {shown.map((row, i) => (
                <TableRow key={row.id} className={OPEN_ROW} onClick={() => onOpen(row.id)}>
                  <TableCell className="pl-4 text-ink-3 tabular-nums">{i + 1}</TableCell>
                  <TableCell className="text-ink-2 tabular-nums">{formatShortMinute(row.sent_at)}</TableCell>
                  {showSite && (
                    <TableCell>
                      <SiteName name={row.site.name} color={colors.get(row.site.site_id)} />
                    </TableCell>
                  )}
                  {showNetwork && <TableCell>{NETWORK_LABELS[row.network]}</TableCell>}
                  {/* 長いものは省略し、ホバーで全文 */}
                  <TableCell className={NAME_CELL} title={row.text}>
                    <OpenButton>{firstLine(row)}</OpenButton>
                    {row.path && <div className="truncate text-xs text-ink-3">{row.path}</div>}
                  </TableCell>
                  <Count value={row.views} />
                  <Count value={row.reactions} />
                  <Count value={row.comments} />
                  <Count value={row.reposts} />
                  {row.inflow === null ? (
                    <TableCell className={`${NUM} pr-4 text-ink-3`} title="UTM の無い投稿か、GA4 を連携していないサイトです">
                      —
                    </TableCell>
                  ) : (
                    <Count value={row.inflow} className="pr-4" />
                  )}
                </TableRow>
              ))}
            </TableBody>
          </Table>
          {more}
        </>
      )}
    </Section>
  );
}
