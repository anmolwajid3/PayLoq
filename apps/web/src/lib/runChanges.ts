import type { RunChange } from "../api";
import { fmtEur } from "./format";

type Lang = "fi" | "en";

/** One side of a change, written the way the field is shown elsewhere. */
export function formatChangeValue(change: RunChange, value: unknown, lang: Lang): string {
  if (value === null || value === undefined || value === "") return "—";
  if (typeof value !== "number") return String(value);
  const locale = lang === "fi" ? "fi-FI" : "en-GB";
  switch (change.format) {
    case "eur":
      return fmtEur(value, lang);
    case "percent":
      return `${value.toLocaleString(locale, { maximumFractionDigits: 2 })} %`;
    case "days":
      return `${value.toLocaleString(locale)} ${lang === "fi" ? "pv" : "days"}`;
    case "months":
      return `${value} ${lang === "fi" ? "kk" : "months"}`;
    case "factor":
      return `× ${value.toLocaleString(locale, { maximumFractionDigits: 3 })}`;
    default:
      return value.toLocaleString(locale);
  }
}

export function changeLabel(change: RunChange, lang: Lang): string {
  return change.label?.[lang] || change.label?.en || change.path;
}
