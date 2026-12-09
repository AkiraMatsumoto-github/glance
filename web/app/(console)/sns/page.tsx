import { SnsView } from "@/components/sns/sns-view";

// SNS（docs/01_design/sns_design.md §3）。数字は、Buffer から取り込んだ投稿と GA4 の流入（/api/sns）
export default function SnsPage() {
  return <SnsView endpoint="/api/sns" />;
}
