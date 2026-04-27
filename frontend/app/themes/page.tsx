"use client";

import Link from "next/link";
import { useEffect, useState } from "react";

import { EmptyState, ErrorMessage, LoadingMessage } from "@/components/Status";
import { apiFetch } from "@/lib/api";
import type { ThemeSummary } from "@/lib/types";

export default function ThemesPage() {
  const [themes, setThemes] = useState<ThemeSummary[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");

  useEffect(() => {
    let ignore = false;
    async function load() {
      try {
        const data = await apiFetch<ThemeSummary[]>("/api/v1/themes");
        if (!ignore) {
          setThemes(data);
        }
      } catch (caught) {
        if (!ignore) {
          setError(caught instanceof Error ? caught.message : "Failed to load themes");
        }
      } finally {
        if (!ignore) {
          setLoading(false);
        }
      }
    }
    load();
    return () => {
      ignore = true;
    };
  }, []);

  if (loading) {
    return <LoadingMessage />;
  }
  if (error) {
    return <ErrorMessage message={error} />;
  }
  if (themes.length === 0) {
    return <EmptyState message="No themes found." />;
  }

  return (
    <div className="space-y-4">
      <h1 className="text-2xl font-bold">Themes</h1>
      <div className="grid gap-4 md:grid-cols-2" data-testid="theme-list">
        {themes.map((theme) => (
          <Link
            className="rounded border border-slate-300 bg-white p-4 hover:bg-slate-50"
            href={`/themes/${theme.slug}`}
            key={theme.slug}
          >
            <h2 className="text-lg font-bold">{theme.name}</h2>
            <p className="mt-2 text-slate-600">{theme.description || "No description."}</p>
          </Link>
        ))}
      </div>
    </div>
  );
}
