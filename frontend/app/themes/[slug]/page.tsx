"use client";

import { FormEvent, Suspense, useEffect, useState } from "react";
import { useParams, usePathname, useRouter, useSearchParams } from "next/navigation";

import { Pagination } from "@/components/Pagination";
import { PropositionCard } from "@/components/PropositionCard";
import { EmptyState, ErrorMessage, LoadingMessage } from "@/components/Status";
import { apiFetch } from "@/lib/api";
import { getStoredToken } from "@/lib/auth";
import { PROPOSITION_TYPES } from "@/lib/constants";
import { nextQuery, queryNumber, queryValue } from "@/lib/search";
import type { Page, PropositionSummary, ThemeDetail } from "@/lib/types";

export default function ThemeDetailPage() {
  return (
    <Suspense fallback={<LoadingMessage />}>
      <ThemeDetailContent />
    </Suspense>
  );
}

function ThemeDetailContent() {
  const params = useParams<{ slug: string }>();
  const router = useRouter();
  const pathname = usePathname();
  const searchParams = useSearchParams();
  const page = queryNumber(searchParams, "page", 1);
  const size = queryNumber(searchParams, "size", 20);
  const loggedIn = Boolean(getStoredToken());
  const [theme, setTheme] = useState<ThemeDetail | null>(null);
  const [data, setData] = useState<Page<PropositionSummary> | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");

  function update(updates: Record<string, string | number | null>) {
    router.push(`${pathname}?${nextQuery(searchParams, { ...updates, page: updates.page ?? 1 })}`);
  }

  useEffect(() => {
    let ignore = false;
    async function load() {
      setLoading(true);
      setError("");
      try {
        const [themeDetail, propositionPage] = await Promise.all([
          apiFetch<ThemeDetail>(`/api/v1/themes/${params.slug}`),
          apiFetch<Page<PropositionSummary>>("/api/v1/propositions", {
            auth: "optional",
            query: {
              page,
              size,
              theme: params.slug,
              type: queryValue(searchParams, "type"),
              year: queryValue(searchParams, "year"),
              search: queryValue(searchParams, "search"),
              sort: queryValue(searchParams, "sort", "recent_vote"),
            },
          }),
        ]);
        if (!ignore) {
          setTheme(themeDetail);
          setData(propositionPage);
        }
      } catch (caught) {
        if (!ignore) {
          setError(caught instanceof Error ? caught.message : "Failed to load theme");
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
  }, [page, params.slug, searchParams, size]);

  function submitSearch(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    update({
      search: String(form.get("search") || ""),
      year: String(form.get("year") || ""),
    });
  }

  if (loading) {
    return <LoadingMessage />;
  }
  if (error) {
    return <ErrorMessage message={error} />;
  }
  if (!theme) {
    return <EmptyState message="Theme not found." />;
  }

  return (
    <div className="space-y-4">
      <section className="rounded border border-slate-300 bg-white p-5">
        <h1 className="text-2xl font-bold">{theme.name}</h1>
        <p className="mt-2 text-slate-700">{theme.description || "No description."}</p>
      </section>

      <section className="rounded border border-slate-300 bg-white p-4" data-testid="theme-filters">
        <form className="flex flex-wrap items-end gap-3" onSubmit={submitSearch}>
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
            <input
              className="rounded border border-slate-300 px-2 py-1"
              defaultValue={queryValue(searchParams, "year")}
              name="year"
              type="number"
            />
          </label>
          <label className="flex flex-col text-sm">
            Search
            <input
              className="rounded border border-slate-300 px-2 py-1"
              defaultValue={queryValue(searchParams, "search")}
              name="search"
              type="search"
            />
          </label>
          <button className="rounded bg-slate-950 px-3 py-2 text-white" type="submit">
            Apply
          </button>
        </form>
      </section>

      {data?.items.length === 0 ? <EmptyState message="No propositions found for this theme." /> : null}
      <div className="space-y-3" data-testid="theme-propositions">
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
