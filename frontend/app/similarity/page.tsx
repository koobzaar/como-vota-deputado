"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";

import { DeputyPhoto } from "@/components/DeputyPhoto";
import { EmptyState, ErrorMessage, LoadingMessage } from "@/components/Status";
import { ConfidenceBadge } from "@/components/VoteBadge";
import { ApiError, apiFetch } from "@/lib/api";
import { getStoredToken } from "@/lib/auth";
import { formatScore } from "@/lib/format";
import type { Page, SimilarityResult } from "@/lib/types";

export default function SimilarityPage() {
  const router = useRouter();
  const [nationwide, setNationwide] = useState(false);
  const [data, setData] = useState<Page<SimilarityResult> | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");

  useEffect(() => {
    if (!getStoredToken()) {
      router.push("/login?next=/similarity");
      return;
    }

    let ignore = false;
    async function load() {
      setLoading(true);
      setError("");
      try {
        const results = await apiFetch<Page<SimilarityResult>>("/api/v1/me/similarity", {
          auth: true,
          query: { nationwide, page: 1, size: 50 },
        });
        if (!ignore) {
          setData(results);
        }
      } catch (caught) {
        if (caught instanceof ApiError && caught.status === 400 && !nationwide) {
          router.push("/onboarding?next=/similarity");
          return;
        }
        if (!ignore) {
          setError(caught instanceof Error ? caught.message : "Failed to load similarity");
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
  }, [nationwide, router]);

  return (
    <div className="space-y-5">
      <section className="rounded border border-slate-300 bg-white p-5">
        <h1 className="text-2xl font-bold">Similarity Result</h1>
        <p className="mt-2 text-slate-700">
          Results are ranked by backend smoothed score and weighted by your theme priorities.
        </p>
        <label className="mt-4 inline-flex items-center gap-2">
          <input
            checked={nationwide}
            data-testid="nationwide-toggle"
            onChange={(event) => setNationwide(event.target.checked)}
            type="checkbox"
          />
          Nationwide
        </label>
      </section>

      {loading ? <LoadingMessage /> : null}
      {error ? <ErrorMessage message={error} /> : null}
      {!loading && data?.items.length === 0 ? (
        <EmptyState message="No similarity results yet. Register opinions on propositions first." />
      ) : null}

      <section className="space-y-3" data-testid="similarity-results">
        {data?.items.map((result) => (
          <Link
            className="flex gap-4 rounded border border-slate-300 bg-white p-4 hover:bg-slate-50"
            href={`/deputies/${result.legislator.id}`}
            key={`${result.scope}-${result.legislator.id}`}
          >
            <DeputyPhoto legislator={result.legislator} size="sm" />
            <span>
              <strong>{result.legislator.name}</strong>
              <br />
              {result.legislator.party || "-"} / {result.legislator.uf || "-"} |{" "}
              {formatScore(result.smoothed_score)} match
              <br />
              Raw: {formatScore(result.raw_score)} | Based on {result.overlap_count} propositions |{" "}
              <ConfidenceBadge value={result.confidence} /> | {result.scope}
            </span>
          </Link>
        ))}
      </section>
    </div>
  );
}
