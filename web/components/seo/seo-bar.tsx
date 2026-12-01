"use client";

import { DATE_PERIODS, DEFAULT_DATE_FILTER, type DateFilter, DatePeriodBar, dateParams } from "@/components/date-period-bar";
import { Segmented } from "@/components/segmented";
import type { Seo, SeoEngine } from "@/lib/types";

// SEO の画面の固定バーの中身（docs/01_design/screen_design.md §1・§7）。左端に Google/Bing、あとは GA4 と共通の DatePeriodBar

export type SeoFilter = DateFilter & { engine: SeoEngine };

export const DEFAULT_FILTER: SeoFilter = { ...DEFAULT_DATE_FILTER, engine: "google" };

// 取る URL。指定の期間は、始まりと終わりがそろうまで取らない（null）
export function seoUrl(endpoint: string, filter: SeoFilter): string | null {
  const params = dateParams(filter);
  if (params === null) return null;
  params.set("engine", filter.engine);
  return `${endpoint}?${params}`;
}

export function SeoBar({
  filter,
  onChange,
  data,
  loading,
  syncing,
  onReload,
}: {
  filter: SeoFilter;
  onChange: (next: Partial<SeoFilter>) => void;
  data: Seo | null;
  loading: boolean;
  syncing: boolean;
  onReload: () => void;
}) {
  return (
    <DatePeriodBar
      filter={filter}
      periods={DATE_PERIODS}
      onChange={onChange}
      data={data}
      loading={loading}
      syncing={syncing}
      onReload={onReload}
      leading={
        <Segmented
          label="検索エンジン"
          options={[
            { value: "google", label: "Google" },
            { value: "bing", label: "Bing" },
          ]}
          value={filter.engine}
          onChange={(engine) => onChange({ engine })}
        />
      }
    />
  );
}
