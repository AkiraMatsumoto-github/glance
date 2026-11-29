import { AccessView } from "@/components/access/access-view";

// アクセス（docs/01_design/screen_design.md §9）のデモ。Cloudflare のリクエストの数字の見た目を、ダミーの数字で先に作る
export default function DemoAccessPage() {
  return <AccessView endpoint="/api/demo/access" />;
}
