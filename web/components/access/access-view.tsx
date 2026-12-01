"use client";

import { useState } from "react";

import { AccessBar, DEFAULT_ACCESS_FILTER, accessQuery, readAccessFilter } from "@/components/access/access-bar";
import { AccessCards } from "@/components/access/access-cards";
import { AccessChart } from "@/components/access/access-chart";
import { AgentTable, PageTable } from "@/components/access/access-tables";
import { CrawlerDialog, CrawlerTable } from "@/components/access/crawler-table";
import { ItemDialog, type OpenItem } from "@/components/access/item-dialog";
import { ImportNotices } from "@/components/import-notices";
import { LoadingIndicator } from "@/components/loading-indicator";
import { Notice } from "@/components/notice";
import { LabeledSelect, PageBar, PageBody } from "@/components/page-bar";
import { useSiteSelection } from "@/components/site-selection";
import { useStored } from "@/lib/stored";
import { useSync } from "@/lib/sync";
import type { Access, AccessCrawlers, AccessSiteDetail } from "@/lib/types";
import { useCachedData } from "@/lib/use-data";

// 最後に取った結果（URL ごと）。ほかの画面から戻ったときや条件を変えたときに、取り終えるまでの間これを出す
const lastResults = new Map<string, Access>();
const lastDetails = new Map<string, AccessSiteDetail>();
const lastCrawlers = new Map<string, AccessCrawlers>();

// アクセスの画面の中身（docs/01_design/screen_design.md §9）。上で全サイトの様子（カード・推移）を見て、
// 下で1つのサイトの内訳（UA・ページ）を見る。本物（/api/access）とデモ（/api/demo/access）で共通にし、取り元だけを変える。
// 開いたとき・条件を変えたとき・「更新」を押したとき・取り込みが終わったときに取る。「更新」は取り込みも頼む。
// 条件（期間・比べる）はブラウザに保存し、画面を移っても読み込み直しても前の条件で開く（lib/stored.ts）
export function AccessView({ endpoint }: { endpoint: string }) {
  // 保存した条件。読み込み直した直後（まだ読めていない間）は null で、数字を取らない
  const [stored, setStored] = useStored(`filter:${endpoint}`, readAccessFilter);
  const filter = stored ?? DEFAULT_ACCESS_FILTER;
  // Cloudflare の取り込みだけを見る。「更新」を押したとき・取り込みが終わったときに取り直す
  const sync = useSync(["cloudflare"]);
  const refresh = sync.refresh;
  const query = accessQuery(filter);
  // 条件を読めるまでは取らない（null）
  const when = (url: string | null) => (stored && url);
  const overview = useCachedData<Access>(when(`${endpoint}?${query}`), lastResults, refresh);
  const data = overview.data;
  const { colors, unselected, toggle, showTotal, setShowTotal } = useSiteSelection(data?.sites);
  const selected = (data?.sites ?? []).filter((s) => !unselected.has(s.site_id));
  const hasCompare = data?.compare != null;

  // 内訳を見るサイト。初めは先頭のサイト
  const [chosenSite, setChosenSite] = useState<number | null>(null);
  const siteId = chosenSite ?? data?.sites[0]?.site_id ?? null;
  const siteUrl = siteId === null ? null : `${endpoint}/sites/${siteId}`;
  const detail = useCachedData<AccessSiteDetail>(when(siteUrl && `${siteUrl}?${query}`), lastDetails, refresh);
  const [openItem, setOpenItem] = useState<OpenItem | null>(null);
  // クローラー（運営会社ごと×全サイト。表と押したときの中身は、選んだサイトだけで出す）と、押したクローラーの行
  const crawlers = useCachedData<AccessCrawlers>(when(`${endpoint}/crawlers?${query}`), lastCrawlers, refresh);
  const [openCrawler, setOpenCrawler] = useState<string | null>(null);

  const loading = overview.loading || detail.loading || crawlers.loading;
  const error = overview.error ?? detail.error ?? crawlers.error;

  return (
    <>
      <PageBar>
        <AccessBar
          filter={filter}
          onChange={(next) => setStored({ ...filter, ...next })}
          data={data}
          loading={loading}
          syncing={sync.running}
          // 貯めた数を読み直し、取り終えていない Cloudflare の取り込みも頼む（終わるとまた読み直す）
          onReload={sync.reload}
        />
      </PageBar>
      <PageBody>
        {/* 題は、ヘッダーのメニューでどの画面かわかるので画面には出さず、読み上げ用だけにする */}
        <h1 className="sr-only">アクセス</h1>

        {error && <Notice>{error}</Notice>}

        {/* 取っている間は、前の数字はそのまま出し、画面の真ん中に印を出すだけにする */}
        {loading && <LoadingIndicator />}

        {data && (
          <ImportNotices
            source="Cloudflare"
            empty="Cloudflare と連携しているサイトがありません。設定で連携してください。"
            hasSites={data.sites.length > 0}
            imported={data.fetched_at !== null}
            running={sync.running}
          />
        )}

        {data && data.sites.length > 0 && (
          <div className="space-y-5">
            <div className="space-y-2">
              <AccessCards
                sites={data.sites}
                selected={selected}
                colors={colors}
                hasCompare={hasCompare}
                onToggle={toggle}
                showTotal={showTotal}
                onToggleTotal={setShowTotal}
              />
              <p className="text-xs text-ink-3">回数は Cloudflare の抜き取りからの推計です。チャレンジは出した数で、通ったかはわかりません。</p>
            </div>

            <AccessChart data={data} sites={selected} colors={colors} showTotal={showTotal} />

            {crawlers.data && (
              <CrawlerTable data={crawlers.data} sites={selected} colors={colors} hasCompare={hasCompare} onOpen={setOpenCrawler} />
            )}

            <div className="flex flex-wrap items-center gap-3 pt-2">
              <h2 className="text-base font-medium">サイト別</h2>
              <LabeledSelect
                label="サイト"
                value={String(siteId ?? "")}
                options={data.sites.map((s) => ({ value: String(s.site_id), label: s.name }))}
                onChange={(value) => {
                  setChosenSite(Number(value));
                  setOpenItem(null);
                }}
              />
            </div>

            {detail.data && (
              <>
                <AgentTable rows={detail.data.agents} hasCompare={hasCompare} onOpen={(kind, value) => setOpenItem({ kind, value })} />
                <PageTable rows={detail.data.pages} onOpen={(kind, value) => setOpenItem({ kind, value })} />
              </>
            )}
          </div>
        )}

        <CrawlerDialog
          endpoint={endpoint}
          query={query}
          sites={selected}
          open={openCrawler}
          colors={colors}
          onClose={() => setOpenCrawler(null)}
        />

        {siteUrl && (
          <ItemDialog
            baseUrl={siteUrl}
            query={query}
            bucket={data?.bucket ?? "hour"}
            open={openItem}
            onOpen={setOpenItem}
            onClose={() => setOpenItem(null)}
          />
        )}
      </PageBody>
    </>
  );
}
