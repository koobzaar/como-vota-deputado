"use client";

import Link from "next/link";
import { useMemo, useState } from "react";

import { VoteBadge } from "@/components/VoteBadge";
import type { VoteRead } from "@/lib/types";

export function VoteTable({ votes }: { votes: VoteRead[] }) {
  const [party, setParty] = useState("");
  const [uf, setUf] = useState("");

  const parties = useMemo(
    () => Array.from(new Set(votes.map((vote) => vote.party).filter(Boolean))).sort(),
    [votes],
  );
  const ufs = useMemo(
    () => Array.from(new Set(votes.map((vote) => vote.uf).filter(Boolean))).sort(),
    [votes],
  );
  const filteredVotes = votes.filter((vote) => {
    return (!party || vote.party === party) && (!uf || vote.uf === uf);
  });

  return (
    <div data-testid="vote-table">
      <div className="mb-3 flex flex-wrap gap-3">
        <label className="flex flex-col text-sm">
          Party
          <select
            className="rounded border border-slate-300 bg-white px-2 py-1"
            data-testid="vote-party-filter"
            onChange={(event) => setParty(event.target.value)}
            value={party}
          >
            <option value="">All</option>
            {parties.map((item) => (
              <option key={item} value={item || ""}>
                {item}
              </option>
            ))}
          </select>
        </label>
        <label className="flex flex-col text-sm">
          UF
          <select
            className="rounded border border-slate-300 bg-white px-2 py-1"
            data-testid="vote-uf-filter"
            onChange={(event) => setUf(event.target.value)}
            value={uf}
          >
            <option value="">All</option>
            {ufs.map((item) => (
              <option key={item} value={item || ""}>
                {item}
              </option>
            ))}
          </select>
        </label>
      </div>
      <div className="overflow-x-auto">
        <table className="w-full border-collapse bg-white text-sm">
          <thead>
            <tr className="border-b border-slate-300 text-left">
              <th className="p-2">Deputy</th>
              <th className="p-2">Party</th>
              <th className="p-2">UF</th>
              <th className="p-2">Vote</th>
            </tr>
          </thead>
          <tbody>
            {filteredVotes.map((vote) => (
              <tr className="border-b border-slate-200" key={vote.legislator_id}>
                <td className="p-2">
                  <Link className="underline" href={`/deputies/${vote.legislator_id}`}>
                    {vote.legislator_name || `Deputy ${vote.legislator_id}`}
                  </Link>
                  {vote.justification ? (
                    <div className="mt-2 rounded bg-slate-50 p-2 text-xs" data-testid="justification">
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
                </td>
                <td className="p-2">{vote.party || "-"}</td>
                <td className="p-2">{vote.uf || "-"}</td>
                <td className="p-2">
                  <VoteBadge value={vote.value} />
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
}
