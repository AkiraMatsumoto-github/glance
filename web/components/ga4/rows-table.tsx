"use client";

import { useState } from "react";

import { Section } from "@/components/section";
import { Segmented } from "@/components/segmented";
import { SiteName } from "@/components/site-name";
import { SelectPrompt } from "@/components/site-selection";
import {
  CHANGE_SORT_TITLE,
  ChangeCell,
  Count,
  Empty,
  FIT_ON_PHONE,
  NAME_CELL,
  type SortColumn,
  SortHead,
  siteOrder,
  useExpand,
  useSort,
} from "@/components/table-parts";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { countryName } from "@/lib/format";
import { selectedUrl } from "@/lib/api";
import { formatSeconds, secondsPerSession } from "@/lib/ga4-metrics";
import { changeValue } from "@/lib/metrics";
import { type Ga4Row, type Ga4RowKind, type Ga4Rows, OTHER_KEY } from "@/lib/types";
import { useCachedData } from "@/lib/use-data";
import { NUM, cn } from "@/lib/utils";

// GA4 のページ・国・イベントの表（docs/01_design/screen_design.md §10）。上のカードで選んだサイトだけで作る（2026-12-01
// 利用者の依頼。初めは表ごとに「全サイト」か1つのサイトを選んでいて、カードの選択と連動していなかった）。2つ以上選んでいれば
// サイトの列を出す。見出しを押すと、その列で並べ替える（初めは多い順。table-parts.tsx の useSort）。
// 上位に入らなかった分（OTHER_KEY）は、どの並びでもいつも最後の1行

const NO_LANDING_PAGE = "(not set)"; // ランディングページなし（GA4 の値）
const KEPT_PAGES = 300; // 取り込みで、日ごとにページごとに持つ数（残りは OTHER_KEY にまとめる。database_design.md §3）

const KIND_TEXT: Record<Ga4RowKind, { label: string; head: string; value: string }> = {
  landing: { label: "ランディングページ", head: "ページ（タイトル / パス）", value: "セッション" },
  page: { label: "閲覧ページ", head: "ページ（タイトル / パス）", value: "PV" },
  country: { label: "国", head: "国", value: "セッション" },
  event: { label: "イベント", head: "イベント", value: "回数" },
};

// 行の名前と、その下の小さな字
function rowName(kind: Ga4RowKind, row: Ga4Row): { name: string; sub: string | null } {
  if (row.key === OTHER_KEY) return { name: "その他", sub: `日ごとに上位${KEPT_PAGES}に入らなかったページ` };
  if (kind === "country") return { name: countryName(row.key), sub: null };
  if (kind === "event") return { name: row.key, sub: null };
  if (row.key === NO_LANDING_PAGE) return { name: "ランディングページなし", sub: NO_LANDING_PAGE };
  // タイトルが無ければ、パスを名前にする
  return row.title ? { name: row.title, sub: row.key } : { name: row.key, sub: null };
}

// 滞在時間（セッションあたりのエンゲージメント時間）
function rowSeconds(row: Ga4Row): number | null {
  return secondsPerSession({ engagement_seconds: row.engagement_seconds ?? 0, sessions: row.value });
}

// 表の中身（見出しで並べ替え、上位20件と「もっと見る」）。ページ・国・イベントの表と、流入の中身のランディングページで使う
export function RowList({
  kind,
  rows,
  sites,
  colors,
  hasCompare,
  showSite,
}: {
  kind: Ga4RowKind;
  rows: Ga4Row[];
  sites: { site_id: number; name: string }[];
  colors: Map<number, string>;
  hasCompare: boolean;
  showSite: boolean; // いくつものサイトの行を並べるときは、サイトの列を出す
}) {
  const text = KIND_TEXT[kind];
  // ランディングページ・国は、セッションのほかに PV と滞在時間を出す（2026-11-30 利用者の決定。初めはエンゲージ率とキーイベント）
  const withDetail = kind === "landing" || kind === "country";
  // ページの表は、題が長いので、PC では表の幅を決め、名前の列で残りの幅を使って、長い題は省略する（スマホは、ほかの表と同じく
  // 列を中身の幅にする。FIT_ON_PHONE）。国・イベントは名前が短いので、PC でも表の幅を決めず、名前の列を中身の幅にする
  // （2026-12-06 利用者の報告の対応。ページの表と同じ幅にしていて、スマホでは名前の列が広がり、数の列が画面の外に押し出されていた）
  const pages = kind === "landing" || kind === "page";
  // 並べられる列は、出している列だけ（列を出さなくなったら、初めの並びに戻る）
  const columns: Record<string, SortColumn<Ga4Row>> = {
    name: { value: (row) => rowName(kind, row).name, first: "asc" },
    value: { value: (row) => row.value },
    ...(showSite && { site: { value: (row) => siteOrder(sites, row.site_id), first: "asc" } }),
    ...(hasCompare && { change: { value: (row) => changeValue(row.value, row.compare_value) } }),
    ...(withDetail && { page_views: { value: (row) => row.page_views }, seconds: { value: rowSeconds } }),
  };
  const { sorter, sort } = useSort(columns, "value");
  const { shown, more } = useExpand(sort(rows, (row) => row.key === OTHER_KEY));
  if (shown.length === 0) return <Empty>この期間の数字はありません。</Empty>;
  return (
    <>
      <Table className={pages ? cn("min-w-[760px] table-fixed", FIT_ON_PHONE) : undefined}>
        <TableHeader>
          <TableRow>
            <TableHead className="w-10 pl-4">#</TableHead>
            {showSite && (
              <SortHead column="site" sorter={sorter} className="w-36">
                サイト
              </SortHead>
            )}
            <SortHead column="name" sorter={sorter}>
              {text.head}
            </SortHead>
            <SortHead column="value" sorter={sorter} className={`w-24 ${NUM}`}>
              {text.value}
            </SortHead>
            {hasCompare && (
              <SortHead column="change" sorter={sorter} className={`w-24 ${NUM}`} title={CHANGE_SORT_TITLE}>
                前と比べて
              </SortHead>
            )}
            {withDetail && (
              <SortHead column="page_views" sorter={sorter} className={`w-24 ${NUM}`}>
                PV
              </SortHead>
            )}
            {withDetail && (
              <SortHead column="seconds" sorter={sorter} className={`w-24 ${NUM} pr-4`}>
                滞在時間
              </SortHead>
            )}
          </TableRow>
        </TableHeader>
        <TableBody>
          {shown.map((row, i) => {
            const { name, sub } = rowName(kind, row);
            const siteRow = sites.find((s) => s.site_id === row.site_id);
            return (
              <TableRow key={`${row.site_id}:${row.key}`}>
                <TableCell className="pl-4 text-ink-3 tabular-nums">{row.key === OTHER_KEY ? "" : i + 1}</TableCell>
                {showSite && (
                  <TableCell>
                    {/* 「その他」の行（site_id が null）は、選んだサイトの分を足したもの */}
                    {siteRow ? <SiteName name={siteRow.name} color={colors.get(siteRow.site_id)} /> : <span className="text-ink-3">選んだサイト</span>}
                  </TableCell>
                )}
                {/* 長いものは省略し、ホバーで全文 */}
                <TableCell className={NAME_CELL} title={sub ? `${name}\n${sub}` : name}>
                  <div className="truncate">{name}</div>
                  {sub && <div className="truncate text-xs text-ink-3">{sub}</div>}
                </TableCell>
                <Count value={row.value} className={!hasCompare && !withDetail ? "pr-4" : undefined} />
                {hasCompare && <ChangeCell now={row.value} before={row.compare_value} className={!withDetail ? "pr-4" : undefined} />}
                {withDetail && <Count value={row.page_views ?? 0} />}
                {withDetail && (
                  <TableCell className={`${NUM} pr-4`}>{formatSeconds(rowSeconds(row))}</TableCell>
                )}
              </TableRow>
            );
          })}
        </TableBody>
      </Table>
      {more}
    </>
  );
}

export function RowsTable({
  title,
  kinds,
  endpoint,
  query,
  sites,
  colors,
  hasCompare,
  refresh,
  cache,
}: {
  title: string;
  kinds: Ga4RowKind[]; // 表の種類。2つ以上なら切り替える（最初が初め）
  endpoint: string; // /api/ga4（デモは /api/demo/ga4）
  query: URLSearchParams | null; // 画面全体の条件（期間・言語など）。指定の期間がそろうまでは null
  sites: { site_id: number; name: string }[]; // 上のカードで選んだサイト（サイトの並び順）
  colors: Map<number, string>;
  hasCompare: boolean;
  refresh: number;
  cache: Map<string, Ga4Rows>;
}) {
  const [kind, setKind] = useState<Ga4RowKind>(kinds[0]);
  // サイトを1つも選んでいなければ取らない
  const url = query !== null && sites.length > 0 ? selectedUrl(`${endpoint}/rows`, { kind }, sites, String(query)) : null;
  const { data, error } = useCachedData<Ga4Rows>(url, cache, refresh);

  return (
    <Section
      title={title}
      note={kind === "page" ? "PV の多いページ" : undefined}
      controls={
        kinds.length > 1 && (
          <Segmented label="表" options={kinds.map((k) => ({ value: k, label: KIND_TEXT[k].label }))} value={kind} onChange={setKind} />
        )
      }
    >
      {sites.length === 0 ? (
        <SelectPrompt />
      ) : error ? (
        <Empty>{error}</Empty>
      ) : data && data.kind === kind ? (
        <RowList
          kind={kind}
          rows={data.rows}
          sites={sites}
          colors={colors}
          hasCompare={hasCompare}
          showSite={sites.length > 1}
        />
      ) : (
        // 種類を切り替えて取り終えるまでは、前の種類の行を出さない（列が合わないため）
        <Empty>取得中…</Empty>
      )}
    </Section>
  );
}
