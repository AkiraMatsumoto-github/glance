import { AccessView } from "@/components/access/access-view";

// アクセス（docs/01_design/screen_design.md §9）のデモ。本物（/access）と同じ画面で、ダミーの数字（/api/demo/access）を出す
export default function DemoAccessPage() {
  return <AccessView endpoint="/api/demo/access" />;
}
