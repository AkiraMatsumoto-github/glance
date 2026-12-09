"use client";

import { useRouter } from "next/navigation";

import { Segmented } from "@/components/segmented";

// GA4 の［リアルタイム｜レポート］（docs/01_design/screen_design.md §1。2026-12-09 利用者の決定で、メニューのリアルタイムと
// GA4 を1つにまとめた）。メニューの「GA4」の2つの画面（リアルタイムとレポート）を移る。形と位置は SEO の［Google｜Bing］と
// 同じ（固定バーの左端）。どちらを開いたかはメニューが覚え、次に「GA4」を押すとその画面を開く（app-header.tsx の HeaderNav）

type Ga4Screen = "realtime" | "report";

// 2つの画面の道。本物とデモで違う（app-header.tsx の GA4_PATHS・DEMO_GA4_PATHS）
export type Ga4Paths = Record<Ga4Screen, string>;

const SCREENS: { value: Ga4Screen; label: string }[] = [
  { value: "realtime", label: "リアルタイム" },
  { value: "report", label: "レポート" },
];

export function Ga4Switch({ value, paths }: { value: Ga4Screen; paths: Ga4Paths }) {
  const router = useRouter();
  return <Segmented label="GA4 の画面" options={SCREENS} value={value} onChange={(screen) => router.push(paths[screen])} />;
}
