import { SnsView } from "@/components/sns/sns-view";

// デモの SNS（docs/01_design/sns_design.md §3、screen_design.md §6）。
// 数字は /api/demo/sns（ダミーだけを返す。DB・Buffer・GA4・利用者のデータには触れない）から取る。
export default function DemoSnsPage() {
  return <SnsView endpoint="/api/demo/sns" />;
}
