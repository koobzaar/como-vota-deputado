"use client";

import { useRouter, useSearchParams } from "next/navigation";
import { Suspense, useState } from "react";

import { apiFetch } from "@/lib/api";
import { defaultDevToken, setStoredToken } from "@/lib/auth";
import type { UserProfile } from "@/lib/types";

export default function LoginPage() {
  return (
    <Suspense fallback={<div>Loading...</div>}>
      <LoginContent />
    </Suspense>
  );
}

function LoginContent() {
  const router = useRouter();
  const searchParams = useSearchParams();
  const [token, setToken] = useState(defaultDevToken());
  const [status, setStatus] = useState("");
  const next = searchParams.get("next") || "/similarity";

  async function signIn() {
    setStatus("Signing in...");
    setStoredToken(token);
    const profile = await apiFetch<UserProfile>("/api/v1/me", { auth: true });
    if (!profile.uf) {
      router.push(`/onboarding?next=${encodeURIComponent(next)}`);
      return;
    }
    router.push(next);
  }

  return (
    <div className="mx-auto max-w-xl rounded border border-slate-300 bg-white p-6">
      <h1 className="text-2xl font-bold">Development login</h1>
      <p className="mt-2 text-slate-700">
        This development login enables opinions and similarity testing against real legislative
        data. Astraea does not need your name, email, or profile photo in the current backend.
      </p>
      <label className="mt-4 flex flex-col text-sm">
        Bearer subject
        <input
          className="rounded border border-slate-300 px-2 py-1"
          onChange={(event) => setToken(event.target.value)}
          value={token}
        />
      </label>
      <button
        className="mt-4 rounded bg-slate-950 px-4 py-2 text-white"
        data-testid="login-button"
        onClick={signIn}
        type="button"
      >
        Sign in
      </button>
      {status ? <p className="mt-2 text-sm text-slate-600">{status}</p> : null}
    </div>
  );
}
