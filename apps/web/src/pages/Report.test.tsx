import { cleanup, render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, expect, it, vi } from "vitest";
import type { Report } from "../api";
import { ReportPage } from "./Report";

vi.mock("../api", () => ({ getReport: vi.fn(), getReview: vi.fn(() => Promise.reject(new Error("none"))) }));
vi.mock("../auth", () => ({ useAuth: () => ({ lang: "en" as const }) }));

import * as api from "../api";

const SPOT = {
  answers_reviewed: 2,
  agreement_with_judge: 0.5,
  agreement_pairs: 2,
  models: [],
  data_reviewed: 1,
  data_credible_share: 1,
  data_by_kind: {},
  data_notes: [],
};

const MODEL = {
  model: "qwen2.5:7b",
  group: "mid",
  group_label_en: "Mid-size",
  group_label_fi: "Keskikokoinen",
  finished: true,
  reason: null,
  place: 1,
  overall: 0.81,
  parameters: 0.9,
  reading: 0.8,
  changes: 0.7,
  interpretation: 0.75,
  judge: 0.8,
  finnish: 0.6,
  latency_ms: 4200,
  tokens_per_answer_set: 1500,
  memory_gb: 5.1,
  withheld_answers: 0,
  answer_sets: 5,
  cost_per_run_eur: 0.01,
  cost_per_quality_eur: 0.012,
  human_score: 0.83,
  human_reviewed: 2,
  agreement_with_judge: 0.5,
};

const REPORT: Report = {
  title_en: "Liquidity Lab pilot – benchmark results",
  title_fi: "Liquidity Lab -pilotti – vertailun tulokset",
  disclaimer_en: "A research experiment and demonstration (PoC). Only synthetic data.",
  disclaimer_fi: "Tutkimuskokeilu.",
  has_results: true,
  finished_at: "2026-12-01T10:00:00Z",
  depth: "full",
  seeds: [1, 2, 3, 42, 99],
  scenarios: ["good", "cash_critical"],
  judge: "claude-sonnet-5-5",
  judge_used: true,
  hardware: null,
  method_en: ["Code calculates, the language model interprets."],
  method_fi: ["Koodi laskee."],
  weights: {},
  models: [MODEL],
  findings: {
    best_overall: "qwen2.5:7b",
    best_in_group: { mid: { model: "qwen2.5:7b", overall: 0.81 } },
    fastest: { model: "qwen2.5:7b", value: 4200 },
    best_value: null,
    best_finnish: null,
    best_interpretation: null,
    best_parameters: null,
  },
  by_scenario: [{ scenario_id: "good", model: "qwen2.5:7b", composite: 0.8 }],
  judge_notes: [],
  spot_checks: SPOT,
  cost_settings: {},
  limitations_en: ["Few human spot checks so far."],
  limitations_fi: ["Vähän pistokokeita."],
};

afterEach(() => {
  cleanup();
  vi.clearAllMocks();
});

it("shows findings, the models table, spot checks, method and limits", async () => {
  vi.mocked(api.getReport).mockResolvedValue(REPORT);
  render(
    <MemoryRouter>
      <ReportPage />
    </MemoryRouter>,
  );
  expect(await screen.findByText("Liquidity Lab pilot – benchmark results")).toBeTruthy();
  expect(screen.getByText("Best overall: qwen2.5:7b (0.81).")).toBeTruthy();
  expect(screen.getByText("Best in group Mid-size: qwen2.5:7b (0.81).")).toBeTruthy();
  expect(screen.getByText("Fastest: qwen2.5:7b (4.2 s per answer).")).toBeTruthy();
  expect(screen.getByText("0.83 (2)")).toBeTruthy();
  expect(screen.getByText("Answers: 2 checked, the person agreed with the judge in 50 %.")).toBeTruthy();
  expect(screen.getByText("Code calculates, the language model interprets.")).toBeTruthy();
  expect(screen.getByText("Few human spot checks so far.")).toBeTruthy();
  expect(screen.getByRole("button", { name: "Download PDF" })).toBeTruthy();
});

it("says when there are no results yet", async () => {
  vi.mocked(api.getReport).mockResolvedValue({ ...REPORT, has_results: false, models: [] });
  render(
    <MemoryRouter>
      <ReportPage />
    </MemoryRouter>,
  );
  expect(await screen.findByText(/No results yet/)).toBeTruthy();
});

it("lists a model that did not finish apart from the ranking, with the reason", async () => {
  vi.mocked(api.getReport).mockResolvedValue({
    ...REPORT,
    models: [
      MODEL,
      {
        ...MODEL,
        model: "qwen2.5:0.5b",
        finished: false,
        place: undefined,
        overall: 0.36,
        answered_sets: 3,
        asked_sets: 8,
        reason: "Answered only 3 of 8 question sets; the model server stopped on the rest.",
        reason_fi: "Vastasi vain 3/8 kysymyssarjaan.",
      },
    ],
    findings: { ...REPORT.findings, best_value: { model: "qwen2.5:7b", value: 0.256 } },
  });
  render(
    <MemoryRouter>
      <ReportPage />
    </MemoryRouter>,
  );
  expect(await screen.findByText("Not ranked")).toBeTruthy();
  expect(screen.getByText("3 of 8")).toBeTruthy();
  expect(
    screen.getByText("Answered only 3 of 8 question sets; the model server stopped on the rest."),
  ).toBeTruthy();
  expect(screen.getByText(/Best value for quality: qwen2.5:7b \(0.256 € per quality point\)/)).toBeTruthy();
  // The ranked table has one row; the unfinished model is not in it.
  const ranked = screen.getAllByRole("table")[0];
  expect(ranked.textContent).not.toContain("qwen2.5:0.5b");
});
