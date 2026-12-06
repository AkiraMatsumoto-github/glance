"use client";

import type { ReactNode } from "react";

import { Button } from "@/components/ui/button";
import { Dialog, DialogClose, DialogContent, DialogDescription, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { useData } from "@/lib/use-data";
import { cn } from "@/lib/utils";

// 表の行を押したときに開く、中身のダイアログ（アクセスの UA・ページ・クローラー、GA4 のチャネル・参照元/メディア）。
// url を取り、取っている間は「取得中…」、失敗したら理由を出す。url が null のときは閉じている

// 閉じやすくする作り（2026-12-06 利用者の報告の対応。初めはダイアログ全体をスクロールさせていて、スクロールすると右上の × が
// 流れて消えた。スマホでは画面のほぼ全部を覆い、外を押して閉じることもできなかった）
// - 題と × は上に固定し、中身だけをスクロールする
// - スマホ（640px 未満）は、画面の下に付けて出し、高さは画面の90%まで（上に残る暗い所を押すと閉じる。初めは80%で、
//   もう少し上まで出してよいと利用者の指示。2026-12-06）。下の端に、親指で
//   届く「閉じる」を置く（固定バー・メニューを下に置いたのと同じ考え。screen_design.md §1）
// - PC は、画面の中央に出す（外を押す・Esc でも閉じる）

// 幅。xl は、ページの題とサイトの列を並べる表を入れるとき（GA4 の流入の中身）
const SIZES = { md: "sm:max-w-2xl", lg: "sm:max-w-3xl", xl: "sm:max-w-5xl" } as const;
// スマホでは、画面の下に付ける
const SHEET =
  "max-sm:top-auto max-sm:bottom-0 max-sm:left-0 max-sm:max-h-[90dvh] max-sm:max-w-none max-sm:translate-x-0 max-sm:translate-y-0 max-sm:rounded-b-none";

export function DataDialog<T>({
  url,
  size,
  title,
  description,
  onClose,
  children,
}: {
  url: string | null;
  size: keyof typeof SIZES;
  title: (data: T | undefined) => string; // 取り終えるまでは data が undefined
  description: (data: T | undefined) => string;
  onClose: () => void;
  children: (data: T) => ReactNode;
}) {
  const result = useData<T>(url);
  const data = result?.data;
  return (
    <Dialog open={url !== null} onOpenChange={(next) => !next && onClose()}>
      <DialogContent className={cn("flex max-h-[85vh] flex-col gap-0 p-0", SIZES[size], SHEET)}>
        {/* × は DialogContent の右上（題の右。中身と一緒に流れない） */}
        <DialogHeader className="border-b p-4 pr-12">
          <DialogTitle className="break-all">{title(data)}</DialogTitle>
          <DialogDescription>{description(data)}</DialogDescription>
        </DialogHeader>
        <div className="grid min-h-0 gap-4 overflow-y-auto overscroll-contain p-4">
          {result === null ? (
            <p className="py-6 text-center text-ink-3">取得中…</p>
          ) : result.error ? (
            <p className="py-6 text-ink-2">{result.error}</p>
          ) : (
            data !== undefined && children(data)
          )}
        </div>
        <div className="border-t p-3 sm:hidden">
          <DialogClose render={<Button variant="outline" className="w-full" />}>閉じる</DialogClose>
        </div>
      </DialogContent>
    </Dialog>
  );
}

// ダイアログの中の1つのまとまり（見出しと中身）。controls は見出しの右に置く
export function DialogBlock({ title, controls, children }: { title: string; controls?: ReactNode; children: ReactNode }) {
  return (
    <div className="space-y-2">
      <div className="flex flex-wrap items-center gap-3">
        <h3 className="text-sm font-medium">{title}</h3>
        {controls && <div className="ml-auto">{controls}</div>}
      </div>
      {children}
    </div>
  );
}
