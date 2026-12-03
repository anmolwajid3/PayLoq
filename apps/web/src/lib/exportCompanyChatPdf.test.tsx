import { describe, expect, it } from "vitest";
import type { CompanySession, Run } from "../api";
import { buildCompanyPdf, describeFigure, humanKey, sessionQa } from "./exportCompanyChatPdf";
import { buildRunPdf } from "./exportRunPdf";

function pdfText(doc: { output: () => string }): string {
  return String(doc.output()).replace(/\\\(/g, "(").replace(/\\\)/g, ")");
}

const session: CompanySession = {
  username: "payloq",
  created_at: 1_780_000_000,
  expires_at: 1_780_003_600,
  ttl_remaining_s: 1800,
  filenames: ["cash_and_invoices.json", "monthly_reports.json", "budget.csv"],
  notes: ["budget.csv was read as a table."],
  model: "qwen2.5:7b",
  has_figures: true,
  figure_summary: {
    key_figures: {
      open_sales_invoices_count: 3,
      open_sales_invoices_total_eur: 1200.5,
      cash_balance_latest: { date: "2026-10-31", eur: 35375.07 },
      next_largest_weekly_cash_drops: [{ from_date: "2026-06-13", to_date: "2026-06-20", change_eur: -10 }],
      projection_goes_negative: false,
    },
    monthly_reports: {
      months: [
        { month: "2026-09", income_statement: { revenue: 100 }, balance_sheet: { assets: { cash: 50 } } },
        { month: "2026-10", income_statement: { revenue: 110 }, balance_sheet: { assets: { cash: 60 } } },
      ],
    },
    cash_and_invoices: {
      balance_history: [
        { week: 1, date: "2026-10-24", balance: 70 },
        { week: 2, date: "2026-10-31", balance: 60 },
      ],
      projection_from_open_invoices: [
        { week: 1, week_end: "2026-11-07", sales_inflow: 10, purchase_outflow: 0, projected_balance: 70 },
      ],
    },
    tables: { "budget.csv": { csv: [{ month: "Jan", budget: 10 }] } },
  },
  situation_report: "## Summary\n**Cash** is falling.\n- Sales slow",
  chat: [
    { role: "user", content: "Why did cash fall?", at: 1_780_000_100 },
    { role: "assistant", content: "Because **costs** rose.", at: 1_780_000_110 },
    { role: "user", content: "And next month?", at: 1_780_000_200 },
  ],
};

describe("company data PDF", () => {
  it("names figures and writes nested values on one line", () => {
    expect(humanKey("open_sales_invoices_total_eur")).toBe("Open sales invoices total (EUR)");
    expect(describeFigure("cash_balance_latest", { date: "2026-10-31", eur: 1 }, "en")).toContain("Date: 2026-10-31");
    expect(describeFigure("flag", false, "fi")).toBe("ei");
  });

  it("pairs each question with its answer", () => {
    const qa = sessionQa(session);
    expect(qa).toHaveLength(2);
    expect(qa[0]).toMatchObject({ question: "Why did cash fall?", status: "answered", answer: "Because **costs** rose." });
    expect(qa[1]).toMatchObject({ question: "And next month?", status: "failed", answer: null });
  });

  it("has every part of the page: files, figures, report, questions, tables", () => {
    const text = pdfText(buildCompanyPdf(session, "en"));
    for (const part of [
      "Company data",
      "Uploaded files",
      "budget.csv was read as a table.",
      "Key figures",
      "Open sales invoices total (EUR)",
      "Situation report",
      "Summary",
      "Cash is falling.",
      "Why did cash fall?",
      "Because costs rose.",
      "All figures worked out by code",
      "Appendix: uploaded data as tables",
      "Jan",
      "not stored permanently",
    ]) {
      expect(text, part).toContain(part);
    }
  });

  it("says so when there is no report and no question yet", () => {
    const text = pdfText(
      buildCompanyPdf({ ...session, situation_report: null, chat: [], figure_summary: {} }, "fi"),
    );
    expect(text).toContain("Tilannekatsausta ei ole");
    expect(text).toContain("ei ole vielä kysytty");
  });
});

describe("run PDF changes", () => {
  it("lists what the user changed before generating", () => {
    const run = {
      id: 3,
      source: "preset",
      seed: 7,
      status: "ok",
      validation_ok: true,
      validation_json: { ok: true, issues: [] },
      artifacts: [],
      created_at: "2026-12-03T10:00:00Z",
      pack_summary: {
        scenario: "good",
        changes: [
          { path: "options.months", label: { en: "Months of history", fi: "Historian kuukaudet" }, format: "months", from: 12, to: 9 },
          { path: "scale_money_to_size", label: { en: "Money figures scaled to the new size", fi: "x" }, format: "factor", from: 1, to: 6 },
        ],
      },
    } as unknown as Run;
    const text = pdfText(buildRunPdf(run, "en", {}));
    expect(text).toContain("Changed before generating");
    expect(text).toContain("Months of history");
    expect(text).toContain("9 months");
    expect(text).toContain("× 6");
  });
});
