import { GA4_PATHS } from "@/components/app-header";
import { RealtimeView } from "@/components/realtime/realtime-view";

// GA4 のリアルタイム（docs/01_design/screen_design.md §3）。ログインした人の GA4 の数字。ログインした後に最初に開く画面
export default function RealtimePage() {
  return <RealtimeView endpoint="/api/realtime" paths={GA4_PATHS} />;
}
