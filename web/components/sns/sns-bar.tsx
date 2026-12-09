"use client";

import {
  DATE_PERIODS,
  DEFAULT_DATE_FILTER,
  type DateFilter,
  DatePeriodBar,
  dateParams,
  readDateFilter,
} from "@/components/date-period-bar";
import { FilterSelect } from "@/components/period-bar";
import { storedChoice } from "@/lib/stored";
import type { Sns, SnsNetworkFilter } from "@/lib/types";

// SNS の画面の固定バーの中身（docs/01_design/sns_design.md §3）。期間・比べる・「更新」は SEO・GA4 と共通の DatePeriodBar。
// SNS（すべて・X・Threads）は、フィルターの中に比べる期間と並べる（2026-12-09 利用者の決定。初めは固定バーの左端の切り替えだった）

type SnsFilter = DateFilter & { network: SnsNetworkFilter };

export const DEFAULT_FILTER: SnsFilter = { ...DEFAULT_DATE_FILTER, network: "all" };

const NETWORKS: { value: SnsNetworkFilter; label: string }[] = [
  { value: "all", label: "すべて" },
  { value: "x", label: "X" },
  { value: "threads", label: "Threads" },
];

// 保存した条件を読む（lib/stored.ts。画面を移っても、読み込み直しても、前の条件で開く）
export function readSnsFilter(stored: Record<string, unknown>): SnsFilter {
  return {
    ...readDateFilter(stored, DATE_PERIODS, DEFAULT_FILTER),
    network: storedChoice(stored.network, NETWORKS.map((n) => n.value), DEFAULT_FILTER.network),
  };
}

// 取る URL。指定の期間は、始まりと終わりがそろうまで取らない（null）
export function snsUrl(endpoint: string, filter: SnsFilter): string | null {
  const params = dateParams(filter);
  if (params === null) return null;
  params.set("network", filter.network);
  return `${endpoint}?${params}`;
}

export function SnsBar({
  filter,
  onChange,
  data,
  loading,
  syncing,
  onReload,
}: {
  filter: SnsFilter;
  onChange: (next: Partial<SnsFilter>) => void;
  data: Sns | null;
  loading: boolean;
  syncing: boolean; // Buffer の取り込みが動いているか（デモでは出さない）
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
      filters={<FilterSelect label="SNS" value={filter.network} options={NETWORKS} onChange={(network) => onChange({ network })} />}
    />
  );
}
