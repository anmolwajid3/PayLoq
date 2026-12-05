export function formatScore(value: number | null | undefined, lang: "fi" | "en"): string {
  if (value == null || Number.isNaN(value)) return "—";
  return new Intl.NumberFormat(lang === "fi" ? "fi-FI" : "en-GB", {
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
  }).format(value);
}

export function formatLatencyMs(value: number | null | undefined, lang: "fi" | "en"): string {
  if (value == null || Number.isNaN(value)) return "—";
  const whole = Math.round(value);
  const digits = new Intl.NumberFormat(lang === "fi" ? "fi-FI" : "en-GB", {
    maximumFractionDigits: 0,
  }).format(whole);
  return `${digits} ms`;
}

export function formatTokens(value: number | null | undefined, lang: "fi" | "en"): string {
  if (value == null || Number.isNaN(value)) return "—";
  return new Intl.NumberFormat(lang === "fi" ? "fi-FI" : "en-GB", {
    maximumFractionDigits: 0,
  }).format(Math.round(value));
}

/** Euros with enough decimals to tell small per-run costs apart (0,0042 €). */
export function formatEuroSmall(value: number | null | undefined, lang: "fi" | "en"): string {
  if (value == null || Number.isNaN(value)) return "—";
  const abs = Math.abs(value);
  const digits = abs >= 1 ? 2 : abs >= 0.01 ? 3 : 4;
  const text = new Intl.NumberFormat(lang === "fi" ? "fi-FI" : "en-GB", {
    minimumFractionDigits: digits,
    maximumFractionDigits: digits,
  }).format(value);
  return `${text} €`;
}
