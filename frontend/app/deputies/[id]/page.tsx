"use client";

import Link from "next/link";
import { useParams, usePathname, useRouter, useSearchParams } from "next/navigation";
import { Suspense, useCallback, useEffect, useState } from "react";

import { Pagination } from "@/components/Pagination";
import { EmptyState, ErrorMessage, LoadingMessage } from "@/components/Status";
import { VoteBadge } from "@/components/VoteBadge";
import { apiFetch } from "@/lib/api";
import { formatCurrency, formatDate, formatDateOnly, formatInteger, monthLabel } from "@/lib/format";
import { nextQuery, queryNumber } from "@/lib/search";
import type {
  CountMetric,
  LegislatorDetail,
  LegislatorExpenseSummary,
  LegislatorFullProfile,
} from "@/lib/types";

const detailCache = new Map<string, LegislatorDetail>();
const annualSummaryCache = new Map<string, LegislatorFullProfile>();

export default function DeputyProfilePage() {
  return (
    <Suspense fallback={<LoadingMessage />}>
      <DeputyProfileContent />
    </Suspense>
  );
}

function DeputyProfileContent() {
  const params = useParams<{ id: string }>();
  const router = useRouter();
  const pathname = usePathname();
  const searchParams = useSearchParams();
  const explicitYear = searchParams.get("year");
  const selectedYear = explicitYear ? queryNumber(searchParams, "year", new Date().getFullYear()) : null;
  const votesPage = queryNumber(searchParams, "votes_page", 1);
  const votesSize = queryNumber(searchParams, "votes_size", 20);

  const summaryCacheKey = `${params.id}:${selectedYear ?? "default"}`;

  const [profile, setProfile] = useState<LegislatorFullProfile | null>(
    annualSummaryCache.get(summaryCacheKey) ?? null,
  );
  const detailYear = selectedYear ?? profile?.selected_year ?? null;
  const detailCacheKey = `${params.id}:${detailYear ?? "all"}:${votesPage}:${votesSize}`;
  const [detail, setDetail] = useState<LegislatorDetail | null>(detailCache.get(detailCacheKey) ?? null);
  const [detailLoading, setDetailLoading] = useState(!detailCache.has(detailCacheKey));
  const [profileLoading, setProfileLoading] = useState(!annualSummaryCache.has(summaryCacheKey));
  const [detailError, setDetailError] = useState("");
  const [profileError, setProfileError] = useState("");

  const update = useCallback((updates: Record<string, string | number | null>) => {
    router.push(`${pathname}?${nextQuery(searchParams, updates)}`);
  }, [pathname, router, searchParams]);

  useEffect(() => {
    if (detailYear === null) {
      setDetail(null);
      setDetailError("");
      setDetailLoading(true);
      return;
    }

    const cached = detailCache.get(detailCacheKey) ?? null;
    setDetail(cached);
    setDetailError("");
    if (cached) {
      setDetailLoading(false);
      return;
    }

    let ignore = false;
    async function load() {
      setDetailLoading(true);
      try {
        const result = await apiFetch<LegislatorDetail>(`/api/v1/legislators/${params.id}`, {
          query: { votes_page: votesPage, votes_size: votesSize, year: detailYear ?? undefined },
        });
        detailCache.set(detailCacheKey, result);
        if (!ignore) {
          setDetail(result);
        }
      } catch (caught) {
        if (!ignore) {
          setDetailError(
            caught instanceof Error ? caught.message : "Falha ao carregar o histórico do deputado.",
          );
        }
      } finally {
        if (!ignore) {
          setDetailLoading(false);
        }
      }
    }

    load();
    return () => {
      ignore = true;
    };
  }, [detailCacheKey, detailYear, params.id, votesPage, votesSize]);

  useEffect(() => {
    const cached = annualSummaryCache.get(summaryCacheKey) ?? null;
    setProfile(cached);
    setProfileError("");
    if (cached) {
      setProfileLoading(false);
      return;
    }

    let ignore = false;
    async function load() {
      setProfileLoading(true);
      try {
        const result = await apiFetch<LegislatorFullProfile>(`/api/v1/legislators/${params.id}/full-profile`, {
          query: { year: selectedYear ?? undefined },
        });
        annualSummaryCache.set(summaryCacheKey, result);
        annualSummaryCache.set(`${params.id}:${result.selected_year}`, result);
        if (!ignore) {
          setProfile(result);
        }
      } catch (caught) {
        if (!ignore) {
          setProfileError(
            caught instanceof Error
              ? caught.message
              : "Falha ao carregar os indicadores anuais do deputado.",
          );
        }
      } finally {
        if (!ignore) {
          setProfileLoading(false);
        }
      }
    }

    load();
    return () => {
      ignore = true;
    };
  }, [params.id, selectedYear, summaryCacheKey]);

  useEffect(() => {
    if (!detail || !profile) {
      return;
    }
    const votingYears = detail.vote_totals_by_year.map((item) => item.year);
    if (votingYears.length === 0) {
      return;
    }
    const currentYear = selectedYear ?? profile.selected_year;
    if (!votingYears.includes(currentYear)) {
      update({ year: votingYears[0], votes_page: 1 });
    }
  }, [detail, profile, selectedYear, update]);

  useEffect(() => {
    if (!detail || detail.votes_total === 0 || detail.votes.length > 0 || detail.votes_page <= 1) {
      return;
    }
    update({ votes_page: 1 });
  }, [detail, update]);

  if (detailLoading && !detail) {
    return <LoadingMessage />;
  }
  if (detailError && !detail) {
    return <ErrorMessage message={detailError} />;
  }
  if (!detail) {
    return <EmptyState message="Deputado não encontrado." />;
  }

  const totalDisplayed = detail.votes.length;
  const rangeStart = detail.votes_total > 0 ? (detail.votes_page - 1) * detail.votes_size + 1 : 0;
  const rangeEnd = Math.min(detail.votes_page * detail.votes_size, detail.votes_total);
  const officialPageUrl = profile?.header.official_page_url || `https://www.camara.leg.br/deputados/${detail.id}`;
  const links = profile?.header.links.slice(0, 3) || [];
  const address = profile?.header.address || officeAddress(detail);
  const birthPlace = profile?.header.birth_place || detailBirthPlace(detail);
  const votingYearOptions = detail.vote_totals_by_year.map((item) => item.year);
  const yearOptions =
    votingYearOptions.length > 0
      ? votingYearOptions
      : profile
        ? [profile.selected_year]
        : [];
  const selectedOptionYear = detailYear ?? profile?.selected_year;

  return (
    <div className="space-y-6" data-testid="deputy-full-profile">
      <section className="overflow-hidden rounded-3xl border border-stone-300 bg-[linear-gradient(135deg,#f7f1e8_0%,#fefaf2_46%,#e8efe8_100%)] shadow-sm">
        <div className="grid gap-6 p-6 lg:grid-cols-[220px_minmax(0,1fr)] lg:p-8">
          <div className="flex items-start justify-center lg:justify-start">
            {detail.photo_url ? (
              <img
                alt={`Foto do deputado ${profile?.header.name || detail.name}`}
                className="h-56 w-44 rounded-2xl border border-stone-300 object-cover shadow-sm"
                src={detail.photo_url}
              />
            ) : (
              <div className="flex h-56 w-44 items-center justify-center rounded-2xl border border-dashed border-stone-400 bg-white text-sm text-stone-500">
                Foto indisponível
              </div>
            )}
          </div>

          <div className="space-y-4">
            <div className="space-y-2">
              <p className="text-xs font-semibold uppercase tracking-[0.28em] text-stone-500">
                Câmara dos Deputados
              </p>
              <h1 className="text-4xl font-black tracking-tight text-stone-900">
                {profile?.header.name || detail.name}
              </h1>
              <div className="flex flex-wrap gap-2 text-sm text-stone-700">
                {profile?.header.mandate_label ? (
                  <span className="rounded-full border border-emerald-300 bg-emerald-50 px-3 py-1 font-semibold text-emerald-900">
                    {profile.header.mandate_label}
                  </span>
                ) : null}
                {profile?.header.legislature_period ? (
                  <span className="rounded-full border border-stone-300 bg-white px-3 py-1">
                    Legislatura {profile.header.legislature_period}
                  </span>
                ) : detail.legislature_id ? (
                  <span className="rounded-full border border-stone-300 bg-white px-3 py-1">
                    Legislatura {detail.legislature_id}
                  </span>
                ) : null}
              </div>
            </div>

            <dl className="grid gap-x-6 gap-y-3 text-sm text-stone-700 md:grid-cols-2">
              <InfoRow label="Nome civil" value={profile?.header.civil_name || detail.civil_name} />
              <InfoRow
                label="Partido"
                value={
                  detail.party || detail.uf ? `${detail.party || "-"} - ${detail.uf || "-"}` : null
                }
              />
              <InfoRow
                label="E-mail"
                value={profile?.header.email || detail.email || detail.office_info?.email || null}
              />
              <InfoRow label="Telefone" value={profile?.header.phone || detail.office_info?.telefone || null} />
              <InfoRow label="Endereço" value={address} />
              <InfoRow
                label="Data de nascimento"
                value={formatMaybeDate(profile?.header.birth_date || detail.birth_date)}
              />
              <InfoRow label="Naturalidade" value={birthPlace} />
              <InfoRow label="Escolaridade" value={profile?.header.education || detail.education} />
            </dl>

            <div className="flex flex-wrap gap-3 text-sm">
              <a
                className="rounded-full border border-stone-900 bg-stone-900 px-4 py-2 font-semibold text-white no-underline transition hover:bg-stone-700"
                href={officialPageUrl}
                rel="noreferrer"
                target="_blank"
              >
                Página oficial ↗
              </a>
              {(profile?.header.website || detail.website) ? (
                <a
                  className="rounded-full border border-stone-300 bg-white px-4 py-2 font-semibold text-stone-800 no-underline transition hover:border-stone-500"
                  href={profile?.header.website || detail.website || "#"}
                  rel="noreferrer"
                  target="_blank"
                >
                  Site do deputado ↗
                </a>
              ) : null}
              {links.map((link) => (
                <a
                  className="rounded-full border border-stone-300 bg-white px-4 py-2 font-semibold text-stone-800 no-underline transition hover:border-stone-500"
                  href={link.url}
                  key={link.url}
                  rel="noreferrer"
                  target="_blank"
                >
                  {link.label} ↗
                </a>
              ))}
            </div>
          </div>
        </div>
      </section>

      <section className="rounded-3xl border border-stone-300 bg-white p-5 shadow-sm" data-testid="deputy-annual-summary">
        <div className="flex flex-wrap items-end justify-between gap-4">
          <div>
            <h2 className="text-2xl font-bold text-stone-900">Resumo anual</h2>
            <p className="mt-1 text-sm text-stone-600">
              Indicadores quantitativos e despesas oficiais do ano selecionado.
            </p>
          </div>
          {profile && selectedOptionYear ? (
            <label className="text-sm font-medium text-stone-700">
              Ano
              <select
                className="mt-1 block rounded-xl border border-stone-300 bg-stone-50 px-3 py-2 text-base"
                data-testid="deputy-year-select"
                onChange={(event) => update({ year: Number(event.target.value), votes_page: 1 })}
                value={selectedOptionYear}
              >
                {yearOptions.map((year) => (
                  <option key={year} value={year}>
                    {year}
                  </option>
                ))}
              </select>
            </label>
          ) : null}
        </div>

        {profileLoading && !profile ? <LoadingMessage /> : null}
        {profileError && !profile ? <ErrorMessage message={profileError} /> : null}

        {profile ? (
          <div className="mt-5 space-y-4">
            <div className="grid gap-3 md:grid-cols-2">
              <MetricCard
                description="Propostas legislativas de autoria registradas no ano."
                metric={profile.activity.authored_propositions}
                title="Autoria"
              />
              <MetricCard
                description="Votações nominais registradas pela Astraea no ano."
                metric={profile.activity.nominal_votes}
                title="Votações nominais"
              />
            </div>

            <ExpenseCard
              description="Despesas oficiais da cota parlamentar no ano selecionado."
              summary={profile.parliamentary_expenses}
              title="Cota parlamentar"
            />
          </div>
        ) : null}
      </section>

      <section className="rounded-3xl border border-stone-300 bg-white p-5 shadow-sm" data-testid="voting-history">
        <div className="flex flex-wrap items-baseline justify-between gap-2">
          <h2 className="text-2xl font-bold text-stone-900">Histórico de votações</h2>
          {detail.votes_total > 0 ? (
            <span className="text-sm text-stone-500">
              Exibindo {rangeStart}–{rangeEnd} de {detail.votes_total} votações
            </span>
          ) : null}
        </div>

        {detailError ? <ErrorMessage message={detailError} /> : null}

        {totalDisplayed > 0 ? (
          <>
            <div className="mt-3 flex flex-wrap gap-3 rounded-2xl bg-stone-50 p-3 text-sm">
              {(
                [
                  ["SIM", detail.vote_totals.sim, "bg-emerald-100 text-emerald-900"],
                  ["NAO", detail.vote_totals.nao, "bg-rose-100 text-rose-900"],
                  ["ABSTENCAO", detail.vote_totals.abstencao, "bg-amber-100 text-amber-900"],
                  ["AUSENCIA", detail.vote_totals.ausencia, "bg-stone-200 text-stone-700"],
                ] as [string, number, string][]
              ).map(([label, count, classes]) => (
                <span className={`rounded-full px-3 py-1 font-semibold ${classes}`} key={label}>
                  {label}: {count}
                </span>
              ))}
            </div>

            <div className="mt-4 space-y-3">
              {detail.votes.map((vote) => (
                <article className="rounded-2xl border border-stone-200 p-4" key={vote.voting_session_id}>
                  <Link className="font-bold text-stone-900 underline" href={`/propositions/${vote.proposition_id}`}>
                    {vote.proposition_label}
                  </Link>
                  <p className="mt-1 text-sm text-stone-600">
                    {formatDate(vote.vote_date)} • Partido na votação: {vote.party || "-"} / {vote.uf || "-"}
                  </p>
                  <div className="mt-3 flex flex-wrap items-center gap-3">
                    <VoteBadge value={vote.value} />
                    <Link className="text-sm font-semibold underline" href={`/voting-sessions/${vote.voting_session_id}`}>
                      Ver sessão
                    </Link>
                  </div>
                  {vote.justification ? (
                    <div className="mt-3 rounded-2xl bg-stone-50 p-3 text-sm" data-testid="justification">
                      <p className="text-stone-800">{vote.justification.text}</p>
                      <a
                        className="mt-2 inline-block font-semibold underline"
                        href={vote.justification.source_url}
                        rel="noreferrer"
                        target="_blank"
                      >
                        Fonte
                      </a>
                    </div>
                  ) : null}
                </article>
              ))}
            </div>

            {detail.votes_total > 0 ? (
              <div className="mt-4">
                <Pagination
                  onPage={(next) => update({ votes_page: next })}
                  page={detail.votes_page}
                  size={detail.votes_size}
                  total={detail.votes_total}
                />
              </div>
            ) : null}
          </>
        ) : (
          <EmptyState message="Nenhuma votação encontrada para este deputado." />
        )}
      </section>
    </div>
  );
}

function InfoRow({ label, value }: { label: string; value: string | null }) {
  if (!value) {
    return null;
  }
  return (
    <div>
      <dt className="text-xs font-semibold uppercase tracking-[0.16em] text-stone-500">{label}</dt>
      <dd className="mt-1 text-sm text-stone-800">{value}</dd>
    </div>
  );
}

function MetricCard({
  title,
  metric,
  description,
}: {
  title: string;
  metric: CountMetric;
  description: string;
}) {
  return (
    <article className="rounded-2xl border border-stone-200 bg-stone-50 p-4">
      <p className="text-xs font-semibold uppercase tracking-[0.18em] text-stone-500">{title}</p>
      <p className="mt-2 text-3xl font-black text-stone-900">
        {metric.state === "UNAVAILABLE" ? "—" : formatInteger(metric.count || 0)}
      </p>
      <p className="mt-2 text-sm text-stone-600">{description}</p>
      {metric.state === "UNAVAILABLE" ? (
        <p className="mt-3 text-xs text-rose-700">Não foi possível carregar este indicador agora.</p>
      ) : null}
    </article>
  );
}

function ExpenseCard({
  title,
  summary,
  description,
}: {
  title: string;
  summary: LegislatorExpenseSummary;
  description: string;
}) {
  return (
    <article className="rounded-2xl border border-stone-200 p-4">
      <h3 className="text-xl font-bold text-stone-900">{title}</h3>
      <p className="mt-1 text-sm text-stone-600">{description}</p>
      {summary.state === "UNAVAILABLE" ? (
        <p className="mt-4 text-sm text-rose-700">As despesas não puderam ser carregadas agora.</p>
      ) : summary.state === "EMPTY" ? (
        <p className="mt-4 text-sm text-stone-600">Nenhuma despesa oficial localizada para o ano selecionado.</p>
      ) : (
        <>
          <div className="mt-4 grid gap-4 md:grid-cols-2">
            <div className="rounded-2xl bg-stone-50 p-4">
              <p className="text-xs font-semibold uppercase tracking-[0.18em] text-stone-500">Total gasto</p>
              <p className="mt-2 text-3xl font-black text-stone-900">{formatCurrency(summary.total_spent)}</p>
              <p className="mt-2 text-sm text-stone-600">{formatInteger(summary.records_count)} registros oficiais</p>
            </div>
            <div className="rounded-2xl bg-stone-50 p-4">
              <p className="text-xs font-semibold uppercase tracking-[0.18em] text-stone-500">Principais categorias</p>
              <div className="mt-3 space-y-2">
                {summary.top_categories.slice(0, 4).map((item) => (
                  <div className="flex items-center justify-between gap-3 text-sm" key={item.category}>
                    <span className="text-stone-700">{item.category}</span>
                    <strong className="text-stone-900">{formatCurrency(item.amount)}</strong>
                  </div>
                ))}
              </div>
            </div>
          </div>

          <div className="mt-4 rounded-2xl border border-stone-200 p-4">
            <h4 className="text-sm font-semibold uppercase tracking-[0.16em] text-stone-500">Gasto mensal</h4>
            <div className="mt-3 grid gap-2 md:grid-cols-2">
              {summary.monthly_totals.map((item) => (
                <div className="flex items-center justify-between gap-3 text-sm" key={item.month}>
                  <span className="font-semibold text-stone-700">{monthLabel(item.month)}</span>
                  <strong className="text-stone-900">{formatCurrency(item.amount)}</strong>
                </div>
              ))}
            </div>
          </div>
        </>
      )}
    </article>
  );
}

function formatMaybeDate(value: string | null): string | null {
  return value ? formatDateOnly(value) : null;
}

function officeAddress(detail: LegislatorDetail): string | null {
  if (!detail.office_info) {
    return null;
  }
  const room = detail.office_info.nome || detail.office_info.sala;
  const parts = [room ? `Gabinete ${room}` : null, detail.office_info.predio, "Câmara dos Deputados"];
  const text = parts.filter(Boolean).join(" - ");
  return text || null;
}

function detailBirthPlace(detail: LegislatorDetail): string | null {
  if (detail.birth_city && detail.birth_uf) {
    return `${detail.birth_city} - ${detail.birth_uf}`;
  }
  return detail.birth_city || detail.birth_uf;
}
