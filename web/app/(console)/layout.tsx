import Link from "next/link";

import { AppShell, NAV } from "@/components/app-header";
import { SyncProvider } from "@/lib/sync";

// ログインした後の画面の共通部分（docs/01_design/screen_design.md §1）。
// 画面を開いたときに、まだの取り込みを API に頼む（SyncProvider）。
// ヘッダーは「Glance」とメニューだけ。ログイン中のアカウントと「ログアウト」は、設定の画面に置く（2026-12-01 利用者の決定）
export default function ConsoleLayout({ children }: { children: React.ReactNode }) {
  return (
    <SyncProvider>
      <AppShell
        items={NAV}
        brand={
          <Link href="/" className="text-lg font-semibold tracking-tight">
            Glance
          </Link>
        }
      >
        {children}
      </AppShell>
    </SyncProvider>
  );
}
