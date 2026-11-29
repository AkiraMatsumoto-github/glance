"use client";

import { useState } from "react";

import { AccessBar, type AccessFilter, DEFAULT_ACCESS_FILTER, accessQuery } from "@/components/access/access-bar";
import { AccessCards } from "@/components/access/access-cards";
import { AccessChart } from "@/components/access/access-chart";
import { AgentTable, IpTable, PageTable } from "@/components/access/access-tables";
import { CrawlerDialog, CrawlerTable } from "@/components/access/crawler-table";
import { ItemDialog, type OpenItem } from "@/components/access/item-dialog";
import { LoadingIndicator } from "@/components/loading-indicator";
import { Notice } from "@/components/notice";
import { PageBar, PageBody } from "@/components/page-bar";
import { useSiteSelection } from "@/components/site-selection";
import type { Access, AccessCrawlers, AccessSiteDetail } from "@/lib/types";
import { useCachedData } from "@/lib/use-data";

// 最後に取った結果（URL ごと）。ほかの画面から戻ったときや条件を変えたときに、取り終えるまでの間これを出す
const lastResults = new Map<string, Access>();
const lastDetails = new Map<string, AccessSiteDetail>();
const lastCrawlers = new Map<string, AccessCrawlers>();

const CONTROL = "h-8 rounded-md border border-input bg-surface px-2 text-sm";

// アクセスの画面の中身（docs/01_design/screen_design.md §9）。上で全サイトの様子（カード・推移）を見て、
// 下で1つのサイトの内訳（UA・IP・ページ）を見る。いまはデモ（/api/demo/access）だけ。
// 開いたとき・条件を変えたとき・「更新」を押したときに取る
export function AccessView({ endpoint }: { endpoint: string }) {
  const [filter, setFilter] = useState<AccessFilter>(DEFAULT_ACCESS_FILTER);
  const [refresh, setRefresh] = useState(0);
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
          onReload={() => setRefresh((n) => n + 1)}
        />
      </PageBar>
      <PageBody>
        {/* 題は、ヘッダーのメニューでどの画面かわかるので画面には出さず、読み上げ用だけにする */}
        <h1 className="sr-only">アクセス</h1>

        {error && <Notice>{error}</Notice>}

        {/* 取っている間は、前の数字はそのまま出し、画面の真ん中に印を出すだけにする */}
        {loading && <LoadingIndicator />}

        {data && (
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
                <IpTable rows={detail.data.ips} hasCompare={hasCompare} onOpen={(kind, value) => setOpenItem({ kind, value })} />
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
            hourly={data?.bucket === "hour"}
            open={openItem}
            onOpen={setOpenItem}
            onClose={() => setOpenItem(null)}
          />
        )}
      </PageBody>
    </>
  );
}
