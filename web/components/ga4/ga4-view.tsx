"use client";

import { useState } from "react";

import { FlowDialog, type OpenFlow } from "@/components/ga4/flow-dialog";
import { FlowTable } from "@/components/ga4/flow-table";
import { DEFAULT_GA4_FILTER, Ga4Bar, type Ga4Filter, ga4Params } from "@/components/ga4/ga4-bar";
import { Ga4Cards } from "@/components/ga4/ga4-cards";
import { Ga4Trend } from "@/components/ga4/ga4-trend";
import { RowsTable } from "@/components/ga4/rows-table";
import { ShareSection } from "@/components/ga4/share-section";
import { LoadingIndicator } from "@/components/loading-indicator";
import { Notice } from "@/components/notice";
import { PageBar, PageBody } from "@/components/page-bar";
import { useSiteSelection } from "@/components/site-selection";
import type { Bucket, Ga4, Ga4Rows } from "@/lib/types";
import { useCachedData } from "@/lib/use-data";

// 最後に取った結果（URL ごと）。ほかの画面から戻ったときや条件を変えたときに、取り終えるまでの間これを出す
const lastResults = new Map<string, Ga4>();
const lastRows = new Map<string, Ga4Rows>();

// GA4 の画面の中身（docs/01_design/screen_design.md §10）。上で全サイトの様子（カード・推移・チャネル・内訳）を見て、
// 下でページ・国・イベントの表を見る。流入はチャネルと参照元/メディアの表、デバイス・新規/リピーターは割合の帯。開いたとき・条件を変えたとき・「更新」を押したときに取る。
// いまはデモ（/api/demo/ga4）だけ。本物（取り込んだ GA4 の数字）を作るときは、取り元だけを変える
export function Ga4View({ endpoint }: { endpoint: string }) {
  const [filter, setFilter] = useState<Ga4Filter>(DEFAULT_GA4_FILTER);
  const [bucket, setBucket] = useState<Bucket>("day");
  const [reloads, setReloads] = useState(0);
  const params = ga4Params(filter);
  // 全サイトの様子と流入の中身は、推移の区切りも条件に入れる
  const withBucket = params && `${params}&bucket=${bucket}`;
  const { data, error, loading } = useCachedData<Ga4>(withBucket && `${endpoint}?${withBucket}`, lastResults, reloads);
  const { colors, unselected, toggle, showTotal, setShowTotal } = useSiteSelection(data?.sites);
  const selected = (data?.sites ?? []).filter((s) => !unselected.has(s.site_id));
  const hasCompare = data?.compare != null;
  const tables = { endpoint, query: params, sites: data?.sites ?? [], colors, hasCompare, refresh: reloads };
  // 押したチャネル・参照元/メディアの行（中身のダイアログ）
  const [openFlow, setOpenFlow] = useState<OpenFlow | null>(null);

  return (
    <>
      <PageBar>
        <Ga4Bar
          filter={filter}
          onChange={(next) => setFilter((prev) => ({ ...prev, ...next }))}
          data={data}
          loading={loading}
          onReload={() => setReloads((n) => n + 1)}
        />
      </PageBar>
      <PageBody>
        {/* 題は、ヘッダーのメニューでどの画面かわかるので画面には出さず、読み上げ用だけにする */}
        <h1 className="sr-only">GA4</h1>

        {error && <Notice>{error}</Notice>}

        {/* 取っている間は、前の数字はそのまま出し、画面の真ん中に印を出すだけにする */}
        {loading && <LoadingIndicator />}

        {data && (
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
            <Ga4Trend data={data} sites={selected} colors={colors} showTotal={showTotal} bucket={bucket} onBucket={setBucket} />
            <FlowTable
              title="チャネル"
              rows={data.channels}
              data={data}
              colors={colors}
              onOpen={(key) => setOpenFlow({ kind: "channel", key })}
            />
            <FlowTable
              title="参照元/メディア"
              rows={data.source_medium}
              data={data}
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
            open={openFlow}
            colors={colors}
            onClose={() => setOpenFlow(null)}
          />
        )}
      </PageBody>
    </>
  );
}
