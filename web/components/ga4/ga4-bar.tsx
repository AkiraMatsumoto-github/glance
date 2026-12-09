"use client";

import {
  DATE_PERIODS,
  DEFAULT_DATE_FILTER,
  type DateFilter,
  DatePeriodBar,
  dateParams,
  readDateFilter,
} from "@/components/date-period-bar";
import { type Ga4Paths, Ga4Switch } from "@/components/ga4-switch";
import { FilterSelect } from "@/components/period-bar";
import { Checkbox } from "@/components/ui/checkbox";
import { languageOptions } from "@/lib/ga4-metrics";
import { storedFlag, storedText } from "@/lib/stored";
import type { Ga4, Ga4Language, Ga4PeriodName } from "@/lib/types";

// GA4 の画面の固定バーの中身（docs/01_design/screen_design.md §1・§10）。左端にリアルタイムの画面との切り替え
// （SEO の Google/Bing と同じ位置）、期間・比べる・「更新」は SEO と共通の DatePeriodBar。
// 言語と「ランディングページなしを除く」は、フィルターの中に比べる期間と並べる（2026-12-03 利用者の決定）。
// 画面全体（カード・推移・チャネル・内訳・表）に効く

export type Ga4Filter = DateFilter<Ga4PeriodName> & { language: Ga4Language; excludeNoLanding: boolean };

// 期間は、SEO と同じ選び方の前に「今日」（途中。取り直すのは「更新」を押したとき）と「昨日」（丸1日）を足す
// （今日は 2026-12-01 利用者の決定、昨日は 2026-12-03 利用者の依頼）
const GA4_PERIODS: { value: Ga4PeriodName; label: string }[] = [
  { value: "today", label: "今日" },
  { value: "yesterday", label: "昨日" },
  ...DATE_PERIODS,
];

// 期間の初めは7日間（前日までの7日）、言語の初めは日本語（日本語以外には、GA4 が除かないボットが多い）
// （2026-11-30・12-01 利用者の決定）
export const DEFAULT_GA4_FILTER: Ga4Filter = {
  ...DEFAULT_DATE_FILTER,
  period: "last_7_days",
  language: "japanese",
  excludeNoLanding: true,
};

// 保存した条件を読む（lib/stored.ts。画面を移っても、読み込み直しても、前の条件で開く。2026-12-01 利用者の決定）
export function readGa4Filter(stored: Record<string, unknown>): Ga4Filter {
  return {
    ...readDateFilter(stored, GA4_PERIODS, DEFAULT_GA4_FILTER),
    language: storedText(stored.language, DEFAULT_GA4_FILTER.language),
    excludeNoLanding: storedFlag(stored.excludeNoLanding, DEFAULT_GA4_FILTER.excludeNoLanding),
  };
}

// 画面全体の条件の問い合わせ。指定の期間は、始まりと終わりがそろうまで取らない（null）
export function ga4Params(filter: Ga4Filter): URLSearchParams | null {
  const params = dateParams(filter);
  if (params === null) return null;
  params.set("language", filter.language);
  params.set("exclude_no_landing", String(filter.excludeNoLanding));
  return params;
}

export function Ga4Bar({
  filter,
  onChange,
  data,
  loading,
  syncing,
  onReload,
  paths,
}: {
  filter: Ga4Filter;
  onChange: (next: Partial<Ga4Filter>) => void;
  data: Ga4 | null;
  loading: boolean;
  syncing: boolean; // GA4 の取り込みが動いているか（デモでは出さない）
  onReload: () => void;
  paths: Ga4Paths;
}) {
  // 選んでいる言語が、いまの期間に来た言語に無くても選択肢に残す（数字は 0 になる）
  const options = languageOptions(data?.languages ?? []);
  if (!options.some((o) => o.value === filter.language)) options.push({ value: filter.language, label: filter.language });
  return (
    <DatePeriodBar
      filter={filter}
      periods={GA4_PERIODS}
      onChange={onChange}
      data={data}
      loading={loading}
      syncing={syncing}
      onReload={onReload}
      leading={<Ga4Switch value="report" paths={paths} />}
      filters={
        <>
          <FilterSelect label="言語" value={filter.language} options={options} onChange={(language) => onChange({ language })} />
          <label
            className="flex cursor-pointer items-center gap-2 text-ink-2"
            title="ページを見ていないセッション（ランディングページが (not set)）を数えない"
          >
            <Checkbox checked={filter.excludeNoLanding} onCheckedChange={(v) => onChange({ excludeNoLanding: v })} />
            ランディングページなしを除く
          </label>
        </>
      }
    />
  );
}
