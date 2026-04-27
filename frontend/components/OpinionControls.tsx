"use client";

import { useEffect, useState } from "react";

import { ApiError, apiFetch } from "@/lib/api";
import { WEIGHT_OPTIONS } from "@/lib/constants";
import type { CurrentUserVoteSummary, UserVote, UserVoteValue, WeightValue } from "@/lib/types";

type OpinionControlsProps = {
  propositionId: number;
  currentVote?: CurrentUserVoteSummary | null;
  onSaved?: (vote: UserVote | null) => void;
  compact?: boolean;
  enabled?: boolean;
  disabledReason?: string;
  title?: string;
};

export function OpinionControls({
  propositionId,
  currentVote,
  onSaved,
  compact = false,
  enabled = true,
  disabledReason = "Voting is not available for this proposition.",
  title = "Your opinion",
}: OpinionControlsProps) {
  const [value, setValue] = useState<UserVoteValue>(currentVote?.value || "FOR");
  const [weight, setWeight] = useState<WeightValue>((currentVote?.weight as WeightValue) || 1.0);
  const [status, setStatus] = useState("");

  useEffect(() => {
    setValue(currentVote?.value || "FOR");
    setWeight((currentVote?.weight as WeightValue) || 1.0);
  }, [currentVote?.updated_at, currentVote?.value, currentVote?.weight]);

  async function saveVote() {
    try {
      setStatus("Saving...");
      const saved = await apiFetch<UserVote>(`/api/v1/me/votes/${propositionId}`, {
        auth: true,
        method: "PUT",
        body: { value, weight },
      });
      setStatus("Saved");
      onSaved?.(saved);
    } catch (caught) {
      if (caught instanceof ApiError && typeof caught.detail === "string") {
        setStatus(caught.detail);
        return;
      }
      setStatus(caught instanceof Error ? caught.message : "Failed to save opinion");
    }
  }

  async function removeVote() {
    try {
      setStatus("Removing...");
      await apiFetch<void>(`/api/v1/me/votes/${propositionId}`, {
        auth: true,
        method: "DELETE",
      });
      setStatus("Opinion removed");
      onSaved?.(null);
    } catch (caught) {
      if (caught instanceof ApiError && typeof caught.detail === "string") {
        setStatus(caught.detail);
        return;
      }
      setStatus(caught instanceof Error ? caught.message : "Failed to remove opinion");
    }
  }

  if (!enabled) {
    return (
      <section className="rounded border border-slate-300 bg-slate-50 p-4" data-testid="opinion-disabled">
        {!compact ? <h2 className="text-lg font-bold">{title}</h2> : null}
        <p className={!compact ? "mt-2 text-sm text-slate-600" : "text-sm text-slate-600"}>
          {disabledReason}
        </p>
      </section>
    );
  }

  return (
    <section className="rounded border border-slate-300 bg-white p-4" data-testid="opinion-controls">
      {!compact ? <h2 className="text-lg font-bold">{title}</h2> : <p className="font-semibold">{title}</p>}
      <div className={`${compact ? "mt-2" : "mt-3"} flex flex-wrap gap-3`}>
        <button
          className={`rounded border px-3 py-2 ${value === "FOR" ? "bg-green-100" : "bg-white"}`}
          onClick={() => setValue("FOR")}
          type="button"
        >
          A Favor
        </button>
        <button
          className={`rounded border px-3 py-2 ${value === "AGAINST" ? "bg-red-100" : "bg-white"}`}
          onClick={() => setValue("AGAINST")}
          type="button"
        >
          Contra
        </button>
        <label className="flex items-center gap-2">
          Weight
          <select
            className="rounded border border-slate-300 bg-white px-2 py-1"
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
        <button className="rounded bg-slate-950 px-3 py-2 text-white" onClick={saveVote} type="button">
          Save opinion
        </button>
        {currentVote ? (
          <button
            className="rounded border border-slate-300 px-3 py-2"
            onClick={removeVote}
            type="button"
          >
            Remove opinion
          </button>
        ) : null}
      </div>
      {status ? <p className="mt-2 text-sm text-slate-600">{status}</p> : null}
    </section>
  );
}
