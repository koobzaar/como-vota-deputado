"use client";

import Link from "next/link";
import { useParams } from "next/navigation";
import { useEffect, useState } from "react";

import { EmptyState, ErrorMessage, LoadingMessage } from "@/components/Status";
import { VoteTable } from "@/components/VoteTable";
import { apiFetch } from "@/lib/api";
import { formatDate, formatPercent, propositionLabel } from "@/lib/format";
import type { VotingSessionDetail } from "@/lib/types";

export default function VotingSessionDetailPage() {
  const params = useParams<{ id: string }>();
  const [detail, setDetail] = useState<VotingSessionDetail | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");

  useEffect(() => {
    let ignore = false;
    async function load() {
      try {
        const session = await apiFetch<VotingSessionDetail>(`/api/v1/voting-sessions/${params.id}`);
        if (!ignore) {
          setDetail(session);
        }
      } catch (caught) {
        if (!ignore) {
          setError(caught instanceof Error ? caught.message : "Failed to load voting session");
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
  }, [params.id]);

  if (loading) {
    return <LoadingMessage />;
  }
  if (error) {
    return <ErrorMessage message={error} />;
  }
  if (!detail) {
    return <EmptyState message="Voting session not found." />;
  }

  return (
    <div className="space-y-5">
      <section className="rounded border border-slate-300 bg-white p-5">
        <h1 className="text-2xl font-bold">{detail.description || detail.id}</h1>
        <p className="mt-2 text-slate-600">
          {formatDate(detail.start_at)} | Result: {detail.result || "-"} | Participation:{" "}
          {formatPercent(detail.participation_rate)}
        </p>
        <p className="mt-2 text-sm text-slate-600">
          A participation rate of {formatPercent(detail.participation_rate)} means that share of
          active deputies had a non-absence vote recorded.
        </p>
        <Link className="mt-3 inline-block underline" href={`/propositions/${detail.proposition.id}`}>
          {propositionLabel(detail.proposition)} - {detail.proposition.ementa}
        </Link>
      </section>
      <section className="rounded border border-slate-300 bg-white p-4">
        <h2 className="mb-3 text-xl font-bold">Votes</h2>
        <VoteTable votes={detail.votes} />
      </section>
    </div>
  );
}
