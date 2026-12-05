import { describe, expect, it } from "vitest";
import type { Run } from "../api";
import { buildRunPdf, markdownToPlain, pdfSafe } from "./exportRunPdf";

function pdfText(doc: ReturnType<typeof buildRunPdf>): string {
  // Uncompressed text operators: (text) Tj
  return String(doc.output()).replace(/\\\(/g, "(").replace(/\\\)/g, ")");
}

const run = {
  id: 7,
  scenario_id: null,
  source: "preset",
  llm_adapter: "ollama",
  llm_model: "qwen2.5:0.5b",
  llm_fallback_note: null,
  seed: 42,
  status: "ok",
  error_message: null,
  artifact_dir: null,
  validation_ok: true,
  validation_json: {
    ok: true,
    issues: [{ code: "profitable_with_negative_cash", message: "Profit but cash below zero.", severity: "info" }],
  },
  pack_summary: {
    scenario: "cash_critical",
    months: 2,
    last_cash: 1000,
    projection: [
      { week: 1, week_end: "2026-11-07", sales_inflow: 10, purchase_outflow: 0, projected_balance: 500 },
      { week: 2, week_end: "2026-11-14", sales_inflow: 0, purchase_outflow: 900, projected_balance: -400 },
    ],
  },
  from_text: null,
  created_at: "2026-12-03T10:00:00Z",
  artifacts: ["input.json", "monthly_reports.json", "run_log.json"],
} as unknown as Run;

describe("run PDF", () => {
  it("maps characters the PDF fonts cannot draw", () => {
    expect(pdfSafe("−94 528 € → ok ★")).toBe("-94 528 € -> ok *");
    expect(pdfSafe("Kassa äö")).toBe("Kassa äö");
  });

  it("turns markdown answers into plain text", () => {
    expect(markdownToPlain("### Why\n**Cash** fell.\n- one\n* two")).toBe("Why\nCash fell.\n• one\n• two");
  });

  it("lists every question with its status, and the data files", () => {
    const doc = buildRunPdf(run, "en", {
      chat: [
        { id: "1", at: "2026-12-03T10:01:00Z", question: "Why did cash drop?", status: "answered", answer: "Because of the **machine**.", reason: null, llm_adapter: "ollama", llm_model: "m1" },
        { id: "2", at: "2026-12-03T10:02:00Z", question: "Next year?", status: "withheld", answer: null, reason: "Figures not in the pack." },
      ],
      monthly: {
        months: [
          { month: "2026-09", income_statement: { revenue: 100, net_result: -5 }, balance_sheet: { assets: { cash: 50 } } },
          { month: "2026-10", income_statement: { revenue: 110, net_result: 4 }, balance_sheet: { assets: { cash: 60 } } },
        ],
      },
      input: { meta: { scenario: "cash_critical" } },
    });
    const text = pdfText(doc);
    expect(text).toContain("Q1");
    expect(text).toContain("Why did cash drop?");
    expect(text).toContain("Because of the machine.");
    expect(text).toContain("Next year?");
    expect(text).toContain("Figures not in the pack.");
    expect(text).toContain("ANSWER WITHHELD");
    expect(text).toContain("monthly_reports.json");
    expect(text).toContain("input.json");
    expect(text).toContain("no language model");
    expect(text).not.toContain("qwen2.5:0.5b");
    expect(text).toContain("note");
    expect(text).toContain("run_log.json");
  });

  it("says when no question has been asked", () => {
    expect(pdfText(buildRunPdf(run, "en", { chat: [] }))).toContain("No questions have been asked");
  });
});

describe("run PDF for a scenario broken on purpose", () => {
  it("says the checks failed as intended, not that they found errors", () => {
    const broken = {
      ...run,
      validation_ok: false,
      error_message: null,
      intended_failure: {
        codes: ["ar_vs_sales"],
        en: "This test scenario is broken on purpose. The checks caught the break, as intended (ar_vs_sales).",
        fi: "x",
      },
      validation_json: {
        ok: false,
        issues: [{ code: "ar_vs_sales", message: "Σ open sales 1 != receivables 2", severity: "error" }],
      },
    } as unknown as Run;
    const text = pdfText(buildRunPdf(broken, "en", {}));
    expect(text).toContain("FAILS AS INTENDED");
    expect(text).not.toContain("CHECKS FOUND ERRORS");
    expect(text).toContain("as intended (ar_vs_sales)");
    expect(text).toContain("Sum of open sales 1 != receivables 2");
    expect(text).toContain("expected");
  });

  it("keeps the base letter of characters the fonts cannot draw", () => {
    expect(pdfSafe("Σ ≠ Łódź ő")).toBe("Sum of != Lódz o");
  });
});

describe("validation in plain language", () => {
  it("prints the plain title, not the check code or technical message", () => {
    const withTitles = {
      ...run,
      validation_json: {
        ok: false,
        issues: [
          {
            code: "bs_balance",
            message: "2026-01: assets 1 != equity+liabilities 2",
            severity: "error",
            title_en: "The balance sheet does not balance in some month.",
            title_fi: "Tase ei täsmää jonakin kuukautena.",
            explanation: null,
          },
        ],
      },
    } as unknown as Run;
    const en = pdfText(buildRunPdf(withTitles, "en", {}));
    expect(en).toContain("The balance sheet does not balance in some month.");
    expect(en).not.toContain("bs_balance");
    expect(en).not.toContain("equity+liabilities");
    expect(pdfText(buildRunPdf(withTitles, "fi", {}))).toContain("Tase ei täsmää");
  });
});
