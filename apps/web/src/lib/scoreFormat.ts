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
