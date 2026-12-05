import fieldMapJson from "./field_map.json";
import type { Lang } from "../i18n";
import { fmtEur, fmtNum, fmtPct } from "./format";

export type FieldMapRow = {
  input_name: string;
  output_location: string;
  display_label: { en: string; fi: string; [k: string]: string };
  fidelity_rule: string;
  format: string;
  engine_keys?: string[];
  components?: string[];
};

export type FieldSummaryRow = {
  input_name: string;
  output_location: string;
  label: string;
  label_en?: string;
  label_fi?: string;
  value: unknown;
  display: string;
  display_en?: string;
  display_fi?: string;
  source?: string | null;
  format?: string;
};

const FIELD_MAP: FieldMapRow[] = (fieldMapJson as { fields: FieldMapRow[] }).fields;

export function getFieldMap(): FieldMapRow[] {
  return FIELD_MAP;
}

function readLocation(
  params: Record<string, unknown> | undefined,
  options: Record<string, unknown> | undefined,
  location: string,
): unknown {
  const parts = location.split(".");
  const root = parts[0];
  let cur: unknown =
    root === "options" ? options || {} : params || {};
  for (const part of parts.slice(1)) {
    if (cur == null || typeof cur !== "object") return undefined;
    cur = (cur as Record<string, unknown>)[part];
  }
  return cur;
}

function formatValue(row: FieldMapRow, value: unknown, lang: Lang): string {
  if (value == null) return "—";
  if (row.format === "eur") {
    const n = Number(value);
    return Number.isFinite(n) ? fmtEur(n, lang) : String(value);
  }
  if (row.format === "fraction") {
    const n = Number(value);
    return Number.isFinite(n) ? fmtPct(n, lang) : String(value);
  }
  if (row.format === "percent") {
    const n = Number(value);
    return Number.isFinite(n) ? `${fmtNum(n, lang, 1)}%` : String(value);
  }
  if (row.format === "days") {
    const n = Number(value);
    return Number.isFinite(n) ? `${fmtNum(n, lang, 0)} ${lang === "fi" ? "pv" : "days"}` : String(value);
  }
  if (row.format === "count") {
    const n = Number(value);
    return Number.isFinite(n) ? fmtNum(n, lang, 0) : String(value);
  }
  if (row.format === "one_off_events") {
    if (!Array.isArray(value) || value.length === 0) return "—";
    return value
      .map((ev) => {
        const e = ev as Record<string, unknown>;
        const amt = Number(e.amount_eur);
        const amtS = Number.isFinite(amt) ? fmtEur(amt, lang) : String(e.amount_eur);
        return `${amtS} · month ${e.month_index} · ${e.direction}`;
      })
      .join("; ");
  }
  return String(value);
}

/** Build Run summary rows from the single field-map config (no hard-coded labels). */
export function buildFieldSummaryFromMap(
  params: Record<string, unknown> | undefined,
  options: Record<string, unknown> | undefined,
  lang: Lang,
): FieldSummaryRow[] {
  const sources = (params?.field_sources || {}) as Record<string, string>;
  return FIELD_MAP.map((row) => {
    const value = readLocation(params, options, row.output_location);
    const label = row.display_label[lang] || row.display_label.en || row.input_name;
    const keys = [row.output_location.split(".").pop()!, row.input_name, ...(row.engine_keys || [])];
    let source: string | null | undefined;
    let sawDerived = false;
    let sawOther: string | null = null;
    for (const key of keys) {
      if (sources[key] === "stated") {
        source = "stated";
        break;
      }
      if (sources[key] === "derived") sawDerived = true;
      else if (sources[key] != null && sawOther == null) sawOther = sources[key];
    }
    if (source == null) source = sawDerived ? "derived" : sawOther;
    return {
      input_name: row.input_name,
      output_location: row.output_location,
      label,
      label_en: row.display_label.en,
      label_fi: row.display_label.fi,
      value,
      display: formatValue(row, value, lang),
      source,
      format: row.format,
    };
  });
}

/** Prefer server-built field_summary; fall back to local map copy. */
export function resolveFieldSummary(
  summary: {
    field_summary?: FieldSummaryRow[];
    parameters?: Record<string, unknown>;
    options?: Record<string, unknown>;
  } | null | undefined,
  lang: Lang,
): FieldSummaryRow[] {
  if (summary?.field_summary && summary.field_summary.length > 0) {
    return summary.field_summary.map((row) => ({
      ...row,
      label:
        lang === "fi"
          ? row.label_fi || row.label
          : row.label_en || row.label,
      // Rows store both languages; older runs only have the generate-time display.
      display: (lang === "fi" ? row.display_fi : row.display_en) || row.display,
    }));
  }
  return buildFieldSummaryFromMap(summary?.parameters, summary?.options, lang);
}

export type AssumedRow = { field: string; value: unknown; source?: string | null };
export type AssumedDisplayRow = { field: string; label: string; display: string; source?: string | null };

/** Plain names for model parameters that the field map does not list. Unknown keys fall back to a readable form of the key. */
const EXTRA_LABELS: Record<string, { en: string; fi: string; format?: "share" | "eur" }> = {
  cost_shares_of_revenue: { en: "Costs as a share of sales", fi: "Kulut osuutena myynnistä" },
  materials: { en: "Materials, share of sales", fi: "Aineet, osuus myynnistä", format: "share" },
  services: { en: "Services, share of sales", fi: "Palvelut, osuus myynnistä", format: "share" },
  personnel: { en: "Personnel, share of sales", fi: "Henkilöstö, osuus myynnistä", format: "share" },
  other: { en: "Other costs, share of sales", fi: "Muut kulut, osuus myynnistä", format: "share" },
  partly_fixed_costs: { en: "Some costs stay fixed when sales change", fi: "Osa kuluista pysyy kiinteinä myynnin muuttuessa" },
  monthly_revenue_factors: { en: "Monthly sales pattern", fi: "Myynnin kuukausivaihtelu" },
  days_sales_outstanding_end: { en: "DSO at the end", fi: "DSO lopussa" },
};

function readableKey(key: string): string {
  const words = key.replace(/_eur$/, "").replace(/[_.]+/g, " ").trim();
  return words.charAt(0).toUpperCase() + words.slice(1);
}

function displayAssumed(value: unknown, lang: Lang, format?: "share" | "eur", key = ""): string {
  if (value == null || value === "") return "—";
  if (typeof value === "boolean") return value ? (lang === "fi" ? "kyllä" : "yes") : lang === "fi" ? "ei" : "no";
  if (typeof value === "number") {
    if (format === "share") return fmtPct(value, lang);
    if (format === "eur" || key.endsWith("_eur")) return fmtEur(value, lang);
    return fmtNum(value, lang, Number.isInteger(value) ? 0 : 2);
  }
  if (Array.isArray(value)) return value.length ? value.map((v) => displayAssumed(v, lang)).join(", ") : "—";
  if (typeof value === "object") {
    return Object.entries(value as Record<string, unknown>)
      .map(([k, v]) => {
        const meta = EXTRA_LABELS[k];
        return `${meta ? meta[lang] : readableKey(k)}: ${displayAssumed(v, lang, meta?.format, k)}`;
      })
      .join("; ");
  }
  return String(value);
}

/**
 * Assumed values that the field map rows above do not already show, in plain words.
 * Values the map covers (through its locations and engine keys) are left out, and a
 * group (for example cost shares) is shown once even when its parts are listed too.
 */
export function extraAssumedRows(rows: AssumedRow[] | null | undefined, lang: Lang): AssumedDisplayRow[] {
  const covered = new Set<string>();
  for (const row of FIELD_MAP) {
    covered.add(row.input_name);
    covered.add(row.output_location.split(".").pop()!);
    for (const key of row.engine_keys || []) covered.add(key);
  }
  const list = rows || [];
  const fields = new Set(list.map((r) => r.field));
  const out: AssumedDisplayRow[] = [];
  for (const row of list) {
    const parts = row.field.split(".");
    if (covered.has(parts[0])) continue;
    // A part of a group (cost_shares_of_revenue.materials) when the whole group has its own row.
    if (parts.length > 1 && fields.has(parts[0])) continue;
    const meta = EXTRA_LABELS[parts[parts.length - 1]] ?? EXTRA_LABELS[row.field];
    const label =
      parts.length > 1 && !meta
        ? `${EXTRA_LABELS[parts[0]]?.[lang] ?? readableKey(parts[0])}: ${readableKey(parts[parts.length - 1])}`
        : meta
          ? meta[lang]
          : readableKey(row.field);
    out.push({
      field: row.field,
      label,
      display: displayAssumed(row.value, lang, meta?.format, row.field),
      source: row.source,
    });
  }
  return out;
}
