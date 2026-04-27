import type { ReadonlyURLSearchParams } from "next/navigation";

export function queryValue(searchParams: ReadonlyURLSearchParams, key: string, fallback = "") {
  return searchParams.get(key) || fallback;
}

export function queryNumber(searchParams: ReadonlyURLSearchParams, key: string, fallback: number) {
  const value = Number(searchParams.get(key));
  return Number.isFinite(value) && value > 0 ? value : fallback;
}

export function nextQuery(
  searchParams: ReadonlyURLSearchParams,
  updates: Record<string, string | number | null>,
): string {
  const next = new URLSearchParams(searchParams.toString());
  Object.entries(updates).forEach(([key, value]) => {
    if (value === null || value === "") {
      next.delete(key);
    } else {
      next.set(key, String(value));
    }
  });
  return next.toString();
}
