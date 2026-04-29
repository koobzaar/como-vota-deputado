"use client";

import Link from "next/link";
import { Suspense, useEffect, useRef, useState } from "react";
import { usePathname, useRouter, useSearchParams } from "next/navigation";

import { DeputyPhoto } from "@/components/DeputyPhoto";
import { Pagination } from "@/components/Pagination";
import { EmptyState, ErrorMessage, LoadingMessage } from "@/components/Status";
import { apiFetch } from "@/lib/api";
import { BRAZILIAN_UFS } from "@/lib/constants";
import { nextQuery, queryNumber, queryValue } from "@/lib/search";
import type { LegislatorSummary, Page } from "@/lib/types";

export default function DeputiesPage() {
  return (
    <Suspense fallback={<LoadingMessage />}>
      <DeputiesContent />
    </Suspense>
  );
}

function DeputiesContent() {
  const router = useRouter();
  const pathname = usePathname();
  const searchParams = useSearchParams();
  const page = queryNumber(searchParams, "page", 1);
  const size = queryNumber(searchParams, "size", 20);

  // Local state for the name input so it feels instant while the URL update
  // is debounced to avoid hammering the backend on every keystroke.
  const [nameInput, setNameInput] = useState(queryValue(searchParams, "name"));
  const debounceRef = useRef<ReturnType<typeof setTimeout> | null>(null);

  const [data, setData] = useState<Page<LegislatorSummary> | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");

  function update(updates: Record<string, string | number | null>) {
    router.push(`${pathname}?${nextQuery(searchParams, { ...updates, page: updates.page ?? 1 })}`);
  }

  function handleNameChange(value: string) {
    setNameInput(value);
    if (debounceRef.current) clearTimeout(debounceRef.current);
    debounceRef.current = setTimeout(() => {
      update({ name: value || null });
    }, 300);
  }

  // Keep the local name input in sync if the user navigates back/forward.
  useEffect(() => {
    setNameInput(queryValue(searchParams, "name"));
  }, [searchParams]);

  useEffect(() => {
    let ignore = false;
    async function load() {
      setLoading(true);
      setError("");
      try {
        const deputies = await apiFetch<Page<LegislatorSummary>>("/api/v1/legislators", {
          query: {
            page,
            size,
            uf: queryValue(searchParams, "uf"),
            party: queryValue(searchParams, "party"),
            legislature_id: queryValue(searchParams, "legislature_id"),
            is_active: queryValue(searchParams, "is_active"),
            name: queryValue(searchParams, "name"),
          },
        });
        if (!ignore) {
          setData(deputies);
        }
      } catch (caught) {
        if (!ignore) {
          setError(caught instanceof Error ? caught.message : "Failed to load deputies");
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
  }, [page, searchParams, size]);

  return (
    <div className="space-y-4">
      <h1 className="text-2xl font-bold">Deputies</h1>
      <section className="rounded border border-slate-300 bg-white p-4" data-testid="deputy-filters">
        <div className="flex flex-wrap gap-3">
          <label className="flex flex-col text-sm">
            Name
            <input
              className="rounded border border-slate-300 px-2 py-1"
              onChange={(event) => handleNameChange(event.target.value)}
              placeholder="Search by name…"
              type="search"
              value={nameInput}
            />
          </label>
          <label className="flex flex-col text-sm">
            UF
            <select
              className="rounded border border-slate-300 px-2 py-1"
              onChange={(event) => update({ uf: event.target.value })}
              value={queryValue(searchParams, "uf")}
            >
              <option value="">All</option>
              {BRAZILIAN_UFS.map((uf) => (
                <option key={uf} value={uf}>
                  {uf}
                </option>
              ))}
            </select>
          </label>
          <label className="flex flex-col text-sm">
            Party
            <input
              className="rounded border border-slate-300 px-2 py-1"
              onChange={(event) => update({ party: event.target.value.toUpperCase() })}
              placeholder="AAA"
              value={queryValue(searchParams, "party")}
            />
          </label>
          <label className="flex flex-col text-sm">
            Legislature
            <select
              className="rounded border border-slate-300 px-2 py-1"
              onChange={(event) => update({ legislature_id: event.target.value })}
              value={queryValue(searchParams, "legislature_id")}
            >
              <option value="">All</option>
              <option value="56">56</option>
              <option value="57">57</option>
            </select>
          </label>
          <label className="flex items-center gap-2 self-end rounded border border-slate-300 px-3 py-1.5 text-sm">
            <input
              checked={queryValue(searchParams, "is_active") === "true"}
              className="h-4 w-4"
              onChange={(event) => update({ is_active: event.target.checked ? "true" : null })}
              type="checkbox"
            />
            Active only
          </label>
        </div>
      </section>

      {loading ? <LoadingMessage /> : null}
      {error ? <ErrorMessage message={error} /> : null}
      {!loading && data?.items.length === 0 ? <EmptyState message="No deputies found." /> : null}
      <div className="grid gap-3 md:grid-cols-2" data-testid="deputy-list">
        {data?.items.map((legislator) => (
          <Link
            className="flex gap-3 rounded border border-slate-300 bg-white p-4 hover:bg-slate-50"
            href={`/deputies/${legislator.id}`}
            key={legislator.id}
          >
            <DeputyPhoto legislator={legislator} size="sm" />
            <span>
              <strong>{legislator.name}</strong>
              {legislator.is_active ? (
                <span className="ml-2 rounded bg-green-100 px-1.5 py-0.5 text-xs font-medium text-green-800">
                  Active
                </span>
              ) : null}
              <br />
              {legislator.party || "-"} / {legislator.uf || "-"} | Legislature{" "}
              {legislator.legislature_id || "-"}
            </span>
          </Link>
        ))}
      </div>
      {data ? <Pagination page={data.page} size={data.size} total={data.total} onPage={(next) => update({ page: next })} /> : null}
    </div>
  );
}
