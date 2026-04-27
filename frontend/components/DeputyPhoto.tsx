import type { LegislatorSummary } from "@/lib/types";

export function DeputyPhoto({ legislator, size = "md" }: { legislator: LegislatorSummary; size?: "sm" | "md" }) {
  const className = size === "sm" ? "h-12 w-12" : "h-20 w-20";
  if (!legislator.photo_url) {
    return (
      <div
        className={`${className} flex shrink-0 items-center justify-center rounded bg-slate-200 text-xs font-bold text-slate-600`}
        data-testid="photo-placeholder"
      >
        No photo
      </div>
    );
  }
  return (
    <img
      alt={`Photo of ${legislator.name}`}
      className={`${className} shrink-0 rounded object-cover`}
      src={legislator.photo_url}
    />
  );
}
