import { cleanup, fireEvent, render, screen, within } from "@testing-library/react";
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
      model_answer: "Cash at the end is 100.",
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

it("shows interpretation and factual lists without judge scores before submit", async () => {
  vi.mocked(api.getSpotcheck).mockResolvedValue(OPEN);
  render(<SpotcheckPage />);
  expect(await screen.findByRole("heading", { name: "Interpretation" })).toBeTruthy();
  expect(screen.getByRole("heading", { name: "Factual" })).toBeTruthy();
  expect(screen.getByText("Cash follows the stored figures.")).toBeTruthy();
  expect(screen.getByText("Cash at the end is 100.")).toBeTruthy();
  expect(screen.queryByText("No stored answer yet.")).toBeNull();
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
  expect(screen.getAllByText(/79%/).length).toBeGreaterThan(0);
  expect(screen.getAllByText(/80%/).length).toBeGreaterThan(0);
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

function listTable(name: string) {
  const heading = screen.getByRole("heading", { name });
  const wrap = heading.nextElementSibling as HTMLElement;
  return within(wrap);
}

it("shows interpretation and factual lists", async () => {
  vi.mocked(api.getSpotcheck).mockResolvedValue({
    ...OPEN,
    rows: [
      {
        ...OPEN.rows[0],
        question: "Miksi kassa muuttuu ennusteessa? Käytä vain annettuja lukuja; älä keksi syitä.",
        model_answer: "Tulkinta vastaus.",
      },
      {
        ...OPEN.rows[1],
        question_id: "cash_end",
        question: "Mikä on kassasaldo kauden lopussa? Vastaa JSON: {\"value\": <luku>}",
        model_answer: "Luku vastaus.",
      },
    ],
  });
  render(<SpotcheckPage />);
  expect(await screen.findByRole("heading", { name: "Interpretation" })).toBeTruthy();
  expect(listTable("Interpretation").getByText("Tulkinta vastaus.")).toBeTruthy();
  expect(
    listTable("Interpretation").getByText(
      "Miksi kassa muuttuu ennusteessa? Käytä vain annettuja lukuja; älä keksi syitä.",
    ),
  ).toBeTruthy();
  expect(listTable("Interpretation").queryByText("Luku vastaus.")).toBeNull();
  expect(listTable("Factual").getByText("Luku vastaus.")).toBeTruthy();
  expect(listTable("Factual").getByText(/Mikä on kassasaldo kauden lopussa/)).toBeTruthy();
  expect(listTable("Factual").queryByText("Tulkinta vastaus.")).toBeNull();
});

it("shows the sample rules", async () => {
  vi.mocked(api.getSpotcheck).mockResolvedValue(OPEN);
  render(<SpotcheckPage />);
  expect(await screen.findByText(/the same cases for every model/)).toBeTruthy();
  expect(screen.getByText(/The answer text is not part of the selection/)).toBeTruthy();
  expect(
    screen.getByText(
      /Fixed set: every ready-made scenario at seeds 1, 2, 3, 42, and 99, interpretation only/,
    ),
  ).toBeTruthy();
});

it("shows the rubric before submit", async () => {
  vi.mocked(api.getSpotcheck).mockResolvedValue(OPEN);
  render(<SpotcheckPage />);
  expect(await screen.findByRole("heading", { name: "Rubric" })).toBeTruthy();
  expect(screen.getByText(/No unsupported external cause/)).toBeTruthy();
  expect(screen.getByText(/The verdict does not change stored scores/)).toBeTruthy();
  expect(screen.queryByRole("columnheader", { name: "Judge" })).toBeNull();
});

it("shows how many empty answers were not reviewed", async () => {
  vi.mocked(api.getSpotcheck).mockResolvedValue({ ...OPEN, empty_count: 4 });
  render(<SpotcheckPage />);
  expect(await screen.findByText("4 answers were empty and are not reviewed.")).toBeTruthy();
});

it("shows that 10 is the working minimum", async () => {
  vi.mocked(api.getSpotcheck).mockResolvedValue({ ...OPEN, min_interpretation_reviews: 10 });
  render(<SpotcheckPage />);
  expect(await screen.findByText("10 is the working minimum until you confirm it.")).toBeTruthy();
  expect(
    screen.getByText(
      "Agreement counts interpretation reviews only, and only after 10 of them. Exact 80% is ranked. Spot-check does not change scores.",
    ),
  ).toBeTruthy();
});
