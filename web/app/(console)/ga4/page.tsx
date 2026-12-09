import { GA4_PATHS } from "@/components/app-header";
import { Ga4View } from "@/components/ga4/ga4-view";

// GA4 のレポート（docs/01_design/screen_design.md §10）。取り込んで貯めた GA4 の数字（/api/ga4）
export default function Ga4Page() {
  return <Ga4View endpoint="/api/ga4" paths={GA4_PATHS} />;
}
