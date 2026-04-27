import type { VoteValue } from "@/lib/types";

const voteClasses: Record<VoteValue, string> = {
  SIM: "border-green-700 bg-green-50 text-green-800",
  NAO: "border-red-700 bg-red-50 text-red-800",
  ABSTENCAO: "border-amber-700 bg-amber-50 text-amber-800",
  AUSENCIA: "border-slate-700 bg-slate-100 text-slate-800",
};

export function VoteBadge({ value }: { value: VoteValue }) {
  return (
    <span className={`rounded border px-2 py-1 text-xs font-bold ${voteClasses[value]}`}>
      {value}
    </span>
  );
}

export function ConfidenceBadge({ value }: { value: "LOW" | "MEDIUM" | "HIGH" }) {
  const classes = {
    LOW: "border-amber-700 bg-amber-50 text-amber-800",
    MEDIUM: "border-blue-700 bg-blue-50 text-blue-800",
    HIGH: "border-green-700 bg-green-50 text-green-800",
  }[value];
  return <span className={`rounded border px-2 py-1 text-xs font-bold ${classes}`}>{value}</span>;
}
