"use client";

import Link from "next/link";
import { useEffect, useState } from "react";

import { ErrorMessage, LoadingMessage } from "@/components/Status";
import { PropositionCard } from "@/components/PropositionCard";
import { apiFetch } from "@/lib/api";
import { getStoredToken } from "@/lib/auth";
import type { Page, PropositionSummary, ThemeSummary, UserProfile } from "@/lib/types";

export default function HomePage() {
  const [propositions, setPropositions] = useState<PropositionSummary[]>([]);
  const [themes, setThemes] = useState<ThemeSummary[]>([]);
  const [matchHref, setMatchHref] = useState("/login?next=/similarity");
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");

  useEffect(() => {
    let ignore = false;
    async function load() {
      try {
        const [propositionPage, themeList] = await Promise.all([
          apiFetch<Page<PropositionSummary>>("/api/v1/propositions", {
            auth: "optional",
            query: { sort: "recent_vote", size: 6 },
          }),
          apiFetch<ThemeSummary[]>("/api/v1/themes"),
        ]);
        if (ignore) {
          return;
        }
        setPropositions(propositionPage.items);
        setThemes(themeList);

        if (getStoredToken()) {
          const profile = await apiFetch<UserProfile>("/api/v1/me", { auth: true });
          setMatchHref(profile.uf ? "/similarity" : "/onboarding?next=/similarity");
        }
      } catch (caught) {
        if (!ignore) {
          setError(caught instanceof Error ? caught.message : "Failed to load home page");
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

  return (
    <div className="space-y-8">
      <section className="rounded border border-slate-300 bg-white p-6">
        <h1 className="text-3xl font-bold">Astraea</h1>
        <p className="mt-2 max-w-3xl text-slate-700">
          Compare your recorded preferences with official nominal votes from the Camara dos
          Deputados.
        </p>
        <Link
          className="mt-4 inline-block rounded bg-slate-950 px-4 py-2 text-white"
          data-testid="match-cta"
          href={matchHref}
        >
          Find your match
        </Link>
      </section>

      <section>
        <h2 className="mb-3 text-xl font-bold">Recently voted propositions</h2>
        <div className="grid gap-4 md:grid-cols-2" data-testid="featured-propositions">
          {propositions.map((proposition) => (
            <PropositionCard
              key={proposition.id}
              onSaved={(vote) =>
                setPropositions((current) =>
                  current.map((item) =>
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
                )
              }
              proposition={proposition}
              showOpinionControls={Boolean(getStoredToken())}
            />
          ))}
        </div>
        {propositions.length === 0 ? (
          <p className="mt-3 text-sm text-slate-600">
            No real propositions have been loaded into this environment yet.
          </p>
        ) : null}
      </section>

      <section>
        <h2 className="mb-3 text-xl font-bold">Themes</h2>
        <div className="flex flex-wrap gap-3" data-testid="theme-links">
          {themes.map((theme) => (
            <Link
              className="rounded border border-slate-300 bg-white px-3 py-2 hover:bg-slate-100"
              href={`/propositions?theme=${theme.slug}`}
              key={theme.slug}
            >
              {theme.name}
            </Link>
          ))}
        </div>
        {themes.length === 0 ? (
          <p className="mt-3 text-sm text-slate-600">
            No curated themes are available in this environment yet.
          </p>
        ) : null}
      </section>
    </div>
  );
}
