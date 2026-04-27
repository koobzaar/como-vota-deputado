import type { WeightValue } from "./types";

export const BRAZILIAN_UFS = [
  "AC",
  "AL",
  "AP",
  "AM",
  "BA",
  "CE",
  "DF",
  "ES",
  "GO",
  "MA",
  "MT",
  "MS",
  "MG",
  "PA",
  "PB",
  "PR",
  "PE",
  "PI",
  "RJ",
  "RN",
  "RS",
  "RO",
  "RR",
  "SC",
  "SP",
  "SE",
  "TO",
];

export const WEIGHT_OPTIONS: { label: string; value: WeightValue }[] = [
  { label: "Low", value: 0.5 },
  { label: "Normal", value: 1.0 },
  { label: "High", value: 2.0 },
];

export const PROPOSITION_TYPES = ["", "PL", "PEC", "PLP", "MPV"];
