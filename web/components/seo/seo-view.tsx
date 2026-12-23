"use client";

import { ImportNotices } from "@/components/import-notices";
import { LoadingIndicator } from "@/components/loading-indicator";
import { Notice } from "@/components/notice";
import { PageBar, PageBody } from "@/components/page-bar";
import { usePeriodFilter } from "@/components/period-bar";
import { DailySection } from "@/components/seo/daily-section";
import { DiscoverSection } from "@/components/seo/discover-section";
import { IndexSection } from "@/components/seo/index-section";
import { RankingTable } from "@/components/seo/ranking-table";
import { DEFAULT_FILTER, SeoBar, readSeoFilter, seoUrl } from "@/components/seo/seo-bar";
import { SeoCards } from "@/components/seo/seo-cards";
import { useSiteSelection } from "@/components/site-selection";
import { useSync } from "@/lib/sync";
import type { SeoMetric } from "@/lib/seo-metrics";
import type { Seo, SeoEngine } from "@/lib/types";
import { useCachedData } from "@/lib/use-data";

// 最後に取った結果（URL ごと）。ほかの画面から戻ったときや条件を変えたときに、取り終えるまでの間これを出す
const lastResults = new Map<string, Seo>();

const ENGINE_LABELS: Record<SeoEngine, string> = { google: "Search Console", bing: "Bing" };
// 日ごとの推移の指標。Bing は日ごとの掲載順位がなく、クリックと表示回数だけ（CTR も出さない）
const DAILY_METRICS: Record<SeoEngine, SeoMetric[]> = {
  google: ["clicks", "impressions", "ctr", "position"],
  bing: ["clicks", "impressions"],
};

// SEO の画面の中身（docs/01_design/screen_design.md §7）。開いたとき・条件を変えたとき・「更新」を押したとき・
// 画面を開いたときの取り込みが終わったときに取る。
// 本物（/api/seo）とデモ（/api/demo/seo）で共通にし、取り元だけを変える（デモでは取り込まない）。
// 条件（期間・比べる・Google/Bing）はブラウザに保存し、画面を移っても読み込み直しても前の条件で開く（lib/stored.ts）
export function SeoView({ endpoint }: { endpoint: string }) {
  // 画面の条件。読み込み直した直後（保存した条件をまだ読めていない間）は ready が false で、数字を取らない
  const { filter, ready, change } = usePeriodFilter(`filter:${endpoint}`, readSeoFilter, DEFAULT_FILTER);
  // Search Console・Bing の取り込みだけを見る（Cloudflare の取り込みでは「取り込み中」を出さず、読み直さない）
  const sync = useSync(["gsc", "bing"]);
  const { data, error, loading } = useCachedData<Seo>(ready ? seoUrl(endpoint, filter) : null, lastResults, sync.refresh);
  const { colors, unselected, toggle, showTotal, setShowTotal } = useSiteSelection(data?.sites);
  const selected = (data?.sites ?? []).filter((s) => !unselected.has(s.site_id));
  const hasCompare = data?.compare != null;

  return (
    <>
      {/* 条件と「更新」は固定バーに置き、スクロールしても常に出す（screen_design.md §1・§7） */}
      <PageBar>
        <SeoBar
          filter={filter}
          onChange={change}
          data={data}
          loading={loading}
          syncing={sync.running}
          // 貯めた数を読み直し、取り終えていない Search Console・Bing の取り込みも頼む（失敗したまま・前の成功から1時間たったもの）
          onReload={sync.reload}
        />
      </PageBar>
      <PageBody>
        {/* 題は、ヘッダーのメニューでどの画面かわかるので画面には出さず、読み上げ用だけにする */}
        <h1 className="sr-only">SEO</h1>

        {error && <Notice>{error}</Notice>}

        {/* 取っている間は、前の数字はそのまま出し、画面の真ん中に印を出すだけにする */}
        {loading && <LoadingIndicator />}

        {data && (
          <ImportNotices
            source={ENGINE_LABELS[data.engine]}
            empty={`${ENGINE_LABELS[data.engine]} と連携しているサイトがありません。設定で連携してください。`}
            hasSites={data.sites.length > 0}
            imported={data.data_until !== null}
            running={sync.running}
            schedule="1日1回"
          />
        )}

        {data && data.sites.length > 0 && (
          <div className="space-y-5">
            <SeoCards
              engine={data.engine}
              sites={data.sites}
              selected={selected}
              colors={colors}
              hasCompare={hasCompare}
              onToggle={toggle}
              showTotal={showTotal}
              onToggleTotal={setShowTotal}
            />

            <DailySection
              title="日ごとの推移"
              metrics={DAILY_METRICS[data.engine]}
              sites={selected}
              colors={colors}
              showTotal={showTotal}
              hasCompare={hasCompare}
            />

            {/* インデックス（Google は検索に出たページ、Bing はインデックス数）とサイトマップ。日ごとの推移のすぐ下 */}
            <IndexSection engine={data.engine} sites={selected} colors={colors} />

            {/* Bing のクエリは今は取らない（data_sources.md §4） */}
            {data.engine === "google" && <RankingTable kind="query" sites={selected} colors={colors} hasCompare={hasCompare} />}
            <RankingTable kind="page" sites={selected} colors={colors} hasCompare={hasCompare} />

            {data.engine === "google" && (
              <DiscoverSection sites={selected} colors={colors} showTotal={showTotal} hasCompare={hasCompare} />
            )}
          </div>
        )}
      </PageBody>
    </>
  );
}
