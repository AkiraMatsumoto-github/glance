"use client";

import { useState } from "react";

import { ImportNotices } from "@/components/import-notices";
import { LoadingIndicator } from "@/components/loading-indicator";
import { Notice } from "@/components/notice";
import { PageBar, PageBody } from "@/components/page-bar";
import { usePeriodFilter } from "@/components/period-bar";
import { useSiteSelection } from "@/components/site-selection";
import { PostDialog } from "@/components/sns/post-dialog";
import { PostsTable } from "@/components/sns/posts-table";
import { DEFAULT_FILTER, SnsBar, readSnsFilter, snsUrl } from "@/components/sns/sns-bar";
import { SnsCards } from "@/components/sns/sns-cards";
import { SnsTrend } from "@/components/sns/sns-trend";
import { useSync } from "@/lib/sync";
import type { Sns } from "@/lib/types";
import { useCachedData } from "@/lib/use-data";

// 最後に取った結果（URL ごと）。ほかの画面から戻ったときや条件を変えたときに、取り終えるまでの間これを出す
const lastResults = new Map<string, Sns>();

// SNS の画面の中身（docs/01_design/sns_design.md §3）。開いたとき・条件を変えたとき・「更新」を押したとき・
// 画面を開いたときの取り込み（Buffer）が終わったときに取る。
// 本物（/api/sns）とデモ（/api/demo/sns）で共通にし、取り元だけを変える（デモでは取り込まない）。
// 条件（期間・比べる・すべて/X/Threads）はブラウザに保存し、画面を移っても読み込み直しても前の条件で開く（lib/stored.ts）
export function SnsView({ endpoint }: { endpoint: string }) {
  // 画面の条件。読み込み直した直後（保存した条件をまだ読めていない間）は ready が false で、数字を取らない
  const { filter, ready, change } = usePeriodFilter(`filter:${endpoint}`, readSnsFilter, DEFAULT_FILTER);
  // Buffer の取り込みだけを見る
  const sync = useSync(["buffer"]);
  const { data, error, loading } = useCachedData<Sns>(ready ? snsUrl(endpoint, filter) : null, lastResults, sync.refresh);
  const { colors, unselected, toggle, showTotal, setShowTotal } = useSiteSelection(data?.sites);
  const selected = (data?.sites ?? []).filter((s) => !unselected.has(s.site_id));
  const hasCompare = data?.compare != null;
  const [open, setOpen] = useState<string | null>(null);

  return (
    <>
      {/* 条件と「更新」は固定バーに置き、スクロールしても常に出す（screen_design.md §1） */}
      <PageBar>
        <SnsBar
          filter={filter}
          onChange={change}
          data={data}
          loading={loading}
          syncing={sync.running}
          // 貯めた数を読み直し、今日まだ取り終えていない Buffer の取り込み（失敗したままのものなど）も頼む
          onReload={sync.reload}
        />
      </PageBar>
      <PageBody>
        {/* 題は、ヘッダーのメニューでどの画面かわかるので画面には出さず、読み上げ用だけにする */}
        <h1 className="sr-only">SNS</h1>

        {error && <Notice>{error}</Notice>}

        {/* 取っている間は、前の数字はそのまま出し、画面の真ん中に印を出すだけにする */}
        {loading && <LoadingIndicator />}

        {data && (
          <ImportNotices
            source="Buffer"
            empty="Buffer と連携しているサイトがありません。設定で連携してください。"
            hasSites={data.sites.length > 0}
            imported={data.data_until !== null}
            running={sync.running}
            schedule="1日1回"
          />
        )}

        {data && data.sites.length > 0 && (
          <div className="space-y-5">
            <SnsCards
              sites={data.sites}
              selected={selected}
              colors={colors}
              hasCompare={hasCompare}
              onToggle={toggle}
              showTotal={showTotal}
              onToggleTotal={setShowTotal}
            />
            <SnsTrend sites={selected} colors={colors} showTotal={showTotal} hasCompare={hasCompare} />
            <PostsTable sites={selected} colors={colors} showNetwork={data.network === "all"} onOpen={setOpen} />
          </div>
        )}

        <PostDialog endpoint={endpoint} open={open} colors={colors} onOpen={setOpen} onClose={() => setOpen(null)} />
      </PageBody>
    </>
  );
}
