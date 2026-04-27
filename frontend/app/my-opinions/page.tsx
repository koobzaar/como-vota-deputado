"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";

import { EmptyState, ErrorMessage, LoadingMessage } from "@/components/Status";
import { apiFetch } from "@/lib/api";
import { getStoredToken } from "@/lib/auth";
import { WEIGHT_OPTIONS } from "@/lib/constants";
import { propositionLabel, truncate } from "@/lib/format";
import type { Page, ThemeSummary, ThemeWeight, UserVote, UserVoteValue, WeightValue } from "@/lib/types";

export default function MyOpinionsPage() {
  const router = useRouter();
  const [votes, setVotes] = useState<UserVote[]>([]);
  const [themes, setThemes] = useState<ThemeSummary[]>([]);
  const [themeWeights, setThemeWeights] = useState<Record<string, number>>({});
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [status, setStatus] = useState("");

  async function load() {
    setLoading(true);
    setError("");
    const [votePage, themeList, weights] = await Promise.all([
      apiFetch<Page<UserVote>>("/api/v1/me/votes", { auth: true, query: { size: 20 } }),
      apiFetch<ThemeSummary[]>("/api/v1/themes"),
      apiFetch<ThemeWeight[]>("/api/v1/me/theme-weights", { auth: true }),
    ]);
    setVotes(votePage.items);
    setThemes(themeList);
    setThemeWeights(Object.fromEntries(weights.map((item) => [item.theme.slug, item.weight])));
    setLoading(false);
  }

  useEffect(() => {
    if (!getStoredToken()) {
      router.push("/login?next=/my-opinions");
      return;
    }
    load().catch((caught) => {
      setError(caught instanceof Error ? caught.message : "Failed to load opinions");
      setLoading(false);
    });
  }, [router]);

  async function updateVote(propositionId: number, value: UserVoteValue, weight: WeightValue) {
    setStatus("Saving vote...");
    await apiFetch<UserVote>(`/api/v1/me/votes/${propositionId}`, {
      auth: true,
      method: "PUT",
      body: { value, weight },
    });
    setStatus("Vote saved");
    await load();
  }

  async function removeVote(propositionId: number) {
    setStatus("Removing vote...");
    await apiFetch<void>(`/api/v1/me/votes/${propositionId}`, {
      auth: true,
      method: "DELETE",
    });
    setVotes((current) => current.filter((vote) => vote.proposition.id !== propositionId));
    setStatus("Vote removed");
  }

  async function updateThemeWeight(slug: string, weight: WeightValue) {
    setStatus("Saving theme weight...");
    const saved = await apiFetch<ThemeWeight>(`/api/v1/me/theme-weights/${slug}`, {
      auth: true,
      method: "PUT",
      body: { weight },
    });
    setThemeWeights((current) => ({ ...current, [slug]: saved.weight }));
    setStatus("Theme weight saved");
  }

  if (loading) {
    return <LoadingMessage />;
  }
  if (error) {
    return <ErrorMessage message={error} />;
  }

  return (
    <div className="space-y-6">
      <section className="rounded border border-slate-300 bg-white p-5">
        <h1 className="text-2xl font-bold">My Opinions</h1>
        <p className="mt-2 text-slate-700">
          Proposition weights are stored by the backend, but the default similarity ranking is
          driven primarily by theme weights. Removing an opinion marks it inactive, and inactive
          opinions no longer affect your saved votes or similarity results.
        </p>
        <Link className="mt-3 inline-block underline" href="/similarity">
          View similarity results
        </Link>
        {status ? <p className="mt-2 text-sm text-slate-600">{status}</p> : null}
      </section>

      <section className="space-y-3" data-testid="my-votes">
        <h2 className="text-xl font-bold">Votes</h2>
        {votes.length === 0 ? <EmptyState message="You have not registered opinions yet." /> : null}
        {votes.map((vote) => (
          <VoteEditor key={vote.proposition.id} onRemove={removeVote} onSave={updateVote} vote={vote} />
        ))}
      </section>

      <section className="rounded border border-slate-300 bg-white p-4" data-testid="theme-weights">
        <h2 className="text-xl font-bold">Theme weights</h2>
        {themes.length === 0 ? (
          <p className="mt-3 text-slate-600">
            No curated themes are available in this environment yet, so similarity uses the default
            weight for unthemed propositions.
          </p>
        ) : (
          <div className="mt-3 grid gap-3 md:grid-cols-2">
            {themes.map((theme) => (
              <label className="flex items-center justify-between gap-3 rounded border border-slate-200 p-3" key={theme.slug}>
                <span>
                  <strong>{theme.name}</strong>
                  <br />
                  <span className="text-sm text-slate-600">{theme.description || "No description."}</span>
                </span>
                <select
                  className="rounded border border-slate-300 px-2 py-1"
                  onChange={(event) => updateThemeWeight(theme.slug, Number(event.target.value) as WeightValue)}
                  value={themeWeights[theme.slug] || 1.0}
                >
                  {WEIGHT_OPTIONS.map((option) => (
                    <option key={option.value} value={option.value}>
                      {option.label}
                    </option>
                  ))}
                </select>
              </label>
            ))}
          </div>
        )}
      </section>
    </div>
  );
}

function VoteEditor({
  vote,
  onSave,
  onRemove,
}: {
  vote: UserVote;
  onSave: (propositionId: number, value: UserVoteValue, weight: WeightValue) => Promise<void>;
  onRemove: (propositionId: number) => Promise<void>;
}) {
  const [value, setValue] = useState<UserVoteValue>(vote.value);
  const [weight, setWeight] = useState<WeightValue>(vote.weight as WeightValue);

  return (
    <article className="rounded border border-slate-300 bg-white p-4" data-testid="my-vote-row">
      <Link className="text-lg font-bold underline" href={`/propositions/${vote.proposition.id}`}>
        {propositionLabel(vote.proposition)}
      </Link>
      <p className="mt-2 text-slate-700">{truncate(vote.proposition.ementa)}</p>
      <div className="mt-3 flex flex-wrap items-center gap-3">
        <label>
          Preference{" "}
          <select
            className="rounded border border-slate-300 px-2 py-1"
            onChange={(event) => setValue(event.target.value as UserVoteValue)}
            value={value}
          >
            <option value="FOR">FOR</option>
            <option value="AGAINST">AGAINST</option>
          </select>
        </label>
        <label>
          Proposition weight{" "}
          <select
            className="rounded border border-slate-300 px-2 py-1"
            onChange={(event) => setWeight(Number(event.target.value) as WeightValue)}
            value={weight}
          >
            {WEIGHT_OPTIONS.map((option) => (
              <option key={option.value} value={option.value}>
                {option.label}
              </option>
            ))}
          </select>
        </label>
        <button
          className="rounded bg-slate-950 px-3 py-2 text-white"
          onClick={() => onSave(vote.proposition.id, value, weight)}
          type="button"
        >
          Save
        </button>
        <button
          className="rounded border border-slate-300 px-3 py-2"
          onClick={() => onRemove(vote.proposition.id)}
          type="button"
        >
          Remove opinion
        </button>
      </div>
    </article>
  );
}
