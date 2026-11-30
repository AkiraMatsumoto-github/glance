"use client";

import type { ReactNode } from "react";

import { Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { useData } from "@/lib/use-data";
import { cn } from "@/lib/utils";

// 表の行を押したときに開く、中身のダイアログ（アクセスの UA・ページ・クローラー、GA4 のチャネル・参照元/メディア）。
// url を取り、取っている間は「取得中…」、失敗したら理由を出す。url が null のときは閉じている

// 幅。xl は、ページの題とサイトの列を並べる表を入れるとき（GA4 の流入の中身）
const SIZES = { md: "sm:max-w-2xl", lg: "sm:max-w-3xl", xl: "sm:max-w-5xl" } as const;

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
      <DialogContent className={cn("max-h-[85vh] overflow-y-auto", SIZES[size])}>
        <DialogHeader>
          <DialogTitle className="break-all">{title(data)}</DialogTitle>
          <DialogDescription>{description(data)}</DialogDescription>
        </DialogHeader>
        {result === null ? (
          <p className="py-6 text-center text-ink-3">取得中…</p>
        ) : result.error ? (
          <p className="py-6 text-ink-2">{result.error}</p>
        ) : (
          data !== undefined && children(data)
        )}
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
