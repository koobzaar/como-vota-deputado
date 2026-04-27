"use client";

import { useRouter, useSearchParams } from "next/navigation";
import { Suspense, useEffect, useState } from "react";

import { ErrorMessage } from "@/components/Status";
import { apiFetch } from "@/lib/api";
import { getStoredToken } from "@/lib/auth";
import { BRAZILIAN_UFS } from "@/lib/constants";
import type { UserProfile } from "@/lib/types";

export default function OnboardingPage() {
  return (
    <Suspense fallback={<div>Loading...</div>}>
      <OnboardingContent />
    </Suspense>
  );
}

function OnboardingContent() {
  const router = useRouter();
  const searchParams = useSearchParams();
  const next = searchParams.get("next") || "/similarity";
  const [uf, setUf] = useState("SP");
  const [error, setError] = useState("");

  useEffect(() => {
    let ignore = false;
    async function checkProfile() {
      if (!getStoredToken()) {
        router.push(`/login?next=${encodeURIComponent(next)}`);
        return;
      }
      const profile = await apiFetch<UserProfile>("/api/v1/me", { auth: true });
      if (!ignore && profile.uf) {
        router.push(next);
      }
    }
    checkProfile().catch(() => undefined);
    return () => {
      ignore = true;
    };
  }, [next, router]);

  async function saveUf() {
    try {
      await apiFetch<UserProfile>("/api/v1/me", {
        auth: true,
        method: "PUT",
        body: { uf },
      });
      router.push(next);
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : "Failed to save UF");
    }
  }

  return (
    <div className="mx-auto max-w-xl rounded border border-slate-300 bg-white p-6">
      <h1 className="text-2xl font-bold">Set your UF</h1>
      <p className="mt-2 text-slate-700">
        Your state is required for state-scoped similarity ranking.
      </p>
      {error ? <ErrorMessage message={error} /> : null}
      <label className="mt-4 flex flex-col text-sm">
        UF
        <select
          className="rounded border border-slate-300 px-2 py-1"
          data-testid="uf-select"
          onChange={(event) => setUf(event.target.value)}
          value={uf}
        >
          {BRAZILIAN_UFS.map((item) => (
            <option key={item} value={item}>
              {item}
            </option>
          ))}
        </select>
      </label>
      <button
        className="mt-4 rounded bg-slate-950 px-4 py-2 text-white"
        data-testid="save-uf"
        onClick={saveUf}
        type="button"
      >
        Save UF
      </button>
    </div>
  );
}
