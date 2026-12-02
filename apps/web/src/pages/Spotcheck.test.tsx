import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import type { SpotcheckSheet } from "../api";
import { SpotcheckPage } from "./Spotcheck";

vi.mock("../api", () => ({
  getSpotcheck: vi.fn(),
  submitSpotcheck: vi.fn(),
  decideSpotcheck: vi.fn(),
  saveJudgeConfig: vi.fn(),
}));

vi.mock("../auth", () => ({
  useAuth: () => ({ lang: "en" as const }),
}));

import * as api from "../api";

const OPEN: SpotcheckSheet = {
  submitted: false,
  random_seed: 42,
  fixed_seeds: [1, 2, 3, 42, 99],
  random_per_model: 10,
  agreement_threshold: 0.8,
  ready_made_scenarios: ["good"],
  judge: {
    name: "claude-sonnet-5-5",
    wire_model: "anthropic/claude-sonnet-5.5",
    provider: "openrouter",
    live: false,
  },
  judge_toggle: {
    enabled: false,
    updated_by: null,
    updated_at: null,
    resets_on_restart: true,
    armed_by_shell: false,
  },
  rows: [
    {
      row_id: "fixed|mistral:7b|good|1|interpretation",
      set: "fixed",
      model: "mistral:7b",
      scenario_id: "good",
      seed: 1,
      question_id: "interpretation",
      question: "Why does cash change?",
      model_answer: "Cash follows the stored figures.",
    },
    {
      row_id: "random|phi3:mini|good|2|cash_end",
      set: "random",
      model: "phi3:mini",
      scenario_id: "good",
      seed: 2,
      question_id: "cash_end",
      question: "What is cash at period end?",
      model_answer: "",
    },
  ],
  models: [
    { model: "mistral:7b", status: "decision_pending", decision_pending: false },
    { model: "phi3:mini", status: "decision_pending", decision_pending: false },
  ],
  audit: [],
  decisions: [],
};

const AFTER: SpotcheckSheet = {
  ...OPEN,
  submitted: true,
  reviewer: "reviewer-one",
  submitted_at: "2026-12-01T12:00:00+00:00",
  rows: OPEN.rows.map((row) => ({
    ...row,
    verdict: "agree" as const,
    judge_verdict: "pass",
    judge_score: 0.4142,
    auto_score: 0.7171,
  })),
  models: [
    { model: "mistral:7b", status: "ranked", agreement: 0.8, decision_pending: false },
    {
      model: "phi3:mini",
      status: "below_threshold",
      agreement: 0.79,
      decision_pending: true,
    },
  ],
  audit: [
    {
      reviewer: "reviewer-one",
      date: "2026-12-01T12:00:00+00:00",
      row_id: "fixed|mistral:7b|good|1|interpretation",
      verdict: "agree",
    },
  ],
};

const WITHHELD: SpotcheckSheet = {
  ...AFTER,
  models: [
    { model: "mistral:7b", status: "ranked", agreement: 0.8, decision_pending: false },
    {
      model: "phi3:mini",
      status: "withheld",
      agreement: 0.79,
      decision_pending: false,
      decision: {
        choice: "withhold",
        reviewer: "reviewer-one",
        date: "2026-12-01T12:05:00+00:00",
        model: "phi3:mini",
      },
    },
  ],
  decisions: [
    {
      choice: "withhold",
      reviewer: "reviewer-one",
      date: "2026-12-01T12:05:00+00:00",
      model: "phi3:mini",
    },
  ],
};

afterEach(() => {
  cleanup();
  vi.clearAllMocks();
});

it("shows fixed and random rows without judge scores before submit", async () => {
  vi.mocked(api.getSpotcheck).mockResolvedValue(OPEN);
  render(<SpotcheckPage />);
  expect(await screen.findByText("Fixed set: ready-made scenarios × seeds 1, 2, 3, 42, 99")).toBeTruthy();
  expect(screen.getByText("Random set: 10 answers per model, seed 42")).toBeTruthy();
  expect(screen.getByText("Cash follows the stored figures.")).toBeTruthy();
  expect(screen.getByText("No stored answer yet.")).toBeTruthy();
  expect(screen.getByText("Live judging is off.")).toBeTruthy();
  expect(screen.getByText(/claude-sonnet-5-5/)).toBeTruthy();
  expect(screen.queryByRole("columnheader", { name: "Judge" })).toBeNull();
  expect(screen.queryByText("0.4142")).toBeNull();
  expect(screen.queryByText("0.7171")).toBeNull();
  expect(screen.queryByText(/ANTHROPIC/)).toBeNull();
  expect(screen.getByRole("button", { name: "Submit spot-check" })).toHaveProperty("disabled", true);
});

it("requires a reviewer name, then records the verdict and the pending decision", async () => {
  vi.mocked(api.getSpotcheck).mockResolvedValue(OPEN);
  vi.mocked(api.submitSpotcheck).mockResolvedValue(AFTER);
  vi.mocked(api.decideSpotcheck).mockResolvedValue(WITHHELD);
  render(<SpotcheckPage />);
  const selects = await screen.findAllByRole("combobox", { name: /Verdict/ });
  for (const select of selects) fireEvent.change(select, { target: { value: "agree" } });
  const submit = screen.getByRole("button", { name: "Submit spot-check" });
  expect(submit).toHaveProperty("disabled", true);
  fireEvent.change(screen.getByRole("textbox", { name: "Reviewer name" }), {
    target: { value: "reviewer-one" },
  });
  expect(submit).toHaveProperty("disabled", false);
  fireEvent.click(submit);
  expect(await screen.findByText("Below threshold, decision pending.")).toBeTruthy();
  expect(screen.getByText(/79%/)).toBeTruthy();
  expect(screen.getByText(/80%/)).toBeTruthy();
  expect(screen.getAllByRole("columnheader", { name: "Judge" }).length).toBeGreaterThan(0);
  expect(screen.getAllByText("0.4142").length).toBeGreaterThan(0);
  expect(screen.getByText("reviewer-one")).toBeTruthy();
  expect(screen.getByText("2026-12-01T12:00:00+00:00")).toBeTruthy();
  expect(screen.getByText("fixed|mistral:7b|good|1|interpretation")).toBeTruthy();
  expect(api.submitSpotcheck).toHaveBeenCalledWith({
    reviewer: "reviewer-one",
    verdicts: [
      { row_id: "fixed|mistral:7b|good|1|interpretation", verdict: "agree" },
      { row_id: "random|phi3:mini|good|2|cash_end", verdict: "agree" },
    ],
  });
  fireEvent.click(screen.getByRole("button", { name: "Withhold ranking" }));
  expect(await screen.findByText("Withhold ranking. reviewer-one, 2026-12-01T12:05:00+00:00")).toBeTruthy();
  expect(screen.queryByRole("button", { name: "Withhold ranking" })).toBeNull();
  expect(api.decideSpotcheck).toHaveBeenCalledWith({
    reviewer: "reviewer-one",
    model: "phi3:mini",
    choice: "withhold",
  });
});
