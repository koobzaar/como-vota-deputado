import type { Metadata } from "next";
import Link from "next/link";
import type { ReactNode } from "react";

import "./globals.css";

export const metadata: Metadata = {
  title: "Astraea Dev Frontend",
  description: "Development frontend for testing the Astraea backend.",
};

const navItems = [
  ["/", "Home"],
  ["/propositions", "Propositions"],
  ["/deputies", "Deputies"],
  ["/themes", "Themes"],
  ["/my-opinions", "My Opinions"],
  ["/similarity", "Similarity"],
];

export default function RootLayout({ children }: { children: ReactNode }) {
  return (
    <html lang="en">
      <body>
        <header className="border-b border-slate-300 bg-white">
          <nav className="mx-auto flex max-w-6xl flex-wrap items-center gap-3 px-4 py-3">
            <Link className="font-bold text-slate-950" href="/">
              Astraea
            </Link>
            {navItems.map(([href, label]) => (
              <Link
                className="rounded border border-slate-300 px-3 py-1 text-sm hover:bg-slate-100"
                href={href}
                key={href}
              >
                {label}
              </Link>
            ))}
            <Link
              className="ml-auto rounded bg-slate-950 px-3 py-1 text-sm text-white"
              href="/login?next=/similarity"
            >
              Login
            </Link>
          </nav>
        </header>
        <main className="mx-auto max-w-6xl px-4 py-6">{children}</main>
      </body>
    </html>
  );
}
