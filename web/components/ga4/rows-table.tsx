"use client";

import { useState } from "react";

import { LabeledSelect } from "@/components/page-bar";
import { Section } from "@/components/section";
import { Segmented } from "@/components/segmented";
import { SiteName } from "@/components/site-name";
import { ChangeCell, Count, Empty, type Order, OrderSwitch, sortByOrder, useExpand } from "@/components/table-parts";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { countryName } from "@/lib/format";
import { formatSeconds, secondsPerSession } from "@/lib/ga4-metrics";
import { type Ga4Row, type Ga4RowKind, type Ga4Rows, OTHER_KEY } from "@/lib/types";
import { useCachedData } from "@/lib/use-data";
import { NUM } from "@/lib/utils";

// GA4 のページ・国・イベントの表（docs/01_design/screen_design.md §10）。全サイト（サイトの列を出す）か1つのサイト。
// [多い順｜増えた順]。上位に入らなかった分（OTHER_KEY）は、いつも最後の1行（増えた順には入れない）

const NO_LANDING_PAGE = "(not set)"; // ランディングページなし（GA4 の値）
const KEPT_PAGES = 300; // 取り込みで、日ごとにページごとに持つ数（残りは OTHER_KEY にまとめる。database_design.md §3）
const ALL_SITES = "all";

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

function sortRows(rows: Ga4Row[], order: Order): Ga4Row[] {
  const other = rows.filter((r) => r.key === OTHER_KEY);
  const sorted = sortByOrder(
    rows.filter((r) => r.key !== OTHER_KEY),
    order,
    (r) => r.value,
    (r) => r.compare_value,
  );
  return order === "count" ? [...sorted, ...other] : sorted;
}

// 表の中身（多い順・増えた順に並べ、上位20件と「もっと見る」）。ページ・国・イベントの表と、流入の中身のランディングページで使う
export function RowList({
  kind,
  rows,
  order,
  sites,
  colors,
  hasCompare,
  showSite,
}: {
  kind: Ga4RowKind;
  rows: Ga4Row[];
  order: Order;
  sites: { site_id: number; name: string }[];
  colors: Map<number, string>;
  hasCompare: boolean;
  showSite: boolean; // 全サイトの行を並べるときは、サイトの列を出す
}) {
  const { shown, more } = useExpand(sortRows(rows, order));
  const text = KIND_TEXT[kind];
  // ランディングページ・国は、セッションのほかに PV と滞在時間を出す（2026-11-30 利用者の決定。初めはエンゲージ率とキーイベント）
  const withDetail = kind === "landing" || kind === "country";
  if (shown.length === 0) {
    return <Empty>{order === "growth" ? "増えたものはありません。" : "この期間の数字はありません。"}</Empty>;
  }
  return (
    <>
      <Table className="min-w-[760px] table-fixed">
        <TableHeader>
          <TableRow>
            <TableHead className="w-10 pl-4">#</TableHead>
            {showSite && <TableHead className="w-36">サイト</TableHead>}
            <TableHead>{text.head}</TableHead>
            <TableHead className={`w-24 ${NUM}`}>{text.value}</TableHead>
            {hasCompare && <TableHead className={`w-24 ${NUM}`}>前と比べて</TableHead>}
            {withDetail && <TableHead className={`w-24 ${NUM}`}>PV</TableHead>}
            {withDetail && <TableHead className={`w-24 ${NUM} pr-4`}>滞在時間</TableHead>}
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
                    {siteRow ? <SiteName name={siteRow.name} color={colors.get(siteRow.site_id)} /> : <span className="text-ink-3">全サイト</span>}
                  </TableCell>
                )}
                {/* 長いものは省略し、ホバーで全文 */}
                <TableCell title={sub ? `${name}\n${sub}` : name}>
                  <div className="truncate">{name}</div>
                  {sub && <div className="truncate text-xs text-ink-3">{sub}</div>}
                </TableCell>
                <Count value={row.value} className={!hasCompare && !withDetail ? "pr-4" : undefined} />
                {hasCompare && <ChangeCell now={row.value} before={row.compare_value} className={!withDetail ? "pr-4" : undefined} />}
                {withDetail && <Count value={row.page_views ?? 0} />}
                {withDetail && (
                  <TableCell className={`${NUM} pr-4`}>
                    {formatSeconds(secondsPerSession({ engagement_seconds: row.engagement_seconds ?? 0, sessions: row.value }))}
                  </TableCell>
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
  sites: { site_id: number; name: string }[];
  colors: Map<number, string>;
  hasCompare: boolean;
  refresh: number;
  cache: Map<string, Ga4Rows>;
}) {
  const [kind, setKind] = useState<Ga4RowKind>(kinds[0]);
  const [site, setSite] = useState<string>(ALL_SITES);
  const [order, setOrder] = useState<Order>("count");

  let url: string | null = null;
  if (query !== null) {
    const params = new URLSearchParams(query);
    params.set("kind", kind);
    if (site !== ALL_SITES) params.set("site", site);
    url = `${endpoint}/rows?${params}`;
  }
  const { data, error } = useCachedData<Ga4Rows>(url, cache, refresh);

  return (
    <Section
      title={title}
      note={kind === "page" ? "PV の多いページ" : undefined}
      controls={
        <>
          {kinds.length > 1 && (
            <Segmented label="表" options={kinds.map((k) => ({ value: k, label: KIND_TEXT[k].label }))} value={kind} onChange={setKind} />
          )}
          <LabeledSelect
            label="サイト"
            value={site}
            options={[{ value: ALL_SITES, label: "全サイト" }, ...sites.map((s) => ({ value: String(s.site_id), label: s.name }))]}
            onChange={setSite}
          />
          {hasCompare && <OrderSwitch order={order} onChange={setOrder} />}
        </>
      }
    >
      {error ? (
        <Empty>{error}</Empty>
      ) : data && data.kind === kind ? (
        <RowList
          kind={kind}
          rows={data.rows}
          order={hasCompare ? order : "count"}
          sites={sites}
          colors={colors}
          hasCompare={hasCompare}
          showSite={site === ALL_SITES}
        />
      ) : (
        // 種類を切り替えて取り終えるまでは、前の種類の行を出さない（列が合わないため）
        <Empty>取得中…</Empty>
      )}
    </Section>
  );
}
