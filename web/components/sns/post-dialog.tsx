"use client";

import { CountBars } from "@/components/count-bars";
import { DataDialog, DialogBlock } from "@/components/data-dialog";
import { Stat } from "@/components/selectable-card";
import { SiteName } from "@/components/site-name";
import { OPEN_ROW } from "@/components/table-parts";
import { formatDate, formatMinuteSlot, formatNumber } from "@/lib/format";
import { NETWORK_LABELS, firstLine } from "@/lib/sns-metrics";
import type { SnsPost, SnsPostItem } from "@/lib/types";
import { cn } from "@/lib/utils";

// 投稿の行を押したときの中身（docs/01_design/sns_design.md §3）。投稿の全文・数字・記事への流入の日ごとの棒と、
// 同じ記事をもう片方の SNS に送った投稿（押すと、その投稿の中身に移る）

function dayOf(isoDate: string): string {
  return formatDate(isoDate, { weekday: true });
}

// 数字。X はクリック、Threads は引用が加わる（もう片方の SNS には無い）
function PostStats({ post }: { post: SnsPost }) {
  return (
    <div className="flex flex-wrap gap-x-8 gap-y-3">
      <Stat label="表示" value={formatNumber(post.views)} size="sm" />
      <Stat label="いいね" value={formatNumber(post.reactions)} size="sm" />
      <Stat label="返信" value={formatNumber(post.comments)} size="sm" />
      <Stat label="リポスト" value={formatNumber(post.reposts)} size="sm" />
      {post.clicks !== null && <Stat label="クリック" value={formatNumber(post.clicks)} size="sm" />}
      {post.quotes !== null && <Stat label="引用" value={formatNumber(post.quotes)} size="sm" />}
      <Stat label="記事への流入" value={post.inflow === null ? "—" : formatNumber(post.inflow)} size="sm" />
    </div>
  );
}

function Content({ item, color, onOpen }: { item: SnsPostItem; color: string | undefined; onOpen: (postId: string) => void }) {
  const { post, sibling } = item;
  return (
    <div className="min-w-0 space-y-5">
      <div className="flex flex-wrap items-center gap-x-4 gap-y-1 text-sm text-ink-2">
        <span>{formatMinuteSlot(post.sent_at)}</span>
        <SiteName name={item.site_name} color={color} />
        <span>{NETWORK_LABELS[post.network]}</span>
        {post.url && (
          <a href={post.url} target="_blank" rel="noopener noreferrer" className="ml-auto font-medium underline underline-offset-4">
            {NETWORK_LABELS[post.network]} で見る ↗
          </a>
        )}
      </div>

      {/* 本文は文字として出す（HTML として描画しない。screen_design.md §1） */}
      <p className="text-sm break-all whitespace-pre-wrap">{post.text}</p>

      <PostStats post={post} />

      <DialogBlock title="記事への流入（日ごと）">
        {item.inflow_daily === null ? (
          <p className="text-sm text-ink-3">UTM の無い投稿か、GA4 を連携していないサイトなので、数えられません。</p>
        ) : (
          <CountBars
            points={item.inflow_daily.map((d) => ({ time: d.date, count: d.sessions }))}
            slot={dayOf}
            unit="セッション"
            none="流入なし"
          />
        )}
      </DialogBlock>

      {sibling && (
        <DialogBlock title={`同じ記事の ${NETWORK_LABELS[sibling.network]} の投稿`}>
          <button
            type="button"
            className={cn(OPEN_ROW, "w-full rounded-lg border p-3 text-left")}
            onClick={() => onOpen(sibling.id)}
          >
            <PostStats post={sibling} />
          </button>
        </DialogBlock>
      )}
    </div>
  );
}

export function PostDialog({
  endpoint,
  open,
  colors,
  onOpen,
  onClose,
}: {
  endpoint: string; // /api/sns（デモは /api/demo/sns）
  open: string | null; // 開いている投稿の ID
  colors: Map<number, string>;
  onOpen: (postId: string) => void;
  onClose: () => void;
}) {
  return (
    <DataDialog<SnsPostItem>
      url={open ? `${endpoint}/posts/item?${new URLSearchParams({ id: open })}` : null}
      size="lg"
      title={(item) => (item ? firstLine(item.post) : "")}
      description={(item) => (item ? `${NETWORK_LABELS[item.post.network]} の投稿` : "")}
      onClose={onClose}
    >
      {(item) => <Content item={item} color={colors.get(item.site_id)} onOpen={onOpen} />}
    </DataDialog>
  );
}
