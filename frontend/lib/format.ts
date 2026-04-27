import type { PropositionSummary } from "./types";

export function propositionLabel(proposition: PropositionSummary): string {
  return `${proposition.type_acronym} ${proposition.number}/${proposition.year}`;
}

export function formatDate(value: string | null): string {
  if (!value) {
    return "No date";
  }
  return new Intl.DateTimeFormat("pt-BR", {
    dateStyle: "medium",
    timeStyle: "short",
  }).format(new Date(value));
}

export function formatDateOnly(value: string | null): string {
  if (!value) {
    return "No date";
  }
  return new Intl.DateTimeFormat("pt-BR", {
    dateStyle: "medium",
  }).format(new Date(value));
}

export function formatPercent(value: number): string {
  return new Intl.NumberFormat("pt-BR", {
    style: "percent",
    maximumFractionDigits: 1,
  }).format(value);
}

export function formatCurrency(value: number): string {
  return new Intl.NumberFormat("pt-BR", {
    style: "currency",
    currency: "BRL",
    maximumFractionDigits: 2,
  }).format(value);
}

export function formatInteger(value: number): string {
  return new Intl.NumberFormat("pt-BR").format(value);
}

export function monthLabel(month: number): string {
  const reference = new Date(Date.UTC(2026, Math.max(0, month - 1), 1));
  return new Intl.DateTimeFormat("pt-BR", { month: "short" })
    .format(reference)
    .replace(".", "")
    .toUpperCase();
}

export function formatScore(value: number): string {
  return new Intl.NumberFormat("pt-BR", {
    style: "percent",
    maximumFractionDigits: 0,
  }).format(value);
}

export function truncate(value: string, maxLength = 180): string {
  if (value.length <= maxLength) {
    return value;
  }
  return `${value.slice(0, maxLength - 1)}...`;
}

export function propositionStateLabel(value: string | null): string {
  switch (value) {
    case "ENACTED":
      return "Transformada em lei";
    case "APPROVED":
      return "Aprovada";
    case "REJECTED":
      return "Rejeitada";
    case "IN_PROGRESS":
      return "Em tramitacao";
    default:
      return "Estado indefinido";
  }
}
