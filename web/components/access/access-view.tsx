"use client";

import { useState } from "react";

import { AccessBar, type AccessFilter, DEFAULT_ACCESS_FILTER, accessQuery } from "@/components/access/access-bar";
import { AccessCards } from "@/components/access/access-cards";
import { AccessChart } from "@/components/access/access-chart";
import { AgentTable, PageTable } from "@/components/access/access-tables";
import { CrawlerDialog, CrawlerTable } from "@/components/access/crawler-table";
import { ItemDialog, type OpenItem } from "@/components/access/item-dialog";
import { LoadingIndicator } from "@/components/loading-indicator";
import { Notice } from "@/components/notice";
import { CONTROL, PageBar, PageBody } from "@/components/page-bar";
import { EmptySites, useSiteSelection } from "@/components/site-selection";
import { useSync } from "@/lib/sync";
import type { Access, AccessCrawlers, AccessSiteDetail } from "@/lib/types";
import { useCachedData } from "@/lib/use-data";

// 最後に取った結果（URL ごと）。ほかの画面から戻ったときや条件を変えたときに、取り終えるまでの間これを出す
const lastResults = new Map<string, Access>();
const lastDetails = new Map<string, AccessSiteDetail>();
const lastCrawlers = new Map<string, AccessCrawlers>();

// アクセスの画面の中身（docs/01_design/screen_design.md §9）。上で全サイトの様子（カード・推移）を見て、
// 下で1つのサイトの内訳（UA・ページ）を見る。本物（/api/access）とデモ（/api/demo/access）で共通にし、取り元だけを変える。
// 開いたとき・条件を変えたとき・「更新」を押したとき・取り込みが終わったときに取る。「更新」は取り込みも頼む
export function AccessView({ endpoint }: { endpoint: string }) {
  const [filter, setFilter] = useState<AccessFilter>(DEFAULT_ACCESS_FILTER);
  const [reloads, setReloads] = useState(0);
  // Cloudflare の取り込みだけを見る
  const sync = useSync(["cloudflare"]);
  // 「更新」を押した回数と、取り込みが終わった回数。どちらかが増えたら取り直す
  const refresh = reloads + sync.finished;
  const query = accessQuery(filter);
  const overview = useCachedData<Access>(`${endpoint}?${query}`, lastResults, refresh);
  const data = overview.data;
  const { colors, unselected, toggle, showTotal, setShowTotal } = useSiteSelection(data?.sites);
  const selected = (data?.sites ?? []).filter((s) => !unselected.has(s.site_id));
  const hasCompare = data?.compare != null;

  // 内訳を見るサイト。初めは先頭のサイト
  const [chosenSite, setChosenSite] = useState<number | null>(null);
  const siteId = chosenSite ?? data?.sites[0]?.site_id ?? null;
  const siteUrl = siteId === null ? null : `${endpoint}/sites/${siteId}`;
  const detail = useCachedData<AccessSiteDetail>(siteUrl && `${siteUrl}?${query}`, lastDetails, refresh);
  const [openItem, setOpenItem] = useState<OpenItem | null>(null);
  // クローラー（運営会社ごと×全サイト）と、押したクローラーの行
  const crawlers = useCachedData<AccessCrawlers>(`${endpoint}/crawlers?${query}`, lastCrawlers, refresh);
  const [openCrawler, setOpenCrawler] = useState<string | null>(null);

  const loading = overview.loading || detail.loading || crawlers.loading;
  const error = overview.error ?? detail.error ?? crawlers.error;

  return (
    <>
      <PageBar>
        <AccessBar
          filter={filter}
          onChange={(next) => setFilter((prev) => ({ ...prev, ...next }))}
          data={data}
          loading={loading}
          syncing={sync.running}
          onReload={() => {
            // 貯めた数を読み直し、取り込みも頼む（前に取ってから10分たっていれば取り、終わるとまた読み直す）
            setReloads((n) => n + 1);
            sync.request();
          }}
        />
      </PageBar>
      <PageBody>
        {/* 題は、ヘッダーのメニューでどの画面かわかるので画面には出さず、読み上げ用だけにする */}
        <h1 className="sr-only">アクセス</h1>

        {error && <Notice>{error}</Notice>}

        {/* 取っている間は、前の数字はそのまま出し、画面の真ん中に印を出すだけにする */}
        {loading && <LoadingIndicator />}

        {/* 本物で、まだ連携していないとき・まだ取り込んでいないとき（デモは、いつも数字がある） */}
        {data && data.sites.length === 0 && (
          <EmptySites>Cloudflare と連携しているサイトがありません。サイト設定で連携してください。</EmptySites>
        )}
        {data && data.sites.length > 0 && data.fetched_at === null && (
          <Notice kind="warning">
            {sync.running
              ? "Cloudflare の数字を取り込んでいます。終わると出ます。"
              : "まだ Cloudflare の数字がありません。ログイン中に画面を開くと取り込みます。"}
          </Notice>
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
              <CrawlerTable data={crawlers.data} colors={colors} hasCompare={hasCompare} onOpen={setOpenCrawler} />
            )}

            <div className="flex flex-wrap items-center gap-3 pt-2">
              <h2 className="text-base font-medium">サイト別</h2>
              <label className="flex items-center gap-2 text-ink-2">
                <span>サイト</span>
                <select
                  aria-label="表示するサイト"
                  className={CONTROL}
                  value={siteId ?? ""}
                  onChange={(e) => {
                    setChosenSite(Number(e.target.value));
                    setOpenItem(null);
                  }}
                >
                  {data.sites.map((s) => (
                    <option key={s.site_id} value={s.site_id}>
                      {s.name}
                    </option>
                  ))}
                </select>
              </label>
            </div>

            {detail.data && (
              <>
                <AgentTable rows={detail.data.agents} hasCompare={hasCompare} onOpen={(kind, value) => setOpenItem({ kind, value })} />
                <PageTable rows={detail.data.pages} onOpen={(kind, value) => setOpenItem({ kind, value })} />
              </>
            )}
          </div>
        )}

        <CrawlerDialog endpoint={endpoint} query={query} open={openCrawler} colors={colors} onClose={() => setOpenCrawler(null)} />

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
