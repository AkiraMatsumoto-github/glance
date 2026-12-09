"use client";

import { useState } from "react";

import type { Ga4Paths } from "@/components/ga4-switch";
import { FlowDialog, type OpenFlow } from "@/components/ga4/flow-dialog";
import { FlowTable } from "@/components/ga4/flow-table";
import { DEFAULT_GA4_FILTER, Ga4Bar, type Ga4Filter, ga4Params, readGa4Filter } from "@/components/ga4/ga4-bar";
import { Ga4Cards } from "@/components/ga4/ga4-cards";
import { Ga4Trend } from "@/components/ga4/ga4-trend";
import { RowsTable } from "@/components/ga4/rows-table";
import { ShareSection } from "@/components/ga4/share-section";
import { ImportNotices } from "@/components/import-notices";
import { LoadingIndicator } from "@/components/loading-indicator";
import { Notice } from "@/components/notice";
import { PageBar, PageBody } from "@/components/page-bar";
import { usePeriodFilter } from "@/components/period-bar";
import { useSiteSelection } from "@/components/site-selection";
import { useSync } from "@/lib/sync";
import type { Bucket, Ga4, Ga4PeriodName, Ga4Rows } from "@/lib/types";
import { useCachedData } from "@/lib/use-data";

// 推移の区切りの初め。今日・昨日・7日間は1時間ごと、ほかは日ごと（2026-12-01 利用者の決定。昨日は 2026-12-03 に足した）。
// 1時間ごとの数字が無い期間（前年と比べる・‹ で前に動かしたなど。1時間ごとの表は昨日までの14日と今日だけ）は、API が日ごとで返す
const HOURLY_PERIODS: Ga4PeriodName[] = ["today", "yesterday", "last_7_days"];

function defaultBucket(filter: Ga4Filter): Bucket {
  return HOURLY_PERIODS.includes(filter.period) ? "hour" : "day";
}

// 最後に取った結果（URL ごと）。ほかの画面から戻ったときや条件を変えたときに、取り終えるまでの間これを出す
const lastResults = new Map<string, Ga4>();
const lastRows = new Map<string, Ga4Rows>();

// GA4 の画面の中身（docs/01_design/screen_design.md §10）。上で全サイトの様子（カード・推移・チャネル・内訳）を見て、
// 下でページ・国・イベントの表を見る。流入はチャネルと参照元/メディアの表、デバイス・新規/リピーターは割合の帯。
// 開いたとき・条件を変えたとき・「更新」を押したとき・GA4 の取り込みが終わったときに取る。「更新」は、取り終えていない
// 取り込みも頼む。本物（/api/ga4）とデモ（/api/demo/ga4）で共通にし、取り元と、リアルタイムへの道（paths）だけを変える
// （デモでは取り込まない）。
// 条件（期間・比べる・言語・ランディングページなしを除く）はブラウザに保存し、画面を移っても読み込み直しても前の条件で開く
// （lib/stored.ts。本物とデモで別々に持つ）
export function Ga4View({ endpoint, paths }: { endpoint: string; paths: Ga4Paths }) {
  // 画面の条件。読み込み直した直後（保存した条件をまだ読めていない間）は ready が false で、数字を取らない
  const { filter, ready, change } = usePeriodFilter(`filter:${endpoint}`, readGa4Filter, DEFAULT_GA4_FILTER);
  // 推移の区切り。null は期間に合わせた初めの区切り（保存しない）
  const [chosenBucket, setChosenBucket] = useState<Bucket | null>(null);
  const bucket = chosenBucket ?? defaultBucket(filter);
  // GA4 の取り込みだけを見る。「更新」を押したとき・取り込みが終わったときに取り直す
  const sync = useSync(["ga4"]);
  const refresh = sync.refresh;
  const params = ready ? ga4Params(filter) : null;
  // 全サイトの様子と流入の中身は、推移の区切りも条件に入れる
  const withBucket = params && `${params}&bucket=${bucket}`;
  const { data, error, loading } = useCachedData<Ga4>(withBucket && `${endpoint}?${withBucket}`, lastResults, refresh);
  const { colors, unselected, toggle, showTotal, setShowTotal } = useSiteSelection(data?.sites);
  const selected = (data?.sites ?? []).filter((s) => !unselected.has(s.site_id));
  const hasCompare = data?.compare != null;
  // ページ・国・イベントの表も、上のカードで選んだサイトだけで作る（2026-12-01 利用者の依頼）
  const tables = { endpoint, query: params, sites: selected, colors, hasCompare, refresh };
  // 押したチャネル・参照元/メディアの行（中身のダイアログ）
  const [openFlow, setOpenFlow] = useState<OpenFlow | null>(null);

  return (
    <>
      <PageBar>
        <Ga4Bar
          filter={filter}
          onChange={(next) => {
            change(next);
            // 期間・比べるを変えたら、推移の区切りをその初めに戻す（区切りを選び直したあとも、期間を変えれば戻る）
            if (next.period !== undefined || next.compare !== undefined) setChosenBucket(null);
          }}
          data={data}
          loading={loading}
          syncing={sync.running}
          // 貯めた数を読み直し、GA4 の取り込みも頼む（GA4 は押したら毎回取り直す）
          onReload={sync.reload}
          paths={paths}
        />
      </PageBar>
      <PageBody>
        {/* 題は、ヘッダーのメニューでどの画面かわかるので画面には出さず、読み上げ用だけにする */}
        <h1 className="sr-only">GA4</h1>

        {error && <Notice>{error}</Notice>}

        {/* 取っている間は、前の数字はそのまま出し、画面の真ん中に印を出すだけにする */}
        {loading && <LoadingIndicator />}

        {data && (
          <ImportNotices
            source="GA4"
            empty="サイトがありません。設定で GA4 のプロパティを追加してください。"
            hasSites={data.sites.length > 0}
            imported={data.data_until !== null}
            running={sync.running}
            schedule="1日1回"
          />
        )}

        {data && data.sites.length > 0 && (
          <div className="space-y-5">
            <Ga4Cards
              sites={data.sites}
              selected={selected}
              colors={colors}
              hasCompare={hasCompare}
              onToggle={toggle}
              showTotal={showTotal}
              onToggleTotal={setShowTotal}
            />
            <Ga4Trend data={data} sites={selected} colors={colors} showTotal={showTotal} onBucket={setChosenBucket} />
            <FlowTable
              title="チャネル"
              rows={data.channels}
              sites={selected}
              hasCompare={hasCompare}
              colors={colors}
              onOpen={(key) => setOpenFlow({ kind: "channel", key })}
            />
            <FlowTable
              title="参照元/メディア"
              rows={data.source_medium}
              sites={selected}
              hasCompare={hasCompare}
              colors={colors}
              onOpen={(key) => setOpenFlow({ kind: "source_medium", key })}
            />
            <ShareSection data={data} sites={selected} colors={colors} />
            <RowsTable title="ページ" kinds={["landing", "page"]} cache={lastRows} {...tables} />
            {/* 国とイベントは別の表にする（2026-11-30 利用者の決定。初めは1つの表で切り替えていた） */}
            <RowsTable title="国" kinds={["country"]} cache={lastRows} {...tables} />
            <RowsTable title="イベント" kinds={["event"]} cache={lastRows} {...tables} />
          </div>
        )}

        {withBucket && (
          <FlowDialog
            endpoint={endpoint}
            query={withBucket}
            sites={selected}
            open={openFlow}
            colors={colors}
            onClose={() => setOpenFlow(null)}
          />
        )}
      </PageBody>
    </>
  );
}
