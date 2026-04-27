import Link from "next/link";

import { OpinionControls } from "@/components/OpinionControls";
import { formatDate, propositionLabel, truncate } from "@/lib/format";
import type { PropositionSummary, UserVote } from "@/lib/types";

type PropositionCardProps = {
  proposition: PropositionSummary;
  showOpinionControls?: boolean;
  onSaved?: (vote: UserVote | null) => void;
  themeHrefBuilder?: (slug: string) => string;
};

export function PropositionCard({
  proposition,
  showOpinionControls = false,
  onSaved,
  themeHrefBuilder,
}: PropositionCardProps) {
  const latestSession = proposition.latest_nominal_session;
  const disabledReason = proposition.has_nominal_voting_sessions
    ? ""
    : "This proposition has no nominal Chamber voting sessions yet, so it cannot be used for similarity or saved opinions.";

  return (
    <article
      className="rounded border border-slate-300 bg-white p-4"
      data-testid="proposition-card"
    >
      <Link
        className="text-lg font-bold text-slate-950 underline"
        href={`/propositions/${proposition.id}`}
      >
        {propositionLabel(proposition)}
      </Link>
      <p className="mt-2 text-sm text-slate-700">{truncate(proposition.ementa)}</p>
      <p className="mt-2 text-xs text-slate-500">
        Last vote: {formatDate(proposition.last_vote_at)} | Interactions:{" "}
        {proposition.interaction_count}
      </p>
      <p className="mt-1 text-xs text-slate-500">
        Latest result: {latestSession?.result || "No result"} | Nominal sessions:{" "}
        {proposition.nominal_voting_sessions_count}
      </p>

      {latestSession ? (
        <section className="mt-3 rounded border border-slate-200 bg-slate-50 p-3">
          <p className="text-sm font-semibold">Latest nominal session</p>
          <p className="mt-1 text-xs text-slate-600">
            {latestSession.result || "Result not provided"} | Participation{" "}
            {Math.round(latestSession.participation_rate * 100)}%
          </p>
          <div className="mt-2 grid gap-2 text-xs sm:grid-cols-2">
            <p>
              <strong>SIM:</strong> {latestSession.vote_totals.sim}
            </p>
            <p>
              <strong>NAO:</strong> {latestSession.vote_totals.nao}
            </p>
            <p>
              <strong>ABSTENCAO:</strong> {latestSession.vote_totals.abstencao}
            </p>
            <p>
              <strong>AUSENCIA:</strong> {latestSession.vote_totals.ausencia}
            </p>
          </div>
        </section>
      ) : (
        <section className="mt-3 rounded border border-slate-200 bg-slate-50 p-3 text-sm text-slate-600">
          No deputy vote breakdown is available for this proposition yet.
        </section>
      )}

      {showOpinionControls ? (
        <div className="mt-3">
          <OpinionControls
            compact
            currentVote={proposition.current_user_vote}
            disabledReason={disabledReason}
            enabled={proposition.has_nominal_voting_sessions}
            onSaved={onSaved}
            propositionId={proposition.id}
            title="Quick opinion"
          />
        </div>
      ) : null}

      <div className="mt-3 flex flex-wrap gap-2">
        {proposition.themes.map((theme) => (
          <Link
            className="rounded border border-slate-300 px-2 py-1 text-xs"
            href={themeHrefBuilder ? themeHrefBuilder(theme.slug) : `/propositions?theme=${theme.slug}`}
            key={theme.slug}
          >
            {theme.name}
          </Link>
        ))}
      </div>
    </article>
  );
}
