import { AppHeader, MAIN } from "@/components/app-header";
import { SyncProvider } from "@/lib/sync";

// ログインした後の画面の共通部分（docs/01_design/screen_design.md §1）。
// 画面を開いたときに、まだの取り込みを API に頼む（SyncProvider）
export default function ConsoleLayout({ children }: { children: React.ReactNode }) {
  return (
    <SyncProvider>
      <AppHeader />
      {/* 幅と余白は、各画面が固定バー（PageBar）と中身（PageBody）で持つ */}
      <main className={MAIN}>{children}</main>
    </SyncProvider>
  );
}
