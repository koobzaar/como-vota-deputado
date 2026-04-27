"use client";

import { Suspense, useEffect, useRef, useState } from "react";
import { usePathname, useRouter, useSearchParams } from "next/navigation";

import { Pagination } from "@/components/Pagination";
import { PropositionCard } from "@/components/PropositionCard";
import { EmptyState, ErrorMessage, LoadingMessage } from "@/components/Status";
import { apiFetch } from "@/lib/api";
import { getStoredToken } from "@/lib/auth";
import { PROPOSITION_TYPES } from "@/lib/constants";
import { nextQuery, queryNumber, queryValue } from "@/lib/search";
import type { Page, PropositionSummary, ThemeSummary } from "@/lib/types";

export default function PropositionsPage() {
  return (
    <Suspense fallback={<LoadingMessage />}>
      <PropositionsContent />
    </Suspense>
  );
}

function PropositionsContent() {
  const router = useRouter();
  const pathname = usePathname();
  const searchParams = useSearchParams();
  const page = queryNumber(searchParams, "page", 1);
  const size = queryNumber(searchParams, "size", 20);
  const loggedIn = Boolean(getStoredToken());
  const [data, setData] = useState<Page<PropositionSummary> | null>(null);
  const [themes, setThemes] = useState<ThemeSummary[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");

  // Debounced search state
  const [searchInput, setSearchInput] = useState(queryValue(searchParams, "search"));
  const debounceRef = useRef<ReturnType<typeof setTimeout> | null>(null);

  // Sync search input when URL changes (e.g. browser back/forward)
  useEffect(() => {
    setSearchInput(queryValue(searchParams, "search"));
  }, [searchParams]);

  function update(updates: Record<string, string | number | null>) {
    router.push(`${pathname}?${nextQuery(searchParams, { ...updates, page: updates.page ?? 1 })}`);
  }

  function handleSearchInput(value: string) {
    setSearchInput(value);
    if (debounceRef.current) clearTimeout(debounceRef.current);
    debounceRef.current = setTimeout(() => {
      update({ search: value || null });
    }, 300);
  }

  useEffect(() => {
    let ignore = false;
    async function load() {
      setLoading(true);
      setError("");
      try {
        const [propositionPage, themeList] = await Promise.all([
          apiFetch<Page<PropositionSummary>>("/api/v1/propositions", {
            auth: "optional",
            query: {
              page,
              size,
              type: queryValue(searchParams, "type"),
              year: queryValue(searchParams, "year"),
              search: queryValue(searchParams, "search"),
              theme: queryValue(searchParams, "theme"),
              sort: queryValue(searchParams, "sort", "recent_vote"),
            },
          }),
          apiFetch<ThemeSummary[]>("/api/v1/themes"),
        ]);
        if (!ignore) {
          setData(propositionPage);
          setThemes(themeList);
        }
      } catch (caught) {
        if (!ignore) {
          setError(caught instanceof Error ? caught.message : "Failed to load propositions");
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
  }, [page, pathname, searchParams, size]);

  return (
    <div className="space-y-4">
      <h1 className="text-2xl font-bold">Propositions</h1>
      <section className="rounded border border-slate-300 bg-white p-4" data-testid="proposition-filters">
        {/* ── Smart search bar (primary) ── */}
        <div className="mb-3">
          <label className="flex flex-col text-sm font-medium" htmlFor="smart-search">
            Search
            <input
              className="mt-1 rounded border border-slate-300 px-3 py-2 text-base"
              id="smart-search"
              onChange={(e) => handleSearchInput(e.target.value)}
              placeholder='e.g. "PEC 3/2021" or keyword…'
              type="search"
              value={searchInput}
            />
          </label>
          <p className="mt-1 text-xs text-slate-400">
            Type a reference like <strong>PEC 3/2021</strong> for exact match, or any keyword to search by description.
          </p>
        </div>

        {/* ── Secondary filters ── */}
        <div className="flex flex-wrap items-end gap-3">
          <label className="flex flex-col text-sm">
            Type
            <select
              className="rounded border border-slate-300 px-2 py-1"
              onChange={(event) => update({ type: event.target.value })}
              value={queryValue(searchParams, "type")}
            >
              {PROPOSITION_TYPES.map((type) => (
                <option key={type || "all"} value={type}>
                  {type || "All"}
                </option>
              ))}
            </select>
          </label>
          <label className="flex flex-col text-sm">
            Theme
            <select
              className="rounded border border-slate-300 px-2 py-1"
              onChange={(event) => update({ theme: event.target.value })}
              value={queryValue(searchParams, "theme")}
            >
              <option value="">All</option>
              {themes.map((theme) => (
                <option key={theme.slug} value={theme.slug}>
                  {theme.name}
                </option>
              ))}
            </select>
          </label>
          <label className="flex flex-col text-sm">
            Sort
            <select
              className="rounded border border-slate-300 px-2 py-1"
              onChange={(event) => update({ sort: event.target.value })}
              value={queryValue(searchParams, "sort", "recent_vote")}
            >
              <option value="recent_vote">Most recent</option>
              <option value="interactions">Most discussed</option>
            </select>
          </label>
          <label className="flex flex-col text-sm">
            Year
            <select
              className="rounded border border-slate-300 px-2 py-1"
              onChange={(event) => update({ year: event.target.value })}
              value={queryValue(searchParams, "year")}
            >
              <option value="">All</option>
              {Array.from({ length: 10 }, (_, i) => new Date().getFullYear() - i).map((yr) => (
                <option key={yr} value={yr}>
                  {yr}
                </option>
              ))}
            </select>
          </label>
        </div>
      </section>

      {loading ? <LoadingMessage /> : null}
      {error ? <ErrorMessage message={error} /> : null}
      {!loading && data?.items.length === 0 ? <EmptyState message="No propositions found." /> : null}
      <div className="space-y-3" data-testid="proposition-list">
        {data?.items.map((proposition) => (
          <PropositionCard
            key={proposition.id}
            onSaved={(vote) =>
              setData((current) =>
                current
                  ? {
                      ...current,
                      items: current.items.map((item) =>
                        item.id === proposition.id
                          ? {
                              ...item,
                              current_user_vote: vote
                                ? {
                                    value: vote.value,
                                    weight: vote.weight,
                                    updated_at: vote.updated_at,
                                  }
                                : null,
                              interaction_count: vote
                                ? vote.proposition.interaction_count
                                : Math.max(0, item.interaction_count - 1),
                            }
                          : item,
                      ),
                    }
                  : current,
              )
            }
            proposition={proposition}
            showOpinionControls={loggedIn}
            themeHrefBuilder={(slug) => `/propositions?theme=${slug}`}
          />
        ))}
      </div>
      {data ? <Pagination page={data.page} size={data.size} total={data.total} onPage={(next) => update({ page: next })} /> : null}
    </div>
  );
}
