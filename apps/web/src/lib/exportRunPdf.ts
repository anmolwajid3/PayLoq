import { jsPDF } from "jspdf";
import autoTable from "jspdf-autotable";
import * as api from "../api";
import type { ChatLogEntry, Run } from "../api";
import type { Lang } from "../i18n";
import { t } from "../i18n";
import { fmtEur } from "./format";
import { itemLabel } from "./itemLabels";
import { extraAssumedRows, resolveFieldSummary } from "./fieldSummary";
import { issueExplanation, issueTitle } from "./issueText";
import { changeLabel, formatChangeValue } from "./runChanges";
import { formatLlmLabel } from "./llmLabel";
import { fiBandLabel, fieldSourceLabel, isJudgeOff, sourceLabel, textsOriginText } from "./runSource";

export type RGB = [number, number, number];
type Series = { label: string; values: number[]; color: RGB };

export type PdfDoc = jsPDF & {
  lastAutoTable?: { finalY: number };
};

/** Data files of the run, loaded before the PDF is drawn. Missing files are skipped. */
export const CLIENT_FILES = [
  "financial_statement.json",
  "accounts_receivable.json",
  "accounts_payable.json",
  "cashflow_forecast.json",
  "creditor_report.json",
  "slump_warning.json",
] as const;

export type ClientFileName = (typeof CLIENT_FILES)[number];

export type RunPdfData = {
  chat?: ChatLogEntry[];
  input?: Record<string, unknown> | null;
  monthly?: MonthlyReports | null;
  cash?: CashAndInvoices | null;
  /** Client format (pilot) files, keyed by file name; only the files the run has. */
  client?: Partial<Record<ClientFileName, unknown>> | null;
  workbook?: { filename: string; sheets: api.WorkbookSheet[] } | null;
};

export type MonthlyReports = {
  months?: {
    month: string;
    income_statement?: Record<string, number | null>;
    balance_sheet?: {
      assets?: Record<string, number | null>;
      equity_and_liabilities?: Record<string, number | null>;
    };
  }[];
};

export type CashAndInvoices = {
  meta?: { as_of?: string | null };
  balance_history?: { week: number; date: string; balance: number }[];
  open_invoices?: {
    id: string;
    type: string;
    counterparty?: string;
    description?: string;
    issue_date?: string;
    due_date?: string;
    amount_incl_vat?: number;
    status?: string;
  }[];
  projection_from_open_invoices?: {
    week: number;
    week_end: string;
    sales_inflow: number;
    purchase_outflow: number;
    projected_balance: number;
  }[];
};

export const MARGIN = 14;
export const PAGE_W = 210;
export const CONTENT_W = PAGE_W - MARGIN * 2;

export const C = {
  deep: [7, 31, 30] as RGB,
  teal: [18, 63, 60] as RGB,
  tealSoft: [228, 239, 236] as RGB,
  gold: [212, 160, 23] as RGB,
  goldSoft: [250, 243, 220] as RGB,
  ink: [33, 41, 40] as RGB,
  muted: [105, 120, 117] as RGB,
  line: [214, 224, 221] as RGB,
  ok: [36, 140, 100] as RGB,
  okSoft: [226, 244, 236] as RGB,
  danger: [178, 52, 40] as RGB,
  dangerSoft: [251, 232, 229] as RGB,
  inflow: [61, 170, 130] as RGB,
  outflow: [214, 104, 88] as RGB,
};

/** Labels used only in the PDF. */
export const L = {
  noModel: { fi: "kielimallia ei tarvittu", en: "no language model needed" },
  createdBy: { fi: "Lähde", en: "Source" },
  seed: { fi: "siemen", en: "seed" },
  checksPass: { fi: "Tarkistukset OK", en: "Checks pass" },
  checksFail: { fi: "Tarkistuksissa virheitä", en: "Checks found errors" },
  expected: { fi: "odotettu", en: "expected" },
  qa: { fi: "Virtuaalikirjanpitäjän kysymykset ja vastaukset", en: "Virtual accountant questions and answers" },
  qaNone: {
    fi: "Tässä ajossa ei ole vielä kysytty mitään.",
    en: "No questions have been asked on this run yet.",
  },
  qaCount: { fi: "kysymystä", en: "questions" },
  answered: { fi: "vastattu", en: "answered" },
  withheld: { fi: "vastaus pidätetty", en: "answer withheld" },
  failed: { fi: "epäonnistui", en: "failed" },
  model: { fi: "Malli", en: "Model" },
  override: { fi: "vaihdettu malli", en: "override" },
  question: { fi: "Kysymys", en: "Question" },
  reason: { fi: "Syy", en: "Reason" },
  monthEndCash: { fi: "Kassa kuun lopussa", en: "Month-end cash" },
  weeklyCash: { fi: "Kassa viikoittain", en: "Weekly cash" },
  forecastNote: {
    fi: "Ennuste laskee vain avoimet laskut. Palkat ja muut toistuvat maksut eivät ole mukana.",
    en: "The forecast counts open invoices only. Payroll and other recurring payments are not included.",
  },
  balance: { fi: "Ennustettu saldo", en: "Projected balance" },
  inflow: { fi: "Myyntitulot", en: "Sales inflow" },
  outflow: { fi: "Ostomenot", en: "Purchase outflow" },
  dataFiles: { fi: "Liite: datatiedostot", en: "Appendix: data files" },
  dataFilesLead: {
    fi: "Ajon tiedostot sellaisinaan taulukoina. Samat tiedostot voi ladata ajon sivulta.",
    en: "The run's files, shown as tables. The same files can be downloaded from the run page.",
  },
  incomeStatement: { fi: "Tuloslaskelma kuukausittain", en: "Income statement by month" },
  balanceSheet: { fi: "Tase kuukausittain", en: "Balance sheet by month" },
  balanceHistory: { fi: "Kassan historia viikoittain", en: "Cash balance history by week" },
  openInvoices: { fi: "Avoimet laskut", en: "Open invoices" },
  projection: { fi: "Ennuste avoimista laskuista", en: "Forecast from open invoices" },
  rawJson: { fi: "Tiedosto sellaisenaan", en: "File as written" },
  sheets: { fi: "Välilehdet", en: "Tabs" },
  sheet: { fi: "Välilehti", en: "Tab" },
  rows: { fi: "Rivejä", en: "Rows" },
  cols: { fi: "Sarakkeita", en: "Columns" },
  headers: { fi: "Otsikkorivi", en: "Header row" },
  workbookNote: {
    fi: "Excel-tiedostossa on samat luvut kuin yllä olevissa JSON-tiedostoissa, Excelissä käsiteltävässä muodossa.",
    en: "The workbook holds the same figures as the JSON files above, laid out for Excel.",
  },
  otherFiles: { fi: "Muut tiedostot", en: "Other files" },
  month: { fi: "Kuukausi", en: "Month" },
  week: { fi: "Vk", en: "Wk" },
  date: { fi: "Päivä", en: "Date" },
  change: { fi: "Muutos", en: "Change" },
  type: { fi: "Tyyppi", en: "Type" },
  counterparty: { fi: "Vastapuoli", en: "Counterparty" },
  issued: { fi: "Päivätty", en: "Issued" },
  due: { fi: "Eräpäivä", en: "Due" },
  amount: { fi: "Summa", en: "Amount" },
  status: { fi: "Tila", en: "Status" },
  sales: { fi: "myynti", en: "sales" },
  purchase: { fi: "osto", en: "purchase" },
  total: { fi: "Yhteensä", en: "Total" },
  note: { fi: "huomio", en: "note" },
  overdueSales: { fi: "Erääntyneet myynnit", en: "Overdue sales" },
  targetRef: { fi: "Kassatavoite (viite)", en: "Target cash (reference)" },
  firstNegative: { fi: "Ensimmäinen miinusviikko", en: "First negative week" },
  none: { fi: "ei ennusteessa", en: "not in forecast" },
  field: { fi: "Kenttä", en: "Field" },
  value: { fi: "Arvo", en: "Value" },
} as const;

export function l(key: keyof typeof L, lang: Lang): string {
  return L[key][lang];
}

// --- Text that the built-in PDF fonts can draw ------------------------------------

const REPLACE: Record<string, string> = {
  "Σ": "Sum of",
  "∑": "Sum of",
  "≠": "!=",
  "Δ": "change",
  "∞": "infinity",
  "√": "sqrt",
  "∙": "·",
  // Letters with no decomposed base letter.
  "Ł": "L",
  "ł": "l",
  "Đ": "D",
  "đ": "d",
  "ı": "i",
  "⋅": "·",
  "−": "-",
  "‐": "-",
  "‑": "-",
  " ": " ",
  " ": " ",
  "​": "",
  "→": "->",
  "←": "<-",
  "↑": "^",
  "↓": "v",
  "↔": "<->",
  "≈": "~",
  "≤": "<=",
  "≥": ">=",
  "★": "*",
  "✓": "OK",
  "✗": "x",
  "⚠": "!",
  "✎": "",
  "◎": "o",
};
// Characters outside Latin-1 that the standard PDF fonts (WinAnsi) still contain.
const WIN_ANSI_EXTRA = new Set(
  "€‚ƒ„…†‡ˆ‰Š‹ŒŽ‘’“”•–—˜™š›œžŸ".split(""),
);

/** Map characters the standard fonts cannot draw (e.g. the Finnish minus sign). */
export function pdfSafe(text: string): string {
  let out = "";
  for (const ch of text) {
    if (ch in REPLACE) {
      out += REPLACE[ch];
    } else if (ch.codePointAt(0)! <= 0xff || WIN_ANSI_EXTRA.has(ch)) {
      out += ch;
    } else {
      // Letters with marks the fonts lack (e.g. "ő", "ł") keep their base letter.
      const base = ch.normalize("NFKD").replace(/[\u0300-\u036f]/g, "");
      out += base && [...base].every((c) => c.codePointAt(0)! <= 0xff) ? base : "?";
    }
  }
  return out;
}

function sanitize(value: unknown): unknown {
  if (typeof value === "string") return pdfSafe(value);
  if (Array.isArray(value)) return value.map(sanitize);
  return value;
}

/** Every string drawn on the page (also by autoTable) goes through pdfSafe. */
export function withSafeText(doc: PdfDoc): PdfDoc {
  const text = doc.text.bind(doc);
  const split = doc.splitTextToSize.bind(doc);
  const width = doc.getTextWidth.bind(doc);
  const textDim = doc.getTextDimensions.bind(doc);
  doc.text = ((t: string | string[], ...rest: unknown[]) =>
    (text as (...a: unknown[]) => jsPDF)(sanitize(t), ...rest)) as typeof doc.text;
  // autoTable passes a cell's lines as an array; String() would join them with commas.
  doc.splitTextToSize = ((t: string | string[], ...rest: unknown[]) =>
    (split as (...a: unknown[]) => string[])(
      Array.isArray(t) ? t.map((line) => pdfSafe(String(line))) : pdfSafe(String(t)),
      ...rest,
    )) as typeof doc.splitTextToSize;
  doc.getTextWidth = ((t: string) => width(pdfSafe(String(t)))) as typeof doc.getTextWidth;
  doc.getTextDimensions = ((t: string | string[], ...rest: unknown[]) =>
    (textDim as (...a: unknown[]) => { w: number; h: number })(
      sanitize(t),
      ...rest,
    )) as typeof doc.getTextDimensions;
  return doc;
}

// --- Layout helpers ---------------------------------------------------------------

export function pageH(doc: PdfDoc) {
  return doc.internal.pageSize.getHeight();
}

export function ensureSpace(doc: PdfDoc, y: number, needed: number): number {
  if (y + needed > pageH(doc) - 16) {
    doc.addPage();
    return MARGIN + 6;
  }
  return y;
}

export function afterTable(doc: PdfDoc, y: number, gap = 6): number {
  return (doc.lastAutoTable?.finalY ?? y) + gap;
}

export function sectionTitle(doc: PdfDoc, title: string, y: number, minBelow = 24): number {
  y = ensureSpace(doc, y, 12 + minBelow);
  doc.setFillColor(...C.gold);
  doc.rect(MARGIN, y - 4.2, 1.4, 5.6, "F");
  doc.setFont("helvetica", "bold");
  doc.setFontSize(12.5);
  doc.setTextColor(...C.teal);
  doc.text(title, MARGIN + 4, y);
  return y + 6;
}

export function subTitle(doc: PdfDoc, title: string, y: number, minBelow = 18): number {
  y = ensureSpace(doc, y, 8 + minBelow);
  doc.setFont("helvetica", "bold");
  doc.setFontSize(10);
  doc.setTextColor(...C.ink);
  doc.text(title, MARGIN, y);
  return y + 4.5;
}

export function bodyText(
  doc: PdfDoc,
  text: string,
  y: number,
  opts: { x?: number; width?: number; size?: number; color?: RGB; style?: string } = {},
): number {
  const x = opts.x ?? MARGIN;
  const size = opts.size ?? 9;
  doc.setFont("helvetica", opts.style ?? "normal");
  doc.setFontSize(size);
  doc.setTextColor(...(opts.color ?? C.ink));
  const lines = doc.splitTextToSize(text || "—", opts.width ?? CONTENT_W) as string[];
  const lh = size * 0.47;
  for (const line of lines) {
    y = ensureSpace(doc, y, lh + 1);
    doc.text(line, x, y);
    y += lh;
  }
  return y + 1.5;
}

export function pill(doc: PdfDoc, x: number, y: number, text: string, fg: RGB, bg: RGB): number {
  doc.setFont("helvetica", "bold");
  doc.setFontSize(7);
  const w = doc.getTextWidth(text.toUpperCase()) + 4;
  doc.setFillColor(...bg);
  doc.roundedRect(x, y - 3.1, w, 4.4, 1.2, 1.2, "F");
  doc.setTextColor(...fg);
  doc.text(text.toUpperCase(), x + 2, y);
  return x + w + 2;
}

export const TABLE_BASE = {
  margin: { left: MARGIN, right: MARGIN, top: MARGIN + 6 },
  tableWidth: CONTENT_W,
  styles: {
    fontSize: 8,
    cellPadding: 1.4,
    textColor: C.ink,
    lineColor: C.line,
    lineWidth: 0.1,
    overflow: "linebreak" as const,
  },
  headStyles: { fillColor: C.teal, textColor: [255, 255, 255] as RGB, fontStyle: "bold" as const },
  alternateRowStyles: { fillColor: [246, 249, 248] as RGB },
  theme: "grid" as const,
  rowPageBreak: "avoid" as const,
};

function money(v: unknown, lang: Lang): string {
  return typeof v === "number" && Number.isFinite(v) ? fmtEur(v, lang) : "—";
}

function niceTicks(min: number, max: number, count = 4): number[] {
  const span = max - min || 1;
  const raw = span / count;
  const mag = 10 ** Math.floor(Math.log10(raw));
  const step = [1, 2, 2.5, 5, 10].map((m) => m * mag).find((s) => s >= raw) ?? raw;
  const lo = Math.floor(min / step) * step;
  const hi = Math.ceil(max / step) * step;
  const out: number[] = [];
  for (let v = lo; v <= hi + step / 2; v += step) out.push(Math.round(v * 100) / 100);
  return out;
}

function shortEur(v: number, lang: Lang): string {
  const abs = Math.abs(v);
  const sign = v < 0 ? "-" : "";
  if (abs >= 1_000_000) return `${sign}${(abs / 1_000_000).toFixed(1)} M€`;
  if (abs >= 1000) return `${sign}${Math.round(abs / 1000)} k€`;
  return `${sign}${Math.round(abs)} €`.replace(".", lang === "fi" ? "," : ".");
}

/**
 * Line chart with optional bars. Values are drawn on one axis; the zero line is marked
 * and negative points are red.
 */
export function drawChart(
  doc: PdfDoc,
  y: number,
  opts: {
    x?: number;
    width?: number;
    height?: number;
    title: string;
    xLabels: string[];
    lines: Series[];
    bars?: Series[];
    lang: Lang;
  },
): number {
  const x0 = opts.x ?? MARGIN;
  const width = opts.width ?? CONTENT_W;
  const height = opts.height ?? 52;
  const { lang, xLabels } = opts;
  const bars = opts.bars ?? [];
  const allVals = [...opts.lines, ...bars].flatMap((s) => s.values).filter(Number.isFinite);

  doc.setFont("helvetica", "bold");
  doc.setFontSize(9);
  doc.setTextColor(...C.ink);
  doc.text(opts.title, x0, y);
  y += 3;

  if (!allVals.length || !xLabels.length) {
    return bodyText(doc, "—", y + 4);
  }

  const ticks = niceTicks(Math.min(...allVals, 0), Math.max(...allVals, 0));
  const minV = ticks[0];
  const maxV = ticks[ticks.length - 1];
  const span = maxV - minV || 1;
  const leftPad = 15;
  const plotX = x0 + leftPad;
  const plotW = width - leftPad - 2;
  const plotTop = y + 2;
  const plotH = height - 18;
  const plotBottom = plotTop + plotH;
  const yOf = (v: number) => plotBottom - ((v - minV) / span) * plotH;
  const n = xLabels.length;
  const xOf = (i: number) =>
    bars.length ? plotX + ((i + 0.5) / n) * plotW : plotX + (n === 1 ? 0 : (i / (n - 1)) * plotW);

  // Grid + axis labels
  doc.setFont("helvetica", "normal");
  doc.setFontSize(6.5);
  for (const v of ticks) {
    const gy = yOf(v);
    doc.setDrawColor(...(v === 0 ? C.muted : C.line));
    doc.setLineWidth(v === 0 ? 0.35 : 0.15);
    doc.line(plotX, gy, plotX + plotW, gy);
    doc.setTextColor(...C.muted);
    doc.text(shortEur(v, lang), plotX - 1.5, gy + 1, { align: "right" });
  }

  // Bars (grouped)
  if (bars.length) {
    const slot = plotW / n;
    const bw = Math.min(5, (slot * 0.7) / bars.length);
    bars.forEach((s, si) => {
      doc.setFillColor(...s.color);
      s.values.forEach((v, i) => {
        if (!Number.isFinite(v) || v === 0) return;
        const cx = xOf(i) - (bw * bars.length) / 2 + si * bw;
        const top = Math.min(yOf(v), yOf(0));
        doc.rect(cx, top, bw * 0.92, Math.abs(yOf(v) - yOf(0)), "F");
      });
    });
  }

  // Lines with points
  for (const s of opts.lines) {
    doc.setDrawColor(...s.color);
    doc.setLineWidth(0.8);
    for (let i = 0; i < s.values.length - 1; i++) {
      doc.line(xOf(i), yOf(s.values[i]), xOf(i + 1), yOf(s.values[i + 1]));
    }
    const dot = s.values.length <= 14 ? 0.85 : 0;
    s.values.forEach((v, i) => {
      const neg = v < 0;
      if (!dot && !neg) return;
      doc.setFillColor(...(neg ? C.danger : s.color));
      doc.circle(xOf(i), yOf(v), dot || 0.6, "F");
    });
  }

  // X labels
  doc.setFontSize(6.5);
  doc.setTextColor(...C.muted);
  const step = Math.max(1, Math.ceil(n / Math.max(2, Math.floor(plotW / 16))));
  for (let i = 0; i < n; i += step) {
    doc.text(xLabels[i], xOf(i), plotBottom + 4, { align: "center" });
  }

  // Legend
  let lx = plotX;
  const ly = plotBottom + 9.5;
  doc.setFontSize(7);
  for (const s of [...opts.lines, ...bars]) {
    doc.setFillColor(...s.color);
    doc.roundedRect(lx, ly - 2.4, 3.2, 3.2, 0.6, 0.6, "F");
    doc.setTextColor(...C.ink);
    doc.text(s.label, lx + 4.5, ly);
    lx += doc.getTextWidth(s.label) + 10;
  }
  return ly + 6;
}

export function cards(
  doc: PdfDoc,
  y: number,
  items: { label: string; value: string; hint?: string; tone?: "bad" | "good" }[],
  perRow = 4,
): number {
  const gap = 3;
  const w = (CONTENT_W - gap * (perRow - 1)) / perRow;
  const h = 19;
  for (let i = 0; i < items.length; i += perRow) {
    y = ensureSpace(doc, y, h + 3);
    items.slice(i, i + perRow).forEach((card, j) => {
      const x = MARGIN + j * (w + gap);
      const bg = card.tone === "bad" ? C.dangerSoft : card.tone === "good" ? C.okSoft : C.tealSoft;
      doc.setFillColor(...bg);
      doc.roundedRect(x, y, w, h, 1.6, 1.6, "F");
      doc.setFont("helvetica", "normal");
      doc.setFontSize(7);
      doc.setTextColor(...C.muted);
      doc.text((doc.splitTextToSize(card.label, w - 5) as string[])[0], x + 2.5, y + 5);
      doc.setFont("helvetica", "bold");
      doc.setFontSize(12);
      doc.setTextColor(...(card.tone === "bad" ? C.danger : C.teal));
      doc.text((doc.splitTextToSize(card.value, w - 5) as string[])[0], x + 2.5, y + 11.5);
      if (card.hint) {
        doc.setFont("helvetica", "normal");
        doc.setFontSize(6.8);
        doc.setTextColor(...C.muted);
        doc.text((doc.splitTextToSize(card.hint, w - 5) as string[])[0], x + 2.5, y + 16);
      }
    });
    y += h + gap;
  }
  return y + 3;
}

/** Plain text from a model answer written in markdown. */
export function markdownToPlain(text: string): string {
  return text
    .split(/\r?\n/)
    .map((line) =>
      line
        .replace(/^\s*#{1,6}\s+/, "")
        .replace(/^(\s*)[-*+]\s+/, "$1• ")
        .replace(/\*\*(.+?)\*\*/g, "$1")
        .replace(/__(.+?)__/g, "$1")
        .replace(/(^|[^*])\*(?!\s)(.+?)\*/g, "$1$2")
        .replace(/`([^`]+)`/g, "$1"),
    )
    .join("\n")
    .replace(/\n{3,}/g, "\n\n")
    .trim();
}

/** Markdown from a model (headings, bold lines, bullets) as formatted PDF text. */
export function markdownBlock(
  doc: PdfDoc,
  y: number,
  text: string,
  opts: { x?: number; width?: number; size?: number } = {},
): number {
  const x = opts.x ?? MARGIN;
  const width = opts.width ?? CONTENT_W;
  const size = opts.size ?? 9;
  for (const raw of text.split(/\r?\n/)) {
    if (!raw.trim()) {
      y += 1.5;
      continue;
    }
    const heading = /^\s*#{1,6}\s+/.test(raw) || /^\s*\*\*[^*]+\*\*:?\s*$/.test(raw);
    const p = markdownToPlain(raw);
    const bullet = p.startsWith("•");
    y = bodyText(doc, p, heading ? y + 1 : y, {
      x: bullet ? x + 2 : x,
      width: bullet ? width - 2 : width,
      size: heading ? size + 0.5 : size,
      style: heading ? "bold" : "normal",
      color: heading ? C.teal : C.ink,
    }) - 1.2;
  }
  return y + 1.2;
}

export function chatSection(
  doc: PdfDoc,
  y: number,
  chat: ChatLogEntry[] | undefined,
  lang: Lang,
  emptyText?: string,
): number {
  const items = chat ?? [];
  y = sectionTitle(doc, `${l("qa", lang)} (${items.length} ${l("qaCount", lang)})`, y);
  if (!items.length) return bodyText(doc, emptyText ?? l("qaNone", lang), y, { color: C.muted });

  const innerX = MARGIN + 4;
  const innerW = CONTENT_W - 8;
  items.forEach((entry, i) => {
    y = ensureSpace(doc, y, 26);
    // Question band
    doc.setFont("helvetica", "bold");
    doc.setFontSize(9.5);
    const qLines = doc.splitTextToSize(entry.question || "—", innerW - 12) as string[];
    const bandH = 8 + qLines.length * 4.4;
    doc.setFillColor(...C.goldSoft);
    doc.roundedRect(MARGIN, y, CONTENT_W, bandH, 1.5, 1.5, "F");
    doc.setTextColor(...C.gold);
    doc.text(`Q${i + 1}`, innerX, y + 5);
    // status + meta
    const status = entry.status;
    const [fg, bg] =
      status === "answered"
        ? [C.ok, C.okSoft]
        : status === "withheld"
          ? [C.gold, [255, 255, 255] as RGB]
          : [C.danger, C.dangerSoft];
    let px = innerX + 10;
    px = pill(doc, px, y + 5, l(status === "answered" ? "answered" : status, lang), fg, bg);
    doc.setFont("helvetica", "normal");
    doc.setFontSize(7.5);
    doc.setTextColor(...C.muted);
    const when = entry.at ? new Date(entry.at) : null;
    const whenText =
      when && !Number.isNaN(when.getTime())
        ? when.toLocaleString(lang === "fi" ? "fi-FI" : "en-GB", {
            dateStyle: "short",
            timeStyle: "short",
          })
        : "";
    const model = formatLlmLabel(entry.llm_adapter ?? "ollama", entry.llm_model ?? null);
    const meta = [
      model ? `${l("model", lang)}: ${model}${entry.model_override ? ` (${l("override", lang)})` : ""}` : "",
      whenText,
    ]
      .filter(Boolean)
      .join(" · ");
    doc.text(meta, MARGIN + CONTENT_W - 3, y + 5, { align: "right" });
    doc.setFont("helvetica", "bold");
    doc.setFontSize(9.5);
    doc.setTextColor(...C.ink);
    qLines.forEach((line, k) => doc.text(line, innerX, y + 10 + k * 4.4));
    y += bandH + 4;

    // Answer
    if (status === "answered" && entry.answer) {
      y = markdownBlock(doc, y, entry.answer, { x: innerX, width: innerW });
    } else {
      y = bodyText(doc, `${l("reason", lang)}: ${entry.reason || "—"}`, y, {
        x: innerX,
        width: innerW,
        color: status === "failed" ? C.danger : C.muted,
      });
    }
    if (entry.fallback_note) {
      y = bodyText(doc, entry.fallback_note, y, { x: innerX, width: innerW, size: 7.5, color: C.muted });
    }
    y += 4;
  });
  return y;
}

const CHECK_STATUS = {
  pass: "checkPass",
  warning: "checkWarning",
  fail: "checkFail",
  skipped: "checkSkipped",
} as const;

/** Every check of the run with pass or fail (stored on runs made after this list existed). */
function checklistTable(doc: PdfDoc, y: number, run: Run, lang: Lang): number {
  const rows = run.validation_json?.checklist;
  if (!rows?.length) return y;
  autoTable(doc, {
    ...TABLE_BASE,
    startY: y,
    body: rows.map((row) => [
      lang === "fi" ? row.title_fi : row.title_en,
      t(CHECK_STATUS[row.status], lang).replace(/^[✓✗!–] /, ""),
    ]),
    columnStyles: { 1: { cellWidth: 48 } },
    didParseCell: (data) => {
      if (data.section !== "body" || data.column.index !== 1) return;
      const status = rows[data.row.index]?.status;
      data.cell.styles.textColor =
        status === "fail" ? C.danger : status === "warning" ? C.gold : C.muted;
    },
  });
  return afterTable(doc, y);
}

function validationSection(doc: PdfDoc, y: number, run: Run, lang: Lang): number {
  const issues = run.validation_json?.issues || [];
  y = sectionTitle(doc, t("validation", lang), y);
  if (run.intended_failure) {
    y = bodyText(doc, run.intended_failure[lang] || run.intended_failure.en, y, {
      size: 8.5,
      color: C.muted,
    });
  }
  y = checklistTable(doc, y, run, lang);
  if (!issues.length) return bodyText(doc, t("noIssues", lang), y);
  const order = (s: string) => (s === "error" ? 0 : s === "warning" ? 1 : 2);
  const sorted = [...issues].sort((a, b) => order(a.severity) - order(b.severity));
  autoTable(doc, {
    ...TABLE_BASE,
    startY: y,
    head: [[t("type", lang), t("description", lang)]],
    body: sorted.map((issue) => [
      issue.severity === "error" && run.intended_failure
        ? l("expected", lang)
        : issue.severity === "error"
          ? t("severityError", lang)
        : issue.severity === "warning"
          ? t("severityWarning", lang)
          : l("note", lang),
      [issueTitle(issue, lang), issueExplanation(issue)].filter(Boolean).join("\n"),
    ]),
    columnStyles: { 0: { cellWidth: 22, fontStyle: "bold" } },
    didParseCell: (data) => {
      if (data.section !== "body" || data.column.index !== 0) return;
      const sev = sorted[data.row.index]?.severity;
      data.cell.styles.textColor =
        sev === "error" ? (run.intended_failure ? C.gold : C.danger) : sev === "warning" ? C.gold : C.muted;
    },
  });
  return afterTable(doc, y);
}

function comparisonSection(doc: PdfDoc, y: number, run: Run, lang: Lang): number {
  const cmp = run.comparison;
  if (!cmp?.models?.length) return y;
  y = sectionTitle(doc, t("comparison", lang), y);
  const headParts = [
    run.source !== "preset" ? `${t("packModel", lang)}: ${cmp.pack_model || run.llm_model || "—"}` : "",
    cmp.recommended_model ? `${t("recommended", lang)}: ${cmp.recommended_model}` : "",
  ].filter(Boolean);
  if (headParts.length) y = bodyText(doc, headParts.join(" · "), y);
  const judgeOff = isJudgeOff(cmp.judge_skipped);
  const judgeFailed = cmp.side_by_side?.status === "failed";
  const judgeName = cmp.judge_name || cmp.judge_model || "—";
  if (judgeOff) {
    y = bodyText(doc, `${t("judgeModel", lang)}: ${judgeName} – ${t("judgeNotUsed", lang)}`, y);
  } else if (judgeFailed) {
    const why =
      (lang === "fi" ? cmp.side_by_side?.reason_fi : cmp.side_by_side?.reason_en) ||
      t("sideBySideFailed", lang);
    y = bodyText(doc, `${t("judgeModel", lang)}: ${judgeName} – ${t("sideBySideSkipped", lang)}: ${why}`, y);
  } else if (cmp.judge_model || cmp.judge_models?.length || cmp.judge_skipped) {
    const judges =
      cmp.judge_models && cmp.judge_models.length > 0
        ? cmp.judge_models.join(", ")
        : cmp.judge_model || "—";
    const failed =
      typeof cmp.failed_judge_count === "number"
        ? ` · ${t("failedJudges", lang)}: ${cmp.failed_judge_count}`
        : "";
    y = bodyText(
      doc,
      `${t("judgeModel", lang)}: ${judges}${cmp.judge_skipped ? ` (${cmp.judge_skipped})` : ""}${failed}`,
      y,
    );
    if (cmp.judge_dashboard?.length) {
      const dash = cmp.judge_dashboard
        .map((j) => `${j.judge_model}=${j.mean_score == null ? "—" : Number(j.mean_score).toFixed(2)}`)
        .join(" · ");
      y = bodyText(doc, `${t("judgeDashboard", lang)}: ${dash}`, y);
    }
  }
  if (cmp.score_weights) {
    const w = cmp.score_weights;
    y = bodyText(
      doc,
      `${t("scoreWeights", lang)}: param ${w.parameter ?? "—"} · read ${w.reading ?? "—"} · ${t("colMom", lang)} ${w.mom ?? "—"} · interp ${w.interpretation ?? "—"} · FI ${w.fi_quality ?? "—"}`,
      y,
    );
  }
  const sbs = cmp.side_by_side;
  if (sbs?.status === "ok" && sbs.ranking.length) {
    y = subTitle(doc, t("sideBySideTitle", lang), y);
    y = bodyText(doc, t("sideBySideHint", lang), y);
    const slots = new Map(
      cmp.models.map((row) => [row.model, lang === "fi" ? row.slot_label_fi : row.slot_label_en]),
    );
    sbs.ranking.forEach((model, index) => {
      const slot = slots.get(model);
      y = bodyText(doc, `${index + 1}. ${model}${slot ? ` (${slot})` : ""}`, y);
    });
    if (sbs.reason) y = bodyText(doc, sbs.reason, y);
  }
  const f = (v: number | null | undefined) => (v != null ? v.toFixed(2) : "—");
  autoTable(doc, {
    ...TABLE_BASE,
    startY: y,
    head: [
      [
        t("ollamaModel", lang),
        t("colRank", lang),
        t("colParam", lang),
        t("colRead", lang),
        t("colMom", lang),
        t("colInterp", lang),
        t("colJudge", lang),
        t("colFi", lang),
        "Comp",
        t("colLatency", lang),
        t("colTokens", lang),
        t("colMemory", lang),
      ],
    ],
    body: cmp.models.map((row) => [
      row.model === cmp.recommended_model ? `${row.model} *` : row.model,
      row.side_by_side_rank != null ? String(row.side_by_side_rank) : "—",
      row.parameter_score == null && !row.timeout && row.status !== "failed"
        ? t("notScored", lang)
        : f(row.parameter_score),
      f(row.reading_score),
      f(row.mom_score),
      f(row.interpretation_score),
      f(row.judge_score),
      fiBandLabel(row.fi_band, lang) || f(row.fi_quality_score),
      f(row.composite_score),
      row.latency_ms != null ? `${Math.round(row.latency_ms)} ms` : "—",
      row.tokens_total != null ? String(row.tokens_total) : "—",
      row.resource_use?.memory_gb != null ? `${row.resource_use.memory_gb} GB` : "—",
    ]),
    styles: { ...TABLE_BASE.styles, fontSize: 7 },
  });
  y = afterTable(doc, y, 4);
  y = subTitle(doc, t("columnsExplained", lang), y);
  for (const key of [
    "helpParam",
    "helpRead",
    "helpMom",
    "helpInterp",
    "helpJudge",
    "helpFi",
    "helpTokens",
    "helpMemory",
    "helpComposite",
  ] as const) {
    y = bodyText(doc, t(key, lang), y);
  }
  const hw = cmp.hardware;
  if (hw) {
    y = subTitle(doc, t("machineTitle", lang), y);
    const gpu =
      hw.gpu_used == null ? "—" : hw.gpu_used ? t("machineGpuUsed", lang) : t("machineGpuNotUsed", lang);
    for (const [label, value] of [
      [t("machineNote", lang), hw.note || "—"],
      [t("machineProcessor", lang), [hw.processor, hw.architecture].filter(Boolean).join(" · ") || "—"],
      [t("machineCores", lang), hw.cpu_cores != null ? String(hw.cpu_cores) : "—"],
      [t("machineMemory", lang), hw.memory_gb_visible != null ? `${hw.memory_gb_visible} GB` : "—"],
      [t("machineGpu", lang), gpu],
      [t("machineServer", lang), [hw.model_server, hw.model_server_version].filter(Boolean).join(" ") || "—"],
    ] as const) {
      y = bodyText(doc, `${label}: ${value}`, y);
    }
  }
  for (const row of cmp.models) {
    const failure = lang === "fi" ? row.failure_reason_fi : row.failure_reason_en;
    if (failure) {
      y = subTitle(doc, `${t("modelDetail", lang)}: ${row.model}`, y);
      y = bodyText(doc, `${t("failureReason", lang)}: ${failure}`, y);
      continue;
    }
    if (!row.score_rationale && !row.judge_notes && !row.interpretation_answer && !row.judge_axes) {
      continue;
    }
    y = subTitle(doc, `${t("modelDetail", lang)}: ${row.model}`, y);
    if (row.score_rationale) y = bodyText(doc, `${t("scoreRationale", lang)}: ${row.score_rationale}`, y);
    if (row.judge_axes && Object.keys(row.judge_axes).length) {
      const axes = Object.entries(row.judge_axes)
        .map(([k, v]) => `${k}=${Number(v).toFixed(2)}`)
        .join(" · ");
      y = bodyText(doc, `${t("judgeAxes", lang)}: ${axes}`, y);
    }
    if (row.judge_notes) y = bodyText(doc, `${t("judgeNotes", lang)}: ${row.judge_notes}`, y);
    if (row.interpretation_answer) {
      y = bodyText(doc, `${t("answer", lang)}: ${markdownToPlain(row.interpretation_answer)}`, y);
    }
  }
  return y;
}

export function monthlyTables(doc: PdfDoc, y: number, monthly: MonthlyReports, lang: Lang): number {
  const months = monthly.months ?? [];
  if (!months.length) return y;
  const table = (title: string, pick: (m: (typeof months)[number]) => Record<string, number | null>) => {
    const keys: string[] = [];
    for (const m of months) {
      for (const k of Object.keys(pick(m))) if (!keys.includes(k)) keys.push(k);
    }
    y = subTitle(doc, title, y, 30);
    autoTable(doc, {
      ...TABLE_BASE,
      startY: y,
      head: [[l("month", lang), ...keys.map((k) => itemLabel(k, lang))]],
      body: months.map((m) => [m.month, ...keys.map((k) => money(pick(m)[k], lang))]),
      styles: { ...TABLE_BASE.styles, fontSize: 6.4, cellPadding: 1, halign: "right" },
      headStyles: { ...TABLE_BASE.headStyles, fontSize: 6.2, halign: "center" },
      columnStyles: { 0: { halign: "left", fontStyle: "bold", cellWidth: 15 } },
      didParseCell: (data) => {
        if (data.section !== "body" || data.column.index === 0) return;
        const v = pick(months[data.row.index])[keys[data.column.index - 1]];
        if (typeof v === "number" && v < 0) data.cell.styles.textColor = C.danger;
      },
    });
    y = afterTable(doc, y);
  };
  table(l("incomeStatement", lang), (m) => m.income_statement ?? {});
  table(l("balanceSheet", lang), (m) => ({
    ...(m.balance_sheet?.assets ?? {}),
    ...(m.balance_sheet?.equity_and_liabilities ?? {}),
  }));
  return y;
}

export function cashTables(doc: PdfDoc, y: number, cash: CashAndInvoices, lang: Lang): number {
  const hist = cash.balance_history ?? [];
  if (hist.length) {
    y = subTitle(doc, l("balanceHistory", lang), y, 30);
    // Two side-by-side columns keep 26 weeks on half a page.
    const half = Math.ceil(hist.length / 2);
    const row = (h: (typeof hist)[number] | undefined, idx: number) => {
      if (!h) return ["", "", "", ""];
      const prev = idx > 0 ? hist[idx - 1].balance : null;
      return [
        String(h.week),
        h.date,
        money(h.balance, lang),
        prev == null ? "" : money(h.balance - prev, lang),
      ];
    };
    const head = [l("week", lang), l("date", lang), t("cash", lang), l("change", lang)];
    autoTable(doc, {
      ...TABLE_BASE,
      startY: y,
      head: [[...head, ...head]],
      body: Array.from({ length: half }, (_, i) => [...row(hist[i], i), ...row(hist[i + half], i + half)]),
      styles: { ...TABLE_BASE.styles, fontSize: 7, cellPadding: 1, halign: "right" },
      columnStyles: {
        0: { halign: "center", cellWidth: 9 },
        1: { halign: "left" },
        4: { halign: "center", cellWidth: 9 },
        5: { halign: "left" },
      },
      didParseCell: (data) => {
        if (data.section !== "body") return;
        const text = String(data.cell.raw ?? "");
        if ((data.column.index === 3 || data.column.index === 7) && /^[-−]/.test(text)) {
          data.cell.styles.textColor = C.danger;
        }
        if (data.column.index === 3 || data.column.index === 7) {
          data.cell.styles.lineWidth = { right: 0.1, left: 0.1, top: 0.1, bottom: 0.1 };
        }
      },
    });
    y = afterTable(doc, y);
  }

  const inv = cash.open_invoices ?? [];
  if (inv.length) {
    y = subTitle(doc, `${l("openInvoices", lang)} (${inv.length})`, y, 30);
    const sorted = [...inv].sort(
      (a, b) =>
        (a.type === "sales" ? 0 : 1) - (b.type === "sales" ? 0 : 1) ||
        String(a.due_date).localeCompare(String(b.due_date)),
    );
    const sum = (type: "sales" | "other") =>
      inv
        .filter((i) => (type === "sales" ? i.type === "sales" : i.type !== "sales"))
        .reduce((s, i) => s + (i.amount_incl_vat ?? 0), 0);
    autoTable(doc, {
      ...TABLE_BASE,
      startY: y,
      head: [
        ["ID", l("type", lang), l("counterparty", lang), t("description", lang), l("issued", lang), l("due", lang), l("amount", lang), l("status", lang)],
      ],
      body: sorted.map((i) => [
        i.id,
        i.type === "sales" ? l("sales", lang) : l("purchase", lang),
        i.counterparty ?? "",
        i.description ?? "",
        i.issue_date ?? "",
        i.due_date ?? "",
        money(i.amount_incl_vat, lang),
        i.status ?? "",
      ]),
      foot: [
        [
          { content: `${l("total", lang)}: ${l("sales", lang)} ${money(sum("sales"), lang)} · ${l("purchase", lang)} ${money(sum("other"), lang)}`, colSpan: 8, styles: { halign: "right" } },
        ],
      ],
      footStyles: { fillColor: C.tealSoft, textColor: C.ink, fontStyle: "bold" },
      styles: { ...TABLE_BASE.styles, fontSize: 7, cellPadding: 1 },
      columnStyles: { 0: { cellWidth: 14 }, 1: { cellWidth: 14 }, 6: { halign: "right", cellWidth: 20 } },
      didParseCell: (data) => {
        if (data.section === "body" && data.column.index === 7 && sorted[data.row.index]?.status === "overdue") {
          data.cell.styles.textColor = C.danger;
          data.cell.styles.fontStyle = "bold";
        }
      },
    });
    y = afterTable(doc, y);
  }

  const proj = cash.projection_from_open_invoices ?? [];
  if (proj.length) y = projectionTable(doc, subTitle(doc, l("projection", lang), y, 30), proj, lang);
  return y;
}

export function projectionTable(
  doc: PdfDoc,
  y: number,
  projection: NonNullable<CashAndInvoices["projection_from_open_invoices"]>,
  lang: Lang,
): number {
  autoTable(doc, {
    ...TABLE_BASE,
    startY: y,
    head: [[t("week", lang), t("weekEnd", lang), l("inflow", lang), l("outflow", lang), l("balance", lang)]],
    body: projection.map((p) => [
      String(p.week),
      p.week_end,
      money(p.sales_inflow, lang),
      money(p.purchase_outflow, lang),
      money(p.projected_balance, lang),
    ]),
    styles: { ...TABLE_BASE.styles, halign: "right" },
    columnStyles: { 0: { halign: "center", cellWidth: 14 }, 1: { halign: "left" } },
    didParseCell: (data) => {
      if (data.section === "body" && data.column.index === 4) {
        if ((projection[data.row.index]?.projected_balance ?? 0) < 0) {
          data.cell.styles.textColor = C.danger;
          data.cell.styles.fontStyle = "bold";
        }
      }
    },
  });
  return afterTable(doc, y);
}

export function rawJson(doc: PdfDoc, y: number, value: unknown): number {
  const text = JSON.stringify(value, null, 2);
  doc.setFont("courier", "normal");
  doc.setFontSize(7);
  const lh = 3.1;
  const lines = text.split("\n").flatMap((line) => {
    const indent = line.match(/^\s*/)?.[0] ?? "";
    const wrapped = doc.splitTextToSize(line.trimStart(), CONTENT_W - 6 - indent.length * 1.5) as string[];
    return wrapped.map((w, i) => (i === 0 ? indent : `${indent}  `) + w);
  });
  let i = 0;
  while (i < lines.length) {
    y = ensureSpace(doc, y, lh * 3);
    const room = Math.max(1, Math.floor((pageH(doc) - 18 - y) / lh));
    const chunk = lines.slice(i, i + room);
    doc.setFillColor(246, 248, 247);
    doc.rect(MARGIN, y - 2.6, CONTENT_W, chunk.length * lh + 2, "F");
    doc.setFont("courier", "normal");
    doc.setFontSize(7);
    doc.setTextColor(...C.ink);
    chunk.forEach((line, k) => doc.text(line, MARGIN + 2, y + k * lh));
    y += chunk.length * lh + 2;
    i += chunk.length;
  }
  doc.setFont("helvetica", "normal");
  return y + 3;
}

export function fileHeading(doc: PdfDoc, y: number, name: string, lead?: string): number {
  y = ensureSpace(doc, y, 40);
  doc.setFillColor(...C.teal);
  doc.roundedRect(MARGIN, y - 4.5, CONTENT_W, 7, 1.2, 1.2, "F");
  doc.setFont("courier", "bold");
  doc.setFontSize(10);
  doc.setTextColor(255, 255, 255);
  doc.text(name, MARGIN + 3, y);
  y += 7;
  if (lead) y = bodyText(doc, lead, y, { size: 8, color: C.muted });
  return y;
}

// --- Main ---------------------------------------------------------------------------

// --- Shared page parts (also used by the company data PDF) ----------------------

export function formatWhen(value: string | number | null | undefined, lang: Lang): string {
  if (value === null || value === undefined || value === "") return "";
  const when = new Date(value);
  if (Number.isNaN(when.getTime())) return "";
  return when.toLocaleString(lang === "fi" ? "fi-FI" : "en-GB", {
    dateStyle: "medium",
    timeStyle: "short",
  });
}

/** Dark cover band with title, subtitle, one meta line and an optional status pill. */
export function drawCover(
  doc: PdfDoc,
  opts: {
    title: string;
    subtitle?: string;
    meta: string[];
    status?: { ok: boolean; text: string; intended?: boolean };
  },
): number {
  const bandH = 42;
  doc.setFillColor(...C.deep);
  doc.rect(0, 0, PAGE_W, bandH, "F");
  doc.setFillColor(...C.gold);
  doc.rect(0, bandH, PAGE_W, 1.2, "F");
  doc.setFont("helvetica", "bold");
  doc.setFontSize(10);
  doc.setTextColor(...C.gold);
  doc.text("Liquidity Lab", MARGIN, 12);
  doc.setFontSize(20);
  doc.setTextColor(255, 255, 255);
  doc.text(opts.title, MARGIN, 22);
  doc.setFont("helvetica", "normal");
  doc.setFontSize(10);
  doc.setTextColor(200, 222, 216);
  if (opts.subtitle) doc.text(opts.subtitle, MARGIN, 29);
  doc.setFontSize(8.5);
  const meta = opts.meta.filter(Boolean).join("  ·  ");
  doc.text((doc.splitTextToSize(meta, CONTENT_W) as string[])[0] ?? "", MARGIN, 36);
  if (opts.status) {
    const text = opts.status.text.toUpperCase();
    doc.setFont("helvetica", "bold");
    doc.setFontSize(7.5);
    const sw = doc.getTextWidth(text) + 6;
    doc.setFillColor(...(opts.status.intended ? C.gold : opts.status.ok ? C.ok : C.danger));
    doc.roundedRect(PAGE_W - MARGIN - sw, 8, sw, 6, 1.5, 1.5, "F");
    doc.setTextColor(255, 255, 255);
    doc.text(text, PAGE_W - MARGIN - sw / 2, 12.1, { align: "center" });
  }
  return bandH + 10;
}

/** Running header (from page 2) and footer with page numbers on every page. */
export function drawPageChrome(doc: PdfDoc, opts: { header: string; footer: string }): void {
  const pageCount = doc.getNumberOfPages();
  for (let i = 1; i <= pageCount; i++) {
    doc.setPage(i);
    const h = pageH(doc);
    if (i > 1) {
      doc.setFillColor(...C.deep);
      doc.rect(0, 0, PAGE_W, 9, "F");
      doc.setFont("helvetica", "bold");
      doc.setFontSize(7.5);
      doc.setTextColor(...C.gold);
      doc.text("Liquidity Lab", MARGIN, 5.8);
      doc.setFont("helvetica", "normal");
      doc.setTextColor(220, 232, 229);
      doc.text(opts.header, PAGE_W - MARGIN, 5.8, { align: "right" });
    }
    doc.setDrawColor(...C.line);
    doc.setLineWidth(0.2);
    doc.line(MARGIN, h - 10, PAGE_W - MARGIN, h - 10);
    doc.setFont("helvetica", "normal");
    doc.setFontSize(7);
    doc.setTextColor(...C.muted);
    doc.text(opts.footer, MARGIN, h - 6);
    doc.text(`${i} / ${pageCount}`, PAGE_W - MARGIN, h - 6, { align: "right" });
  }
}

type Projection = NonNullable<CashAndInvoices["projection_from_open_invoices"]>;

/** Month-end cash and weekly cash side by side, then the 8-week forecast. */
export function cashChartsSection(
  doc: PdfDoc,
  y: number,
  opts: {
    months: NonNullable<MonthlyReports["months"]>;
    history: { date: string; balance: number }[];
    projection: Projection;
    lang: Lang;
    withTable?: boolean;
  },
): number {
  const { months, history, projection, lang } = opts;
  if (!months.length && !history.length && !projection.length) return y;
  y = sectionTitle(doc, t("cashHistory", lang), y, 60);
  const half = (CONTENT_W - 6) / 2;
  const startY = y;
  let leftEnd = y;
  let rightEnd = y;
  if (months.length) {
    leftEnd = drawChart(doc, startY, {
      width: history.length ? half : CONTENT_W,
      title: l("monthEndCash", lang),
      xLabels: months.map((m) => m.month),
      lines: [
        {
          label: t("cash", lang),
          values: months.map((m) => m.balance_sheet?.assets?.cash ?? NaN),
          color: C.gold,
        },
      ],
      lang,
    });
  }
  if (history.length) {
    rightEnd = drawChart(doc, startY, {
      x: months.length ? MARGIN + half + 6 : MARGIN,
      width: months.length ? half : CONTENT_W,
      title: l("weeklyCash", lang),
      xLabels: history.map((h) => h.date.slice(5)),
      lines: [{ label: t("cash", lang), values: history.map((h) => h.balance), color: C.teal }],
      lang,
    });
  }
  y = Math.max(leftEnd, rightEnd) + 2;
  if (projection.length) {
    y = ensureSpace(doc, y, 70);
    y = drawChart(doc, y, {
      height: 60,
      title: t("cashProjection", lang),
      xLabels: projection.map((p) => `W${p.week}`),
      lines: [
        { label: l("balance", lang), values: projection.map((p) => p.projected_balance), color: C.teal },
      ],
      bars: [
        { label: l("inflow", lang), values: projection.map((p) => p.sales_inflow), color: C.inflow },
        { label: l("outflow", lang), values: projection.map((p) => -p.purchase_outflow), color: C.outflow },
      ],
      lang,
    });
    y = bodyText(doc, l("forecastNote", lang), y, { size: 7.5, color: C.muted });
    if (opts.withTable) y = projectionTable(doc, y, projection, lang);
  }
  return y;
}

/**
 * Build the run PDF. Charts are vector drawings; the data-file appendix is built from
 * whatever files were loaded (``data``), so a missing file is simply left out.
 */
/** Flatten nested objects into dotted rows for the client statement table. */
function flattenClientValues(value: unknown, prefix = ""): [string, unknown][] {
  if (value && typeof value === "object" && !Array.isArray(value)) {
    return Object.entries(value as Record<string, unknown>).flatMap(([k, v]) =>
      flattenClientValues(v, prefix ? `${prefix}.${k}` : k),
    );
  }
  return [[prefix, value]];
}

/** Client format (pilot) tables: the same figures as the client's JSON files. */
/** Readable labels for the client statement's fields (fi, en). Unknown keys stay as they are. */
const CLIENT_FIELD_LABELS: Record<string, { fi: string; en: string }> = {
  reportingMonthSource: { fi: "Raportointikuukauden lähde", en: "Reporting month source" },
  reportingMonthEnd: { fi: "Raportointikuukauden loppu", en: "Reporting month end" },
  fiscalYearStart: { fi: "Tilikauden alku", en: "Fiscal year start" },
  comparisonPeriodEnd: { fi: "Vertailukauden loppu", en: "Comparison period end" },
  revenue: { fi: "Liikevaihto (alkuvuosi)", en: "Revenue (year to date)" },
  comparisonRevenue: { fi: "Vertailukauden liikevaihto", en: "Comparison revenue" },
  operatingResult: { fi: "Liikevoitto (alkuvuosi)", en: "Operating result (year to date)" },
  comparisonOperatingResult: { fi: "Vertailukauden liikevoitto", en: "Comparison operating result" },
  equity: { fi: "Oma pääoma", en: "Equity" },
  balanceSheetTotal: { fi: "Taseen loppusumma", en: "Balance sheet total" },
  cash: { fi: "Kassa", en: "Cash" },
  shortTermLiabilities: { fi: "Lyhytaikainen vieras pääoma", en: "Short-term liabilities" },
  longTermLiabilities: { fi: "Pitkäaikainen vieras pääoma", en: "Long-term liabilities" },
};

/** Readable values for the client statement's code values. */
const CLIENT_VALUE_LABELS: Record<string, { fi: string; en: string }> = {
  MONTHLY_REPORTS: { fi: "Kuukausiraportit", en: "Monthly reports" },
  VAT_SCHEDULE_FALLBACK: { fi: "ALV-aikataulu (varalähde)", en: "VAT schedule (fallback)" },
};

export function clientFieldLabel(key: string, lang: Lang): string {
  const label = CLIENT_FIELD_LABELS[key];
  if (!label) return key;
  return lang === "fi" ? label.fi : label.en;
}

export function clientValueLabel(value: unknown, lang: Lang): string {
  if (typeof value === "number") return money(value, lang);
  if (value == null) return "";
  const text = String(value);
  const label = CLIENT_VALUE_LABELS[text];
  if (!label) return text;
  return lang === "fi" ? label.fi : label.en;
}

export function clientTables(
  doc: PdfDoc,
  y: number,
  client: Partial<Record<ClientFileName, unknown>>,
  lang: Lang,
): number {
  const fi = lang === "fi";
  const statement = client["financial_statement.json"];
  if (statement) {
    y = subTitle(doc, fi ? "Tilinpäätös (financial_statement)" : "Financial statement", y, 30);
    const rows = flattenClientValues(statement).map(([k, v]) => [
      clientFieldLabel(k, lang),
      clientValueLabel(v, lang),
    ]);
    autoTable(doc, {
      ...TABLE_BASE,
      startY: y,
      head: [[fi ? "Kenttä" : "Field", fi ? "Arvo" : "Value"]],
      body: rows,
      columnStyles: { 1: { halign: "right" } },
    });
    y = afterTable(doc, y);
  }

  const agingRows = (file: ClientFileName, label: string) => {
    const aging = client[file] as
      | { buckets?: { label: string; invoiceCount: number; amount: number }[]; openInvoiceCount?: number; totalOpenAmount?: number }
      | undefined;
    if (!aging?.buckets) return;
    y = subTitle(doc, label, y, 30);
    autoTable(doc, {
      ...TABLE_BASE,
      startY: y,
      head: [[fi ? "Erä" : "Bucket", fi ? "Kpl" : "Count", fi ? "EUR" : "EUR"]],
      body: [
        ...aging.buckets.map((b) => [b.label, String(b.invoiceCount), money(b.amount, lang)]),
        [fi ? "Yhteensä" : "Total", String(aging.openInvoiceCount ?? ""), money(aging.totalOpenAmount ?? 0, lang)],
      ],
      columnStyles: { 1: { halign: "right" }, 2: { halign: "right" } },
    });
    y = afterTable(doc, y);
  };
  agingRows("accounts_receivable.json", fi ? "Myyntisaamiset (accounts_receivable)" : "Receivables (accounts_receivable)");
  agingRows("accounts_payable.json", fi ? "Ostovelat (accounts_payable)" : "Payables (accounts_payable)");

  const forecast = client["cashflow_forecast.json"];
  if (Array.isArray(forecast) && forecast.length) {
    y = subTitle(doc, fi ? "Päivittäinen ennuste (cashflow_forecast)" : "Daily forecast (cashflow_forecast)", y, 30);
    autoTable(doc, {
      ...TABLE_BASE,
      startY: y,
      head: [[fi ? "Päivä" : "Date", fi ? "Saldo" : "Balance"]],
      body: (forecast as { date: string; balance: number }[]).map((r) => [r.date, money(r.balance, lang)]),
      columnStyles: { 1: { halign: "right" } },
    });
    y = afterTable(doc, y);
  }
  return y;
}

export function buildRunPdf(run: Run, lang: Lang, data: RunPdfData = {}): jsPDF {
  const doc = withSafeText(new jsPDF({ unit: "mm", format: "a4" }) as PdfDoc);
  const summary = run.pack_summary;
  const params = summary?.parameters;
  const isPreset = run.source === "preset";

  const scenarioName = summary?.scenario ? String(summary.scenario).replace(/_/g, " ") : "";
  const modelText = isPreset
    ? l("noModel", lang)
    : formatLlmLabel(run.llm_adapter, run.llm_model) || "—";
  const ok = run.validation_ok !== false;
  let y = drawCover(doc, {
    title: `${t("exportPdfTitle", lang)} #${run.id}`,
    subtitle: scenarioName,
    meta: [
      `${l("createdBy", lang)}: ${sourceLabel(run.source, lang)}`,
      `LLM: ${modelText}`,
      formatWhen(run.created_at, lang),
      `${l("seed", lang)} ${run.seed}`,
    ],
    status: {
      ok,
      intended: Boolean(run.intended_failure),
      text: run.intended_failure
        ? t("failsAsIntended", lang)
        : ok
          ? l("checksPass", lang)
          : l("checksFail", lang),
    },
  });

  // Description
  const descFi = (summary?.description?.fi || "").trim();
  const descEn = (summary?.description?.en || "").trim();
  const desc = lang === "fi" ? descFi || descEn : descEn || descFi;
  if (desc) y = bodyText(doc, desc, y, { size: 10, color: C.ink }) + 2;

  // What the user changed in the scenario before generating it
  const changes = summary?.changes ?? [];
  if (changes.length) {
    y = sectionTitle(doc, t("changesBeforeGenerating", lang), y);
    autoTable(doc, {
      ...TABLE_BASE,
      startY: y,
      head: [[t("changeField", lang), t("changeFrom", lang), t("changeTo", lang)]],
      body: changes.map((c) => [
        changeLabel(c, lang),
        formatChangeValue(c, c.from, lang),
        formatChangeValue(c, c.to, lang),
      ]),
    });
    y = afterTable(doc, y);
  }

  // Key figure cards
  const projection = summary?.projection || data.cash?.projection_from_open_invoices || [];
  const minProj = projection.length ? Math.min(...projection.map((p) => p.projected_balance)) : null;
  const firstNeg = projection.find((p) => p.projected_balance < 0);
  const target = summary?.reference_only?.find((r) => typeof r.value === "number");
  const cardItems: Parameters<typeof cards>[2] = [];
  if (summary?.last_cash != null) {
    cardItems.push({
      label: t("lastCash", lang),
      value: fmtEur(summary.last_cash, lang),
      hint: summary.as_of ? String(summary.as_of) : undefined,
      tone: summary.last_cash < 0 ? "bad" : undefined,
    });
  }
  if (summary?.last_revenue != null) {
    cardItems.push({ label: t("lastRevenue", lang), value: fmtEur(summary.last_revenue, lang) });
  }
  if (minProj != null) {
    const low = projection.find((p) => p.projected_balance === minProj);
    cardItems.push({
      label: t("minProjection", lang),
      value: fmtEur(minProj, lang),
      hint: low ? `${t("week", lang)} ${low.week} · ${low.week_end}` : undefined,
      tone: minProj < 0 ? "bad" : "good",
    });
  }
  if (projection.length) {
    cardItems.push({
      label: l("firstNegative", lang),
      value: firstNeg ? `${t("week", lang)} ${firstNeg.week}` : l("none", lang),
      hint: firstNeg ? `${firstNeg.week_end} · ${fmtEur(firstNeg.projected_balance, lang)}` : undefined,
      tone: firstNeg ? "bad" : "good",
    });
  }
  if (summary?.open_invoices != null) {
    cardItems.push({ label: t("openInvoices", lang), value: String(summary.open_invoices) });
  }
  if (summary?.overdue_sales) {
    cardItems.push({
      label: l("overdueSales", lang),
      value: fmtEur(summary.overdue_sales.amount_eur, lang),
      hint: summary.overdue_sales.source,
    });
  }
  if (target && typeof target.value === "number") {
    cardItems.push({ label: l("targetRef", lang), value: fmtEur(target.value, lang) });
  }
  if (summary?.months != null) {
    cardItems.push({
      label: t("months", lang),
      value: String(summary.months),
      hint: summary.as_of ? `${t("asOf", lang)} ${summary.as_of}` : undefined,
    });
  }
  if (cardItems.length) {
    y = sectionTitle(doc, t("keyFigures", lang), y);
    y = cards(doc, y, cardItems);
  }

  // Charts
  y = cashChartsSection(doc, y, {
    months: data.monthly?.months ?? [],
    history: summary?.balance_history || data.cash?.balance_history || [],
    projection,
    lang,
    withTable: !data.cash,
  });

  // What the forecast leaves out
  if (summary?.leaves_out_heading && summary.what_this_forecast_leaves_out?.length) {
    const lines = summary.what_this_forecast_leaves_out;
    doc.setFontSize(8.5);
    const wrapped = lines.flatMap((line) => doc.splitTextToSize(`• ${line}`, CONTENT_W - 8) as string[]);
    const h = 9 + wrapped.length * 4;
    y = ensureSpace(doc, y, h + 4);
    doc.setFillColor(...C.goldSoft);
    doc.roundedRect(MARGIN, y, CONTENT_W, h, 1.5, 1.5, "F");
    doc.setFont("helvetica", "bold");
    doc.setFontSize(9);
    doc.setTextColor(...C.ink);
    doc.text(summary.leaves_out_heading, MARGIN + 4, y + 5.5);
    doc.setFont("helvetica", "normal");
    doc.setFontSize(8.5);
    wrapped.forEach((line, i) => doc.text(line, MARGIN + 4, y + 10.5 + i * 4));
    y += h + 6;
  }

  // Virtual accountant Q&A
  y = chatSection(doc, y, data.chat, lang);

  // Validation
  y = validationSection(doc, y, run, lang);

  // Soft warnings (from-text runs)
  const soft = summary?.nl_soft_warnings || [];
  if (soft.length) {
    y = sectionTitle(doc, t("softWarnings", lang), y);
    y = bodyText(doc, t("softWarningsHint", lang), y, { size: 8, color: C.muted });
    autoTable(doc, {
      ...TABLE_BASE,
      startY: y,
      head: [[t("description", lang)]],
      body: soft.map((w) => [
        (lang === "fi" ? w.message_fi : w.message_en) || w.message || w.message_en || w.message_fi || "—",
      ]),
      headStyles: { ...TABLE_BASE.headStyles, fillColor: C.gold },
    });
    y = afterTable(doc, y);
  }

  const fromText = (run.from_text || "").trim();
  if (fromText && fromText !== descFi && fromText !== descEn) {
    y = sectionTitle(doc, t("fromTextLabel", lang), y);
    y = bodyText(doc, fromText, y);
  }

  // Parameters
  const fieldRows = resolveFieldSummary(summary, lang);
  if (fieldRows.length || params) {
    y = sectionTitle(doc, t("extractedParams", lang), y);
    const rows: string[][] = fieldRows.map((row) => [
      row.label,
      row.display,
      fieldSourceLabel(row.source, lang, run.source),
    ]);
    if (params?.notes != null && String(params.notes).trim()) {
      rows.push([t("paramNotes", lang), String(params.notes), ""]);
    }
    for (const row of extraAssumedRows(summary?.assumed_values, lang)) {
      rows.push([row.label, row.display, fieldSourceLabel(row.source, lang, run.source)]);
    }
    autoTable(doc, {
      ...TABLE_BASE,
      startY: y,
      head: [[l("field", lang), l("value", lang), t("source", lang)]],
      body: rows,
      columnStyles: { 0: { cellWidth: 52, fontStyle: "bold" }, 2: { cellWidth: 22 } },
    });
    y = afterTable(doc, y);
  }

  if (summary?.descriptive_texts) {
    y = sectionTitle(doc, t("textsTitle", lang), y);
    y = bodyText(doc, textsOriginText(summary.descriptive_texts, lang), y);
  }

  if (run.llm_fallback_note) {
    y = sectionTitle(doc, t("llmFallback", lang), y);
    y = bodyText(doc, run.llm_fallback_note, y);
  }
  if (run.error_message) {
    y = sectionTitle(doc, t("error", lang), y);
    y = bodyText(doc, run.error_message, y, { color: C.danger });
  }

  y = comparisonSection(doc, y, run, lang);

  // Appendix: the run's data files
  const shown = new Set<string>();
  if (data.chat) shown.add("chat_history.json");
  const clientNames = Object.keys(data.client ?? {}) as ClientFileName[];
  clientNames.forEach((n) => shown.add(n));
  if (data.input || data.monthly || data.cash || data.workbook || clientNames.length) {
    doc.addPage();
    y = MARGIN + 6;
    y = sectionTitle(doc, l("dataFiles", lang), y);
    y = bodyText(doc, l("dataFilesLead", lang), y, { size: 8.5, color: C.muted }) + 2;

    if (data.monthly) {
      shown.add("monthly_reports.json");
      y = fileHeading(doc, y, "monthly_reports.json");
      y = monthlyTables(doc, y, data.monthly, lang);
    }
    if (data.cash) {
      shown.add("cash_and_invoices.json");
      y = fileHeading(doc, y, "cash_and_invoices.json");
      y = cashTables(doc, y, data.cash, lang);
    }
    if (data.client && clientNames.length) {
      y = sectionTitle(doc, lang === "fi" ? "Asiakkaan muoto (pilotti)" : "Client format (pilot)", y, 24);
      y = bodyText(doc, lang === "fi"
        ? "Samat luvut kuin asiakkaan JSON-tiedostoissa."
        : "The same figures as the client's JSON files.", y, { size: 8.5, color: C.muted }) + 2;
      y = clientTables(doc, y, data.client, lang);
    }
    if (data.input) {
      shown.add("input.json");
      y = fileHeading(doc, y, "input.json", l("rawJson", lang));
      y = rawJson(doc, y, data.input);
    }
    if (data.workbook) {
      shown.add(data.workbook.filename);
      y = fileHeading(doc, y, data.workbook.filename, l("workbookNote", lang));
      autoTable(doc, {
        ...TABLE_BASE,
        startY: y,
        head: [[l("sheet", lang), l("rows", lang), l("cols", lang), l("headers", lang)]],
        body: data.workbook.sheets.map((s) => [s.name, String(s.rows), String(s.columns), s.header.join(" | ")]),
        styles: { ...TABLE_BASE.styles, fontSize: 7 },
        columnStyles: { 0: { cellWidth: 32, fontStyle: "bold" }, 1: { cellWidth: 14, halign: "right" }, 2: { cellWidth: 18, halign: "right" } },
      });
      y = afterTable(doc, y);
    }
  }

  const others = run.artifacts.filter((name) => !shown.has(name));
  if (others.length) {
    y = sectionTitle(doc, shown.size ? l("otherFiles", lang) : t("artifacts", lang), y, 10);
    y = bodyText(doc, others.join(" · "), y, { size: 8.5 });
    if (!shown.size) y = bodyText(doc, t("exportPdfArtifactsNote", lang), y, { size: 8, color: C.muted });
  }

  drawPageChrome(doc, {
    header: `${t("exportPdfTitle", lang)} #${run.id}${scenarioName ? ` · ${scenarioName}` : ""}`,
    footer: `Liquidity Lab · run #${run.id}`,
  });

  return doc;
}

async function loadJson<T>(run: Run, name: string): Promise<T | null> {
  if (!run.artifacts.includes(name)) return null;
  try {
    return JSON.parse(await api.fetchArtifactText(run.id, name)) as T;
  } catch {
    return null;
  }
}

/** Load the run's chat log and data files. Each part is optional. */
export async function loadRunPdfData(run: Run): Promise<RunPdfData> {
  const xlsx = run.artifacts.find((name) => name.endsWith(".xlsx"));
  const [chat, input, monthly, cash, workbook] = await Promise.all([
    api.getChatHistory(run.id).catch(() => [] as ChatLogEntry[]),
    loadJson<Record<string, unknown>>(run, "input.json"),
    loadJson<MonthlyReports>(run, "monthly_reports.json"),
    loadJson<CashAndInvoices>(run, "cash_and_invoices.json"),
    xlsx ? api.getArtifactSheets(run.id, xlsx).catch(() => null) : Promise.resolve(null),
  ]);
  const clientEntries = await Promise.all(
    CLIENT_FILES.map(async (name) => [name, await loadJson<unknown>(run, name)] as const),
  );
  const client: Partial<Record<ClientFileName, unknown>> = {};
  for (const [name, value] of clientEntries) {
    if (value != null) client[name] = value;
  }
  return { chat, input, monthly, cash, workbook, client };
}

/** Build and download the PDF for a completed run. */
export async function exportRunPdf(run: Run, lang: Lang): Promise<void> {
  const data = await loadRunPdfData(run);
  const doc = buildRunPdf(run, lang, data);
  doc.save(`liquidity-lab-run-${run.id}-results.pdf`);
}
