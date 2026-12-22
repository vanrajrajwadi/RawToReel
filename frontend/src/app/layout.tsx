import "@fontsource-variable/instrument-sans";
import "@fontsource-variable/jetbrains-mono";
import type { Metadata } from "next";
import Link from "next/link";
import "./globals.css";

export const metadata: Metadata = {
  title: "AI Raw Video Editor",
  description: "Local video editing directed by Claude Code",
};

export default function RootLayout({ children }: LayoutProps<"/">) {
  return (
    <html lang="en" className="antialiased">
      <body className="min-h-dvh">
        <header className="border-b border-line bg-panel">
          <div className="mx-auto flex h-14 max-w-6xl items-center px-4 sm:px-6">
            <Link href="/" className="flex items-center gap-3 font-semibold">
              <span aria-hidden className="flex h-5 items-center gap-0.5">
                <span className="h-3 w-3 rounded-l-sm bg-control" />
                <span className="h-5 w-0.5 bg-playhead" />
                <span className="h-3 w-1.5 rounded-r-sm bg-control" />
              </span>
              AI Raw Video Editor
            </Link>
          </div>
        </header>
        <main className="mx-auto max-w-6xl px-4 py-8 sm:px-6 sm:py-10">{children}</main>
      </body>
    </html>
  );
}
