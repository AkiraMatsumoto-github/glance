import { AccessView } from "@/components/access/access-view";

// アクセス（docs/01_design/screen_design.md §9）。取り込んで貯めた Cloudflare のリクエストの数字（/api/access）
export default function AccessPage() {
  return <AccessView endpoint="/api/access" />;
}
