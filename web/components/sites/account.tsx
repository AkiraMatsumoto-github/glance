"use client";

import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";

import { Button } from "@/components/ui/button";
import { api } from "@/lib/api";
import type { Me } from "@/lib/types";

// ログイン中のアカウントと「ログアウト」（docs/01_design/screen_design.md §4）。初めはヘッダーの右にあり、メニューの横幅を
// 取っていたので、設定の画面に移した（2026-12-01 利用者の決定）。メールアドレスは固定バーの左、「ログアウト」はサイトの表の
// 下の右端（固定バーでは、ほかの操作と並んで押し間違えやすいため）

export function SignedInAs() {
  const [me, setMe] = useState<Me | null>(null);

  useEffect(() => {
    api<Me>("/api/me").then(setMe, () => undefined);
  }, []);

  return me && <span className="min-w-0 truncate text-sm text-ink-3">{me.email} でログイン中</span>;
}

export function LogoutButton() {
  const router = useRouter();

  async function logout() {
    await api("/api/auth/logout", { method: "POST" }).catch(() => undefined);
    router.replace("/login");
  }

  return (
    // 控えめなボタン（枠なし。docs/01_design/design_guideline.md）
    <Button variant="ghost" size="sm" onClick={logout}>
      ログアウト
    </Button>
  );
}
