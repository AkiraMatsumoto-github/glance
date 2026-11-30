import { Ga4View } from "@/components/ga4/ga4-view";

// GA4（docs/01_design/screen_design.md §6・§10）のデモ。ダミーの数字（/api/demo/ga4。DB・Google・利用者のデータには触れない）を出す
export default function DemoGa4Page() {
  return <Ga4View endpoint="/api/demo/ga4" />;
}
