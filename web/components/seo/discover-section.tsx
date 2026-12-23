import { DailySection } from "@/components/seo/daily-section";
import { RankingTable } from "@/components/seo/ranking-table";
import { TotalStats } from "@/components/seo/seo-cards";
import { CARD } from "@/components/selectable-card";
import { SelectPrompt } from "@/components/site-selection";
import { addTotals } from "@/lib/seo-metrics";
import type { SeoSite } from "@/lib/types";

// Google の画面の下に置く、Discover のカード・日ごとの推移・ページ（docs/01_design/screen_design.md §7）。
// 検索の数字とは足さない。サイトの選択と期間は、上の検索と同じものが効く。掲載順位とクエリは無い
export function DiscoverSection({
  sites,
  colors,
  showTotal,
  hasCompare,
}: {
  sites: SeoSite[]; // 選んだサイト
  colors: Map<number, string>;
  showTotal: boolean;
  hasCompare: boolean;
}) {
  const found = sites.flatMap((s) => (s.discover ? [{ site_id: s.site_id, name: s.name, ...s.discover }] : []));
  const total = addTotals(found.map((s) => s.totals));
  const before = hasCompare ? addTotals(found.flatMap((s) => s.compare_totals ?? [])) : null;

  return (
    <>
      <section className={CARD}>
        <div className="flex flex-wrap items-baseline gap-x-3 gap-y-1 px-5 pt-5">
          <h2 className="text-base font-medium">Discover</h2>
          <span className="text-xs text-ink-3">選んだ {sites.length} サイト</span>
        </div>
        {sites.length === 0 ? (
          <SelectPrompt />
        ) : (
          <div className="flex flex-wrap items-start gap-x-10 gap-y-3 px-5 pt-3 pb-5">
            <TotalStats total={total} before={before} />
          </div>
        )}
      </section>

      {/* 表示が無い期間は、カード（0）だけにする */}
      {total.impressions > 0 && (
        <>
          <DailySection
            title="Discover の日ごとの推移"
            metrics={["clicks", "impressions", "ctr"]}
            sites={found}
            colors={colors}
            showTotal={showTotal}
            hasCompare={hasCompare}
          />
          <RankingTable kind="discover" sites={sites} colors={colors} hasCompare={hasCompare} />
        </>
      )}
    </>
  );
}
