"use client";

import Link from "next/link";
import { useParams } from "next/navigation";
import { useEffect, useState } from "react";

import { OpinionControls } from "@/components/OpinionControls";
import { EmptyState, ErrorMessage, LoadingMessage } from "@/components/Status";
import { VoteTable } from "@/components/VoteTable";
import { apiFetch } from "@/lib/api";
import { getStoredToken } from "@/lib/auth";
import {
  formatDate,
  formatDateOnly,
  formatPercent,
  propositionLabel,
  propositionStateLabel,
} from "@/lib/format";
import type { PropositionDetail, UFAnalytics, UserVote, VotingSessionDetail } from "@/lib/types";

export default function PropositionDetailPage() {
  const params = useParams<{ id: string }>();
  const propositionId = Number(params.id);
  const [detail, setDetail] = useState<PropositionDetail | null>(null);
  const [sessions, setSessions] = useState<VotingSessionDetail[]>([]);
  const [analytics, setAnalytics] = useState<UFAnalytics[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const loggedIn = Boolean(getStoredToken());

  useEffect(() => {
    let ignore = false;
    async function load() {
      setLoading(true);
      setError("");
      try {
        const proposition = await apiFetch<PropositionDetail>(`/api/v1/propositions/${propositionId}`, {
          auth: "optional",
        });
        const [sessionDetails, analyticsRows] = await Promise.all([
          Promise.all(
            proposition.voting_sessions.map((session) =>
              apiFetch<VotingSessionDetail>(`/api/v1/voting-sessions/${session.id}`),
            ),
          ),
          apiFetch<UFAnalytics[]>(`/api/v1/analytics/propositions/${propositionId}/uf`),
        ]);

        if (!ignore) {
          setDetail(proposition);
          setSessions(sessionDetails);
          setAnalytics(analyticsRows);
        }
      } catch (caught) {
        if (!ignore) {
          setError(caught instanceof Error ? caught.message : "Failed to load proposition");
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
  }, [propositionId]);

  if (loading) {
    return <LoadingMessage />;
  }
  if (error) {
    return <ErrorMessage message={error} />;
  }
  if (!detail) {
    return <EmptyState message="Proposition not found." />;
  }

  const latestSession = sessions[0];
  const favorVotes = latestSession?.votes.filter((vote) => vote.value === "SIM") || [];
  const againstVotes = latestSession?.votes.filter((vote) => vote.value === "NAO") || [];

  return (
    <div className="space-y-6">
      <section className="rounded border border-slate-300 bg-white p-5">
        <div className="flex flex-wrap items-start justify-between gap-4">
          <div className="space-y-3">
            <h1 className="text-2xl font-bold">{propositionLabel(detail)}</h1>
            <p>{detail.ementa}</p>
            {detail.ementa_detalhada ? (
              <p className="text-sm text-slate-700">{detail.ementa_detalhada}</p>
            ) : null}
          </div>
          <div className="min-w-60 rounded border border-slate-200 bg-slate-50 p-4">
            <p className="text-sm font-semibold">Official state</p>
            <p className="mt-1 text-lg">{propositionStateLabel(detail.official_status?.state || null)}</p>
            <p className="mt-1 text-sm text-slate-600">
              Last vote: {formatDate(detail.last_vote_at)} | Interactions: {detail.interaction_count}
            </p>
          </div>
        </div>

        <div className="mt-4 grid gap-3 md:grid-cols-2" data-testid="proposition-metadata">
          <MetadataRow label="Type" value={detail.descricao_tipo || detail.type_acronym} />
          <MetadataRow label="Presentation" value={formatDateOnly(detail.data_apresentacao)} />
          <MetadataRow
            label="Current situation"
            value={detail.official_status?.descricao_situacao || "Not provided"}
          />
          <MetadataRow label="Regime" value={detail.official_status?.regime || "Not provided"} />
          <MetadataRow
            label="Appreciation"
            value={detail.official_status?.apreciacao || "Not provided"}
          />
          <MetadataRow
            label="Dispatch"
            value={detail.official_status?.despacho || "Not provided"}
          />
        </div>

        <div className="mt-4 flex flex-wrap gap-2">
          {detail.themes.map((theme) => (
            <Link
              className="rounded border border-slate-300 px-2 py-1 text-sm"
              href={`/propositions?theme=${theme.slug}`}
              key={theme.slug}
            >
              {theme.name}
            </Link>
          ))}
        </div>
        {detail.keywords.length ? (
          <p className="mt-3 text-sm text-slate-600">
            <strong>Keywords:</strong> {detail.keywords.join(", ")}
          </p>
        ) : null}
        <div className="mt-4 flex flex-wrap gap-3">
          {detail.chamber_url ? (
            <a
              className="inline-block rounded bg-slate-950 px-3 py-2 text-white"
              href={detail.chamber_url}
              rel="noreferrer"
              target="_blank"
            >
              Official Camara page
            </a>
          ) : null}
          {detail.full_text_source_url ? (
            <a
              className="inline-block rounded border border-slate-300 px-3 py-2"
              href={detail.full_text_source_url}
              rel="noreferrer"
              target="_blank"
            >
              Official PDF
            </a>
          ) : null}
        </div>
      </section>

      {loggedIn ? (
        <OpinionControls
          currentVote={detail.current_user_vote}
          disabledReason="This proposition has no nominal Chamber voting sessions yet, so your opinion cannot be saved."
          enabled={detail.has_nominal_voting_sessions}
          onSaved={(vote: UserVote | null) =>
            setDetail((current) =>
              current
                ? {
                    ...current,
                    current_user_vote: vote
                      ? {
                          value: vote.value,
                          weight: vote.weight,
                          updated_at: vote.updated_at,
                        }
                      : null,
                    interaction_count: vote
                      ? vote.proposition.interaction_count
                      : Math.max(0, current.interaction_count - 1),
                  }
                : current,
            )
          }
          propositionId={propositionId}
        />
      ) : (
        <section className="rounded border border-slate-300 bg-white p-4">
          <Link className="underline" href={`/login?next=/propositions/${propositionId}`}>
            Login to register your opinion.
          </Link>
        </section>
      )}

      <section className="rounded border border-slate-300 bg-white p-4" data-testid="authors">
        <h2 className="text-xl font-bold">Authors</h2>
        {detail.authors.length === 0 ? (
          <p className="mt-2 text-slate-600">No author data available.</p>
        ) : (
          <ul className="mt-3 space-y-2">
            {detail.authors.map((author) => (
              <li className="rounded border border-slate-200 p-3" key={`${author.nome}-${author.ordem_assinatura}`}>
                <p className="font-semibold">{author.nome}</p>
                <p className="text-sm text-slate-600">
                  {author.tipo || "Author"} {author.proponente ? "| Proponent" : ""}
                </p>
              </li>
            ))}
          </ul>
        )}
      </section>

      <section className="rounded border border-slate-300 bg-white p-4" data-testid="full-text">
        <h2 className="text-xl font-bold">Inteiro teor</h2>
        {detail.full_text ? (
          <pre className="mt-3 max-h-[32rem] overflow-auto whitespace-pre-wrap text-sm text-slate-800">
            {detail.full_text}
          </pre>
        ) : (
          <p className="mt-2 text-slate-600">
            {detail.full_text_status === "FAILED"
              ? "The official PDF could not be converted to text for this proposition."
              : "No extracted full text is available for this proposition."}
          </p>
        )}
      </section>

      {latestSession ? (
        <section className="rounded border border-slate-300 bg-white p-4" data-testid="vote-groups">
          <h2 className="text-xl font-bold">Latest deputy positions</h2>
          <p className="mt-2 text-sm text-slate-600">
            {latestSession.description || latestSession.id} | {formatDate(latestSession.start_at)}
          </p>
          <div className="mt-4 grid gap-4 md:grid-cols-2">
            <div className="rounded border border-green-200 bg-green-50 p-4">
              <h3 className="font-semibold">A favor ({favorVotes.length})</h3>
              {favorVotes.length === 0 ? (
                <p className="mt-2 text-sm text-slate-600">No deputies voted SIM.</p>
              ) : (
                <ul className="mt-2 space-y-1 text-sm">
                  {favorVotes.map((vote) => (
                    <li key={`favor-${vote.legislator_id}`}>{vote.legislator_name || vote.legislator_id}</li>
                  ))}
                </ul>
              )}
            </div>
            <div className="rounded border border-red-200 bg-red-50 p-4">
              <h3 className="font-semibold">Contra ({againstVotes.length})</h3>
              {againstVotes.length === 0 ? (
                <p className="mt-2 text-sm text-slate-600">No deputies voted NAO.</p>
              ) : (
                <ul className="mt-2 space-y-1 text-sm">
                  {againstVotes.map((vote) => (
                    <li key={`against-${vote.legislator_id}`}>{vote.legislator_name || vote.legislator_id}</li>
                  ))}
                </ul>
              )}
            </div>
          </div>
        </section>
      ) : null}

      <section className="space-y-4" data-testid="voting-sessions">
        <h2 className="text-xl font-bold">Voting sessions</h2>
        {sessions.length === 0 ? (
          <EmptyState message="No nominal voting sessions are stored for this proposition yet." />
        ) : null}
        {sessions.map((session) => (
          <article className="rounded border border-slate-300 bg-white p-4" key={session.id}>
            <h3 className="font-bold">
              <Link className="underline" href={`/voting-sessions/${session.id}`}>
                {session.description || session.id}
              </Link>
            </h3>
            <p className="text-sm text-slate-600">
              {formatDate(session.start_at)} | Result: {session.result || "-"} | Participation:{" "}
              {formatPercent(session.participation_rate)}
            </p>
            <p className="mt-2 text-sm text-slate-600">
              SIM {session.votes.filter((vote) => vote.value === "SIM").length} | NAO{" "}
              {session.votes.filter((vote) => vote.value === "NAO").length} | ABSTENCAO{" "}
              {session.votes.filter((vote) => vote.value === "ABSTENCAO").length} | AUSENCIA{" "}
              {session.votes.filter((vote) => vote.value === "AUSENCIA").length}
            </p>
            <div className="mt-4">
              <VoteTable votes={session.votes} />
            </div>
          </article>
        ))}
      </section>

      <section className="rounded border border-slate-300 bg-white p-4" data-testid="tramitations">
        <h2 className="text-xl font-bold">Tramitations</h2>
        {detail.tramitations.length === 0 ? (
          <p className="mt-2 text-slate-600">No tramitation timeline is available.</p>
        ) : (
          <div className="mt-3 space-y-3">
            {detail.tramitations.map((tramitation, index) => (
              <article
                className="rounded border border-slate-200 p-3"
                key={`${tramitation.sequencia}-${tramitation.data_hora}-${index}`}
              >
                <p className="font-semibold">
                  {tramitation.descricao_tramitacao || "Tramitation"} |{" "}
                  {formatDate(tramitation.data_hora)}
                </p>
                <p className="mt-1 text-sm text-slate-600">
                  {tramitation.orgao_sigla || "Orgao nao informado"} |{" "}
                  {tramitation.descricao_situacao || "Situacao nao informada"}
                </p>
                <p className="mt-2 text-sm">{tramitation.despacho || "No dispatch text."}</p>
                {tramitation.url ? (
                  <a
                    className="mt-2 inline-block text-sm underline"
                    href={tramitation.url}
                    rel="noreferrer"
                    target="_blank"
                  >
                    Official document
                  </a>
                ) : null}
              </article>
            ))}
          </div>
        )}
      </section>

      <section className="rounded border border-slate-300 bg-white p-4" data-testid="analytics">
        <h2 className="text-xl font-bold">Regional analytics</h2>
        {analytics.length === 0 ? (
          <p className="mt-2 text-slate-600">
            Not enough users have voted on this proposition yet to show regional data.
          </p>
        ) : (
          <div className="mt-3 space-y-2">
            {analytics.map((row) => (
              <div className="rounded border border-slate-200 p-3" key={row.uf}>
                <strong>{row.uf}</strong>: {formatPercent(row.for_percentage)} for,{" "}
                {formatPercent(row.against_percentage)} against ({row.total_users} users)
              </div>
            ))}
          </div>
        )}
      </section>
    </div>
  );
}

function MetadataRow({ label, value }: { label: string; value: string }) {
  return (
    <div className="rounded border border-slate-200 p-3">
      <p className="text-xs uppercase tracking-wide text-slate-500">{label}</p>
      <p className="mt-1 text-sm">{value}</p>
    </div>
  );
}
