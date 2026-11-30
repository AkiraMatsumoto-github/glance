import type { Metadata } from "next";
import { IBM_Plex_Sans_JP } from "next/font/google";
import "./globals.css";

// 書体は IBM Plex Sans JP（docs/01_design/design_guideline.md §3）。ビルドのときに取り込み、自前で配信する
const plex = IBM_Plex_Sans_JP({
  weight: ["400", "500", "600"],
  subsets: ["latin"],
  display: "swap",
  variable: "--font-plex",
});

export const metadata: Metadata = {
  title: "Glance",
  description: "GA4・Search Console・Bing のデータを AI と分析する",
  robots: { index: false, follow: false },
  // ファビコン。Google の同意画面と同じ Glance のロゴ（public/logo.svg と logo.png。docs/01_design/screen_design.md §8）。
  // 2026-11-30 利用者の決定。初めは Next.js の最初のアイコン（app/favicon.ico）のままだった
  icons: {
    icon: [
      { url: "/logo.svg", type: "image/svg+xml" },
      { url: "/logo.png", type: "image/png", sizes: "120x120" },
    ],
    apple: "/logo.png",
  },
};

export default function RootLayout({ children }: LayoutProps<"/">) {
  return (
    <html lang="ja" className={`${plex.variable} h-full antialiased`}>
      <body className="flex min-h-full flex-col">{children}</body>
    </html>
  );
}
