"use client";

import Link from "next/link";
import { useParams, usePathname, useRouter, useSearchParams } from "next/navigation";
import { Suspense, useEffect, useState } from "react";

import { DeputyPhoto } from "@/components/DeputyPhoto";
import { Pagination } from "@/components/Pagination";
import { EmptyState, ErrorMessage, LoadingMessage } from "@/components/Status";
import { VoteBadge } from "@/components/VoteBadge";
import { apiFetch } from "@/lib/api";
import { formatDate, formatDateOnly } from "@/lib/format";
import { nextQuery, queryNumber } from "@/lib/search";
import type { LegislatorDetail, VoteValue } from "@/lib/types";

export default function DeputyProfilePage() {
  return (
    <Suspense fallback={<LoadingMessage />}>
      <DeputyProfileContent />
    </Suspense>
  );
}

// ─── helpers ────────────────────────────────────────────────────────────────

function genderLabel(g: string | null) {
  if (g === "M") return "Male";
  if (g === "F") return "Female";
  return null;
}

type VoteCounts = Record<VoteValue, number>;

function countVotes(votes: { value: VoteValue }[]): VoteCounts {
  const counts: VoteCounts = { SIM: 0, NAO: 0, ABSTENCAO: 0, AUSENCIA: 0 };
  for (const v of votes) counts[v.value] = (counts[v.value] ?? 0) + 1;
  return counts;
}

// ─── main component ──────────────────────────────────────────────────────────

function DeputyProfileContent() {
  const params = useParams<{ id: string }>();
  const router = useRouter();
  const pathname = usePathname();
  const searchParams = useSearchParams();
  const votesPage = queryNumber(searchParams, "votes_page", 1);
  const votesSize = queryNumber(searchParams, "votes_size", 20);
  const [detail, setDetail] = useState<LegislatorDetail | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");

  function update(updates: Record<string, string | number | null>) {
    router.push(`${pathname}?${nextQuery(searchParams, updates)}`);
  }

  useEffect(() => {
    let ignore = false;
    async function load() {
      setLoading(true);
      setError("");
      try {
        const legislator = await apiFetch<LegislatorDetail>(`/api/v1/legislators/${params.id}`, {
          query: { votes_page: votesPage, votes_size: votesSize },
        });
        if (!ignore) {
          setDetail(legislator);
        }
      } catch (caught) {
        if (!ignore) {
          setError(caught instanceof Error ? caught.message : "Failed to load deputy");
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
  }, [params.id, votesPage, votesSize]);

  if (loading) {
    return <LoadingMessage />;
  }
  if (error) {
    return <ErrorMessage message={error} />;
  }
  if (!detail) {
    return <EmptyState message="Deputy not found." />;
  }

  const voteCounts = countVotes(detail.votes);
  const totalDisplayed = detail.votes.length;

  // Page range label: "Showing 21–40 of 312"
  const rangeStart = (votesPage - 1) * votesSize + 1;
  const rangeEnd = Math.min(votesPage * votesSize, detail.votes_total);

  // Active committees only (end_date null or in the future)
  const today = new Date().toISOString().slice(0, 10);
  const activeOrgaos = detail.orgaos.filter(
    (o) => o.end_date === null || o.end_date >= today
  );
  const pastOrgaos = detail.orgaos.filter(
    (o) => o.end_date !== null && o.end_date < today
  );

  return (
    <div className="space-y-5">
      {/* ── Header card ── */}
      <section className="flex gap-4 rounded border border-slate-300 bg-white p-5">
        <DeputyPhoto legislator={detail} />
        <div className="flex-1 space-y-1">
          <div className="flex flex-wrap items-center gap-2">
            <h1 className="text-2xl font-bold">{detail.name}</h1>
            {detail.is_active ? (
              <span className="rounded bg-green-100 px-2 py-0.5 text-xs font-semibold text-green-800">
                Active
              </span>
            ) : (
              <span className="rounded bg-slate-200 px-2 py-0.5 text-xs font-semibold text-slate-600">
                Inactive
              </span>
            )}
          </div>

          {detail.civil_name && detail.civil_name !== detail.name ? (
            <p className="text-sm text-slate-500">Civil name: {detail.civil_name}</p>
          ) : null}

          <p>
            {detail.party || "-"} / {detail.uf || "-"} | Legislature{" "}
            {detail.legislature_id || "-"}
          </p>

          <div className="flex flex-wrap gap-x-6 gap-y-1 text-sm text-slate-600">
            {genderLabel(detail.gender) ? <span>Gender: {genderLabel(detail.gender)}</span> : null}
            {detail.birth_date ? (
              <span>
                Born: {formatDateOnly(detail.birth_date)}
                {detail.birth_city ? `, ${detail.birth_city}` : ""}
                {detail.birth_uf ? ` – ${detail.birth_uf}` : ""}
              </span>
            ) : null}
            {detail.education ? <span>Education: {detail.education}</span> : null}
          </div>

          <div className="flex flex-wrap gap-x-5 gap-y-1 text-sm">
            {detail.email ? <span>✉ {detail.email}</span> : null}
            {detail.website ? (
              <a
                className="underline"
                href={detail.website}
                rel="noreferrer"
                target="_blank"
              >
                Personal website ↗
              </a>
            ) : null}
            <a
              className="underline"
              href={`https://www.camara.leg.br/deputados/${detail.id}`}
              rel="noreferrer"
              target="_blank"
            >
              Official Câmara page ↗
            </a>
          </div>
        </div>
      </section>

      {/* ── Office info ── */}
      {detail.office_info &&
        Object.values(detail.office_info).some((v) => v !== null) ? (
        <section className="rounded border border-slate-300 bg-white p-4">
          <h2 className="text-xl font-bold">Office</h2>
          <dl className="mt-2 grid gap-x-8 gap-y-1 text-sm sm:grid-cols-2 md:grid-cols-3">
            {detail.office_info.nome ? (
              <div>
                <dt className="font-medium text-slate-500">Gabinete</dt>
                <dd>{detail.office_info.nome}</dd>
              </div>
            ) : null}
            {(detail.office_info.predio || detail.office_info.andar || detail.office_info.sala) ? (
              <div>
                <dt className="font-medium text-slate-500">Location</dt>
                <dd>
                  {[detail.office_info.predio, detail.office_info.andar && `Floor ${detail.office_info.andar}`, detail.office_info.sala && `Room ${detail.office_info.sala}`]
                    .filter(Boolean)
                    .join(", ")}
                </dd>
              </div>
            ) : null}
            {detail.office_info.telefone ? (
              <div>
                <dt className="font-medium text-slate-500">Phone</dt>
                <dd>{detail.office_info.telefone}</dd>
              </div>
            ) : null}
            {detail.office_info.email ? (
              <div>
                <dt className="font-medium text-slate-500">Office email</dt>
                <dd>{detail.office_info.email}</dd>
              </div>
            ) : null}
          </dl>
        </section>
      ) : null}

      {/* ── Terms ── */}
      <section className="rounded border border-slate-300 bg-white p-4" data-testid="terms">
        <h2 className="text-xl font-bold">
          Terms{" "}
          <span className="text-base font-normal text-slate-500">
            ({detail.terms.length})
          </span>
        </h2>
        <div className="mt-2 grid gap-2 md:grid-cols-3">
          {detail.terms.map((term) => (
            <div
              className="rounded border border-slate-200 p-3 text-sm"
              key={`${term.legislature_id}-${term.party}-${term.uf}`}
            >
              <p className="font-semibold">
                Legislature {term.legislature_id}: {term.party || "-"} / {term.uf || "-"}
              </p>
              {(term.start_date || term.end_date) ? (
                <p className="text-slate-500">
                  {formatDateOnly(term.start_date)} – {term.end_date ? formatDateOnly(term.end_date) : "present"}
                </p>
              ) : null}
            </div>
          ))}
        </div>
      </section>

      {/* ── Current committee memberships ── */}
      {detail.orgaos.length > 0 ? (
        <section className="rounded border border-slate-300 bg-white p-4" data-testid="committees">
          <h2 className="text-xl font-bold">
            Committees
            {activeOrgaos.length > 0 ? (
              <span className="ml-2 text-base font-normal text-slate-500">
                {activeOrgaos.length} active
                {pastOrgaos.length > 0 ? `, ${pastOrgaos.length} past` : ""}
              </span>
            ) : null}
          </h2>

          {activeOrgaos.length > 0 ? (
            <div className="mt-3 space-y-2">
              {activeOrgaos.map((o) => (
                <div
                  className="flex items-start justify-between rounded border border-green-200 bg-green-50 p-3 text-sm"
                  key={`${o.camara_orgao_id}-${o.cargo}`}
                >
                  <div>
                    <span className="font-semibold">{o.orgao_sigla}</span>
                    {o.orgao_nome ? (
                      <span className="ml-1 text-slate-600">— {o.orgao_nome}</span>
                    ) : null}
                    {o.cargo ? <p className="text-slate-500">{o.cargo}</p> : null}
                  </div>
                  {o.start_date ? (
                    <span className="shrink-0 text-slate-400">
                      Since {formatDateOnly(o.start_date)}
                    </span>
                  ) : null}
                </div>
              ))}
            </div>
          ) : null}

          {pastOrgaos.length > 0 ? (
            <details className="mt-3">
              <summary className="cursor-pointer text-sm text-slate-500 hover:text-slate-700">
                Show {pastOrgaos.length} past membership{pastOrgaos.length > 1 ? "s" : ""}
              </summary>
              <div className="mt-2 space-y-2">
                {pastOrgaos.map((o) => (
                  <div
                    className="flex items-start justify-between rounded border border-slate-200 p-3 text-sm text-slate-500"
                    key={`${o.camara_orgao_id}-${o.cargo}`}
                  >
                    <div>
                      <span className="font-semibold">{o.orgao_sigla}</span>
                      {o.orgao_nome ? <span className="ml-1">— {o.orgao_nome}</span> : null}
                      {o.cargo ? <p>{o.cargo}</p> : null}
                    </div>
                    <span className="shrink-0">
                      {formatDateOnly(o.start_date)} – {formatDateOnly(o.end_date)}
                    </span>
                  </div>
                ))}
              </div>
            </details>
          ) : null}
        </section>
      ) : null}

      {/* ── Voting history ── */}
      <section className="rounded border border-slate-300 bg-white p-4" data-testid="voting-history">
        <div className="flex flex-wrap items-baseline justify-between gap-2">
          <h2 className="text-xl font-bold">Voting history</h2>
          {detail.votes_total > 0 ? (
            <span className="text-sm text-slate-500">
              Showing {rangeStart}–{rangeEnd} of {detail.votes_total} votes
            </span>
          ) : null}
        </div>

        {/* Vote stats bar */}
        {totalDisplayed > 0 ? (
          <div className="mt-3 flex flex-wrap gap-3 rounded bg-slate-50 p-3 text-sm">
            {(
              [
                ["SIM", voteCounts.SIM, "text-green-700 bg-green-100"],
                ["NAO", voteCounts.NAO, "text-red-700 bg-red-100"],
                ["ABSTENCAO", voteCounts.ABSTENCAO, "text-yellow-700 bg-yellow-100"],
                ["AUSENCIA", voteCounts.AUSENCIA, "text-slate-600 bg-slate-200"],
              ] as [string, number, string][]
            ).map(([label, count, cls]) => (
              <span className={`rounded px-2 py-0.5 font-medium ${cls}`} key={label}>
                {label}: {count}{" "}
                <span className="font-normal opacity-75">
                  ({((count / totalDisplayed) * 100).toFixed(0)}%)
                </span>
              </span>
            ))}
            <span className="ml-auto text-slate-400">on this page</span>
          </div>
        ) : null}

        <div className="mt-3 space-y-3">
          {detail.votes.map((vote) => (
            <article className="rounded border border-slate-200 p-3" key={vote.voting_session_id}>
              <Link className="font-bold underline" href={`/propositions/${vote.proposition_id}`}>
                {vote.proposition_label}
              </Link>
              <p className="text-sm text-slate-600">
                {formatDate(vote.vote_date)} | Party at vote: {vote.party || "-"} / {vote.uf || "-"}
              </p>
              <div className="mt-2">
                <VoteBadge value={vote.value} />{" "}
                <Link className="ml-2 underline" href={`/voting-sessions/${vote.voting_session_id}`}>
                  Session
                </Link>
              </div>
              {vote.justification ? (
                <div className="mt-2 rounded bg-slate-50 p-2 text-sm" data-testid="justification">
                  <p>{vote.justification.text}</p>
                  <a
                    className="underline"
                    href={vote.justification.source_url}
                    rel="noreferrer"
                    target="_blank"
                  >
                    Source
                  </a>
                </div>
              ) : null}
            </article>
          ))}
        </div>

        {detail.votes_total > 0 ? (
          <Pagination
            page={detail.votes_page}
            size={detail.votes_size}
            total={detail.votes_total}
            onPage={(next) => update({ votes_page: next })}
          />
        ) : null}
      </section>
    </div>
  );
}
