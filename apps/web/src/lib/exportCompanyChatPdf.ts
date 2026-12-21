import { jsPDF } from "jspdf";
import autoTable from "jspdf-autotable";
import type { ChatLogEntry, CompanySession } from "../api";
import type { Lang } from "../i18n";
import {
  C,
  CONTENT_W,
  MARGIN,
  TABLE_BASE,
  afterTable,
  bodyText,
  cards,
  cashChartsSection,
  cashTables,
  chatSection,
  drawCover,
  drawPageChrome,
  fileHeading,
  formatWhen,
  markdownBlock,
  monthlyTables,
  rawJson,
  sectionTitle,
  subTitle,
  withSafeText,
  type CashAndInvoices,
  type MonthlyReports,
  type PdfDoc,
} from "./exportRunPdf";
import { fmtEur } from "./format";

const L = {
  title: { fi: "Yrityksen tiedot", en: "Company data" },
  files: { fi: "Ladatut tiedostot", en: "Uploaded files" },
  file: { fi: "Tiedosto", en: "File" },
  kind: { fi: "Tyyppi", en: "Type" },
  notes: { fi: "Huomiot tiedostoista", en: "Notes on the files" },
  keyFigures: { fi: "Keskeiset luvut", en: "Key figures" },
  allFigures: { fi: "Kaikki koodin laskemat luvut", en: "All figures worked out by code" },
  figure: { fi: "Luku", en: "Figure" },
  value: { fi: "Arvo", en: "Value" },
  report: { fi: "Tilannekatsaus", en: "Situation report" },
  reportNone: {
    fi: "Tilannekatsausta ei ole vielä tehty tässä istunnossa.",
    en: "No situation report has been written in this session yet.",
  },
  qaNone: {
    fi: "Tässä istunnossa ei ole vielä kysytty mitään.",
    en: "No questions have been asked in this session yet.",
  },
  model: { fi: "Malli", en: "Model" },
  expires: { fi: "Istunto päättyy", en: "Session ends in" },
  appendix: { fi: "Liite: ladatut tiedot taulukoina", en: "Appendix: uploaded data as tables" },
  appendixLead: {
    fi: "Ladatut tiedostot taulukoina. Pitkistä taulukoista näytetään alku.",
    en: "The uploaded files as tables. Long tables show their first rows.",
  },
  privacy: {
    fi: "Istunnon tiedot hävitetään uloskirjautumisessa tai istunnon vanhetessa — niitä ei tallenneta pysyvästi.",
    en: "Session data is discarded on logout or when the session expires — it is not stored permanently.",
  },
  yes: { fi: "kyllä", en: "yes" },
  no: { fi: "ei", en: "no" },
};

function l(key: keyof typeof L, lang: Lang): string {
  return L[key][lang];
}

type Summary = {
  key_figures?: Record<string, unknown>;
  cash_and_invoices?: CashAndInvoices | null;
  monthly_reports?: MonthlyReports | null;
  tables?: Record<string, unknown>;
};

const MONEY_KEYS = /(^|_)eur$/;
const MAX_TABLE_ROWS = 40;
const MAX_TABLE_COLS = 9;

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

/** "open_sales_invoices_total_eur" -> "Open sales invoices total (EUR)". */
export function humanKey(key: string, withUnit = true): string {
  if (key === "eur") return "EUR";
  const eur = /_eur$/.test(key);
  const words = key.replace(/_eur$/, "").replace(/_/g, " ").trim();
  const text = words ? words[0].toUpperCase() + words.slice(1) : "";
  return eur && withUnit ? `${text} (EUR)` : text;
}

/** The amount a figure is about: a change or amount before a from/to balance. */
function mainMoneyKey(value: Record<string, unknown>): string | undefined {
  const keys = Object.keys(value).filter((k) => (MONEY_KEYS.test(k) || k === "eur") && typeof value[k] === "number");
  return (
    keys.find((k) => k.startsWith("change")) ??
    keys.find((k) => !/^(from|to)_/.test(k)) ??
    keys[0]
  );
}

function scalar(key: string, value: unknown, lang: Lang): string {
  if (value === null || value === undefined || value === "") return "—";
  if (typeof value === "boolean") return value ? l("yes", lang) : l("no", lang);
  if (typeof value === "number") {
    if (MONEY_KEYS.test(key)) return fmtEur(value, lang);
    return value.toLocaleString(lang === "fi" ? "fi-FI" : "en-GB");
  }
  return String(value);
}

/** Any figure (number, object, list of objects) as one readable line per item. */
export function describeFigure(key: string, value: unknown, lang: Lang): string {
  if (Array.isArray(value)) {
    if (!value.length) return "—";
    return value.map((item) => describeFigure(key, item, lang)).join("\n");
  }
  if (isRecord(value)) {
    return Object.entries(value)
      .map(([k, v]) => `${humanKey(k)}: ${isRecord(v) || Array.isArray(v) ? JSON.stringify(v) : scalar(k, v, lang)}`)
      .join(" · ");
  }
  return scalar(key, value, lang);
}

/** The money amount a figure stands for, with a short hint (date, week, count). */
function cardFor(
  key: string,
  value: unknown,
  lang: Lang,
): { label: string; value: string; hint?: string; tone?: "bad" | "good" } | null {
  if (typeof value === "number" && MONEY_KEYS.test(key)) {
    return { label: humanKey(key, false), value: fmtEur(value, lang), tone: value < 0 ? "bad" : undefined };
  }
  if (!isRecord(value)) return null;
  const moneyKey = mainMoneyKey(value);
  if (!moneyKey) return null;
  const amount = value[moneyKey] as number;
  const hint = Object.entries(value)
    .filter(([k, v]) => k !== moneyKey && !MONEY_KEYS.test(k) && k !== "eur" && (typeof v === "string" || typeof v === "number"))
    .map(([, v]) => String(v))
    .slice(0, 2)
    .join(" · ");
  return { label: humanKey(key, false), value: fmtEur(amount, lang), hint: hint || undefined, tone: amount < 0 ? "bad" : undefined };
}

function fileKind(name: string): string {
  const ext = name.split(".").pop()?.toLowerCase() ?? "";
  return ext ? ext.toUpperCase() : "—";
}

/** Rows of an uploaded table (list of objects or list of lists) as head + body. */
function asTable(rows: unknown[]): { head: string[]; body: string[][] } | null {
  const sample = rows.slice(0, MAX_TABLE_ROWS);
  if (!sample.length) return null;
  if (sample.every(isRecord)) {
    const keys: string[] = [];
    for (const row of sample as Record<string, unknown>[]) {
      for (const k of Object.keys(row)) if (!keys.includes(k)) keys.push(k);
    }
    const head = keys.slice(0, MAX_TABLE_COLS);
    return {
      head,
      body: (sample as Record<string, unknown>[]).map((row) =>
        head.map((k) => (isRecord(row[k]) || Array.isArray(row[k]) ? JSON.stringify(row[k]) : String(row[k] ?? ""))),
      ),
    };
  }
  if (sample.every(Array.isArray)) {
    const [first, ...rest] = sample as unknown[][];
    const width = Math.min(MAX_TABLE_COLS, Math.max(...sample.map((r) => (r as unknown[]).length)));
    const cell = (v: unknown) => (v === null || v === undefined ? "" : String(v));
    return {
      head: Array.from({ length: width }, (_, i) => cell(first[i])),
      body: rest.map((r) => Array.from({ length: width }, (_, i) => cell(r[i]))),
    };
  }
  return null;
}

function uploadedTables(doc: PdfDoc, y: number, tables: Record<string, unknown>): number {
  for (const [name, content] of Object.entries(tables)) {
    y = fileHeading(doc, y, name);
    const sheets: [string, unknown][] = Array.isArray(content)
      ? [["", content]]
      : isRecord(content)
        ? Object.entries(content)
        : [["", content]];
    for (const [sheet, rows] of sheets) {
      const table = Array.isArray(rows) ? asTable(rows) : null;
      if (sheet && sheets.length > 1) y = subTitle(doc, sheet, y);
      if (table) {
        autoTable(doc, {
          ...TABLE_BASE,
          startY: y,
          head: [table.head],
          body: table.body,
          styles: { ...TABLE_BASE.styles, fontSize: 6.8, cellPadding: 1 },
        });
        y = afterTable(doc, y);
      } else {
        y = rawJson(doc, y, rows);
      }
    }
  }
  return y;
}

/** The session's question/answer turns in the shape the run PDF draws. */
export function sessionQa(session: CompanySession): ChatLogEntry[] {
  const out: ChatLogEntry[] = [];
  session.chat.forEach((turn, i) => {
    if (turn.role !== "user") return;
    const next = session.chat[i + 1];
    const answer = next && next.role !== "user" ? next.content : null;
    out.push({
      id: `company-${i}`,
      at: new Date(turn.at < 1e12 ? turn.at * 1000 : turn.at).toISOString(),
      question: turn.content,
      status: answer ? "answered" : "failed",
      answer,
      reason: answer ? null : "—",
      llm_adapter: session.model ? "ollama" : null,
      llm_model: session.model,
    });
  });
  return out;
}

export function buildCompanyPdf(session: CompanySession, lang: Lang): jsPDF {
  const doc = withSafeText(new jsPDF({ unit: "mm", format: "a4" }) as PdfDoc);
  const summary = (session.figure_summary ?? {}) as Summary;
  const cash = isRecord(summary.cash_and_invoices) ? summary.cash_and_invoices : null;
  const monthly = isRecord(summary.monthly_reports) ? summary.monthly_reports : null;
  const keyFigures = isRecord(summary.key_figures) ? summary.key_figures : {};
  const created = formatWhen(session.created_at * 1000, lang);

  let y = drawCover(doc, {
    title: l("title", lang),
    subtitle: session.filenames.join(", "),
    meta: [
      session.model ? `${l("model", lang)}: ${session.model}` : "",
      created,
      `${l("expires", lang)} ${Math.max(0, Math.round(session.ttl_remaining_s / 60))} min`,
    ],
  });

  // Uploaded files
  y = sectionTitle(doc, l("files", lang), y);
  autoTable(doc, {
    ...TABLE_BASE,
    startY: y,
    head: [[l("file", lang), l("kind", lang)]],
    body: session.filenames.map((name) => [name, fileKind(name)]),
    columnStyles: { 1: { cellWidth: 24 } },
  });
  y = afterTable(doc, y);
  if (session.notes.length) {
    y = bodyText(doc, l("notes", lang), y, { style: "bold", size: 9 });
    for (const note of session.notes) y = bodyText(doc, `• ${note}`, y, { x: MARGIN + 2, width: CONTENT_W - 2, size: 8.5 });
    y += 2;
  }
  y = bodyText(doc, l("privacy", lang), y, { size: 7.8, color: C.muted }) + 2;

  // Key figures: cards for the money figures, then every figure as a table
  const figureEntries = Object.entries(keyFigures);
  if (figureEntries.length) {
    y = sectionTitle(doc, l("keyFigures", lang), y);
    const cardItems = figureEntries
      .map(([k, v]) => cardFor(k, v, lang))
      .filter((c): c is NonNullable<typeof c> => c !== null)
      .slice(0, 8);
    if (cardItems.length) y = cards(doc, y, cardItems);
  }

  // Charts from the uploaded pack files
  y = cashChartsSection(doc, y, {
    months: monthly?.months ?? [],
    history: cash?.balance_history ?? [],
    projection: cash?.projection_from_open_invoices ?? [],
    lang,
  });

  // Situation report
  y = sectionTitle(doc, l("report", lang), y);
  if (session.situation_report?.trim()) {
    y = markdownBlock(doc, y, session.situation_report, { size: 9.2 });
  } else {
    y = bodyText(doc, l("reportNone", lang), y, { color: C.muted });
  }
  y += 2;

  // Questions and answers
  y = chatSection(doc, y, sessionQa(session), lang, l("qaNone", lang));

  // Every figure the code worked out
  if (figureEntries.length) {
    y = sectionTitle(doc, l("allFigures", lang), y);
    autoTable(doc, {
      ...TABLE_BASE,
      startY: y,
      head: [[l("figure", lang), l("value", lang)]],
      body: figureEntries.map(([k, v]) => [humanKey(k), describeFigure(k, v, lang)]),
      columnStyles: { 0: { cellWidth: 58, fontStyle: "bold" } },
      styles: { ...TABLE_BASE.styles, fontSize: 7.6 },
    });
    y = afterTable(doc, y);
  }

  // Appendix: the uploaded data as tables
  const tables = isRecord(summary.tables) ? summary.tables : null;
  if (monthly || cash || (tables && Object.keys(tables).length)) {
    doc.addPage();
    y = MARGIN + 6;
    y = sectionTitle(doc, l("appendix", lang), y);
    y = bodyText(doc, l("appendixLead", lang), y, { size: 8.5, color: C.muted }) + 2;
    if (monthly) {
      y = fileHeading(doc, y, "monthly_reports.json");
      y = monthlyTables(doc, y, monthly, lang);
    }
    if (cash) {
      y = fileHeading(doc, y, "cash_and_invoices.json");
      y = cashTables(doc, y, cash, lang);
    }
    if (tables) y = uploadedTables(doc, y, tables);
  }

  drawPageChrome(doc, {
    header: `${l("title", lang)} · ${session.filenames.length} ${l("files", lang).toLowerCase()}`,
    footer: `Liquidity Lab · ${l("title", lang).toLowerCase()}`,
  });
  return doc;
}

export function exportCompanyChatPdf(session: CompanySession, lang: Lang): void {
  buildCompanyPdf(session, lang).save("liquidity-lab-company-data.pdf");
}
