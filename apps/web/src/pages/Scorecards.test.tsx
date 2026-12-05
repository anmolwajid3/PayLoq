import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import type { RaceJob, ScorecardBoard } from "../api";
import { MemoryRouter } from "react-router-dom";
import { ScorecardsPage } from "./Scorecards";

vi.mock("../api", () => ({
  getScorecards: vi.fn(),
  getRace: vi.fn(),
  startRace: vi.fn(),
  setLiveJudging: vi.fn(),
  saveJudgeConfig: vi.fn(),
  probeFingpt: vi.fn(),
  saveCostSettings: vi.fn(),
  getInstalledModels: vi.fn(() =>
    Promise.resolve({
      server_reachable: true,
      groups: [
        { group: "small", label_en: "Small general model (up to 4B)", label_fi: "Pieni" },
        { group: "mid", label_en: "Mid-size general model (5–10B)", label_fi: "Keski" },
      ],
      models: [
        {
          model: "qwen2.5:3b",
          group: "small",
          group_label_en: "Small general model (up to 4B)",
          group_label_fi: "Pieni",
          parameters_billion: 3,
          disk_gb: 1.9,
        },
        {
          model: "qwen2.5:7b",
          group: "mid",
          group_label_en: "Mid-size general model (5–10B)",
          group_label_fi: "Keski",
          parameters_billion: 7.6,
          disk_gb: 4.7,
        },
      ],
    }),
  ),
  getLineup: vi.fn(() =>
    Promise.resolve({
      judge: "claude-sonnet-5-5",
      server_reachable: true,
      lineup: [
        {
          slot: "small",
          slot_label_en: "Small general model (up to 4B)",
          slot_label_fi: "Pieni yleismalli (enintään 4 mrd.)",
          model: "qwen2.5:3b",
          parameters_billion: 3,
          score: null,
          reason_en: "no scorecard result yet; preferred default",
          reason_fi: "ei vielä tulosta; oletusvalinta",
        },
      ],
    }),
  ),
}));

vi.mock("../auth", () => ({
  useAuth: () => ({ lang: "en" as const }),
}));

import * as api from "../api";

const FINGPT = "hf.co/gaianet/FinGPT-MT-Llama-3-8B-LoRA-GGUF:Q4_K_M";

const BOARD: ScorecardBoard = {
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
  agreement_threshold: 0.8,
  top_limit: 2,
  top_count: 2,
  recommendation_ready: true,
  cost_fields_note: "cost fields not counted: parser does not read them.",
  top: [
    {
      model: "mistral:7b",
      status: "ranked",
      composite: 5,
      latency_ms: 40,
      parameter_score: 5,
      reading_score: 5,
      mom_score: 5,
      interpretation_score: 5,
      judge_score: 5,
      resource_use: "cpu",
      spot_check_status: "ranked",
      agreement: 0.8,
      exclusion_reason: null,
      cost: {
        cost_per_run_eur: 0.0123,
        cost_per_1k_tokens_eur: 0.004,
        cost_per_quality_eur: 0.00246,
        licence_eur_per_year: 500,
        paid_licence: true,
        breakdown: { hardware_eur: 0.075, upkeep_eur: 0.12, licence_eur: 0.05, electricity_eur: 0.0001 },
      },
    },
    {
      model: "phi3:mini",
      status: "ranked",
      composite: 4,
      latency_ms: 10,
      parameter_score: 4,
      reading_score: 4,
      mom_score: 4,
      interpretation_score: 4,
      judge_score: 4,
      resource_use: "cpu",
      spot_check_status: "ranked",
      agreement: 0.8,
      exclusion_reason: null,
    },
  ],
  why: {
    en: "Showing 2 ranked models by composite score then latency: mistral:7b composite 5 latency 40 ms; phi3:mini composite 4 latency 10 ms.",
    fi: "Näytetään 2 rankattua mallia.",
  },
  others: [
    {
      model: "gemma2:2b",
      status: "below_threshold",
      composite: 9,
      latency_ms: 1,
      parameter_score: null,
      reading_score: null,
      mom_score: null,
      interpretation_score: null,
      judge_score: null,
      resource_use: null,
      spot_check_status: "below_threshold",
      agreement: 0.79,
      exclusion_reason: "Agreement is below the ranking threshold.",
    },
  ],
  race: [
    { model: "mistral:7b", included: true, optional: false, availability: "on", message: null },
    { model: "phi3:mini", included: true, optional: false, availability: "on", message: null },
    { model: "gemma2:2b", included: true, optional: false, availability: "on", message: null },
    { model: "llama3.1:8b", included: true, optional: false, availability: "on", message: null },
    { model: FINGPT, included: true, optional: false, availability: "on", message: null },
    { model: "gemma2:9b", included: false, optional: true, availability: "off", message: null },
  ],
  fingpt: { model: FINGPT, included: true, optional: false, availability: "on", message: null },
  store_error: null,
  race_job: {
    status: "idle",
    percent: 0,
    stage: "idle",
    label_en: "No comparison is running.",
    label_fi: "Vertailu ei ole käynnissä.",
    models_total: 0,
    models_done: 0,
    current_model: null,
    started_by: null,
    started_at: null,
    finished_at: null,
    error: null,
    judge_enabled: false,
    include_optional: false,
    judge_note: null,
    models: [],
  },
};

const DONE: RaceJob = {
  ...BOARD.race_job!,
  status: "done",
  percent: 100,
  stage: "done",
  label_en: "Comparison finished.",
  label_fi: "Vertailu on valmis.",
};

beforeEach(() => {
  vi.stubGlobal("confirm", () => true);
});

afterEach(() => {
  cleanup();
});

function renderPage() {
  return render(
    <MemoryRouter>
      <ScorecardsPage />
    </MemoryRouter>,
  );
}

it("shows the ranked models, the stored why, and the race list", async () => {
  vi.mocked(api.getScorecards).mockResolvedValue(BOARD);
  renderPage();
  expect(await screen.findByText("Showing 2 ranked.")).toBeTruthy();
  expect(screen.getByText("Live judging is off.")).toBeTruthy();
  expect(screen.getByRole("button", { name: "Run comparison" })).toBeTruthy();
  expect(screen.getByText("No comparison is running.")).toBeTruthy();
  expect((screen.getByRole("checkbox", { name: "Live judging" }) as HTMLInputElement).checked).toBe(
    false,
  );
  expect(screen.getAllByText(/claude-sonnet-5-5/).length).toBeGreaterThan(0);
  expect(screen.getByText(BOARD.why.en)).toBeTruthy();
  expect(screen.getByText("Agreement is below the ranking threshold.")).toBeTruthy();
  expect(screen.getByText("Showing 2 ranked models by composite score then latency: mistral:7b composite 5 latency 40 ms; phi3:mini composite 4 latency 10 ms.")).toBeTruthy();
  expect(screen.getAllByText(FINGPT).length).toBeGreaterThan(0);
  expect(screen.getByText("Optional, off")).toBeTruthy();
  expect(screen.queryByText(/unavailable until a Mac/i)).toBeNull();
  expect(screen.getByText("Cost settings")).toBeTruthy();
  expect(screen.getByText("40 ms")).toBeTruthy();
  expect(screen.getByText("0.012 €")).toBeTruthy();
  expect(screen.getByText(/paid licence/)).toBeTruthy();
  expect((await screen.findAllByText("qwen2.5:3b")).length).toBeGreaterThan(0);
  expect(screen.getByText("Models compared when generating")).toBeTruthy();
  expect(screen.getAllByText("5.00").length).toBeGreaterThan(0);
  expect(screen.queryByText(/sk-or/)).toBeNull();
  expect(screen.queryByText(/ANTHROPIC_API_KEY/)).toBeNull();
  expect(screen.queryByText(/OPENROUTER_API_KEY/)).toBeNull();
});

it("starts the approved race and can turn live judging on", async () => {
  vi.mocked(api.getScorecards).mockResolvedValue(BOARD);
  vi.mocked(api.startRace).mockResolvedValue(DONE);
  vi.mocked(api.setLiveJudging).mockResolvedValue({
    ...BOARD.judge_toggle,
    enabled: true,
    updated_by: "payloq",
    updated_at: "2026-12-01T12:00:00+00:00",
  });
  renderPage();
  await waitFor(() =>
    expect(
      (screen.getByRole("checkbox", { name: /qwen2.5:3b/ }) as HTMLInputElement).checked,
    ).toBe(true),
  );
  fireEvent.click(await screen.findByRole("button", { name: "Run comparison" }));
  await waitFor(() =>
    expect(api.startRace).toHaveBeenCalledWith({ models: ["qwen2.5:3b"], depth: "quick" }),
  );
  await waitFor(() =>
    expect(
      (screen.getByRole("button", { name: "Run comparison" }) as HTMLButtonElement).disabled,
    ).toBe(false),
  );

  fireEvent.click(screen.getByRole("checkbox", { name: /qwen2.5:7b/ }));
  fireEvent.click(screen.getByRole("radio", { name: /Full comparison/ }));
  fireEvent.click(screen.getByRole("button", { name: "Run comparison" }));
  await waitFor(() =>
    expect(api.startRace).toHaveBeenLastCalledWith({
      models: ["qwen2.5:3b", "qwen2.5:7b"],
      depth: "full",
    }),
  );
  await waitFor(() =>
    expect(
      (screen.getByRole("button", { name: "Run comparison" }) as HTMLButtonElement).disabled,
    ).toBe(false),
  );

  fireEvent.click(screen.getByRole("checkbox", { name: "Live judging" }));
  expect(api.setLiveJudging).toHaveBeenCalledWith(true);
  expect(await screen.findByText(/Changed by payloq at/)).toBeTruthy();
  expect(screen.queryByText(/ANTHROPIC_API_KEY/)).toBeNull();
});

it("shows a finished comparison without waiting for reload", async () => {
  const running: RaceJob = {
    ...DONE,
    status: "running",
    percent: 2,
    label_en: "Starting the comparison.",
    label_fi: "Vertailu käynnistyy.",
  };
  const finished: ScorecardBoard = { ...BOARD, race_job: DONE };
  vi.mocked(api.getScorecards).mockResolvedValueOnce(BOARD).mockResolvedValue(finished);
  vi.mocked(api.startRace).mockResolvedValue(running);
  vi.mocked(api.getRace).mockResolvedValue(DONE);
  renderPage();
  await waitFor(() =>
    expect(
      (screen.getByRole("checkbox", { name: /qwen2.5:3b/ }) as HTMLInputElement).checked,
    ).toBe(true),
  );
  fireEvent.click(await screen.findByRole("button", { name: "Run comparison" }));
  expect(await screen.findByText("Comparison finished. (100%)")).toBeTruthy();
  expect(
    screen.getByText("Comparison finished. Results below are saved until you run again."),
  ).toBeTruthy();
  expect(screen.getByRole("link", { name: "Review spot-check (optional)" })).toBeTruthy();
});

it("shows stored race progress after reload", async () => {
  const running: ScorecardBoard = {
    ...BOARD,
    race_job: {
      ...DONE,
      status: "running",
      percent: 40,
      label_en: "Running mistral:7b.",
      label_fi: "Ajetaan mistral:7b.",
    },
  };
  vi.mocked(api.getScorecards).mockResolvedValue(running);
  vi.mocked(api.getRace).mockResolvedValue(running.race_job!);
  renderPage();
  expect(await screen.findByText("Running mistral:7b. (40%)")).toBeTruthy();
  expect((screen.getByRole("button", { name: "Run comparison" }) as HTMLButtonElement).disabled).toBe(
    true,
  );
});

it("shows a provisional board and clears the FinGPT warning after the Mac probe", async () => {
  const pending: ScorecardBoard = {
    ...BOARD,
    recommendation_ready: false,
    top: [],
    top_count: 0,
    top_limit: 0,
    why: { en: "", fi: "" },
    provisional: [
      {
        ...BOARD.top[0],
        model: "phi3:mini",
        status: "decision_pending",
        composite: 8,
        judge_score: 0.8,
        flagged_answer_count: 2,
        judge_cap_count: 1,
        failed_judge_count: 3,
      },
    ],
    fingpt: { ...BOARD.fingpt, availability: "unverified", included: false },
    fingpt_warning:
      "FinGPT is unverified. It stays out of the ranking until a Mac pull of this tag is verified.",
    race: BOARD.race.map((entry) =>
      entry.model === FINGPT ? { ...entry, availability: "unverified", included: false } : entry,
    ),
    race_job: DONE,
  };
  const cleared: ScorecardBoard = {
    ...pending,
    fingpt: { ...pending.fingpt, availability: "on", included: true, message: null },
    fingpt_warning: null,
    fingpt_warning_fi: null,
    race: pending.race.map((entry) =>
      entry.model === FINGPT
        ? { ...entry, availability: "on", included: true, message: null }
        : entry,
    ),
  };
  vi.mocked(api.getScorecards).mockResolvedValue(pending);
  vi.mocked(api.probeFingpt).mockResolvedValue(cleared);
  renderPage();
  expect(await screen.findByText("provisional, not recommended")).toBeTruthy();
  expect(
    screen.getByText("No model is ranked yet. Spot-check is required before a recommendation."),
  ).toBeTruthy();
  expect(screen.queryByRole("link", { name: "Use these rankings now" })).toBeNull();
  expect(screen.queryByText("Why these")).toBeNull();
  expect(screen.getByText("Cost settings")).toBeTruthy();
  expect(
    screen.getByText(
      "FinGPT is unverified. It stays out of the ranking until a Mac pull of this tag is verified.",
    ),
  ).toBeTruthy();
  expect(screen.getByText("Unverified")).toBeTruthy();
  expect(screen.getByText("8.00")).toBeTruthy();
  expect(screen.getByText(/Cap hit 1/)).toBeTruthy();
  expect(screen.getByText(/Judge excluded 3/)).toBeTruthy();
  expect(screen.getAllByText("2").length).toBeGreaterThan(0);
  expect(screen.getByRole("link", { name: "Review spot-check" })).toBeTruthy();
  fireEvent.click(screen.getByRole("button", { name: "Check FinGPT pull on this Mac" }));
  await waitFor(() => expect(api.probeFingpt).toHaveBeenCalled());
  await waitFor(() => expect(screen.queryByText(/FinGPT is unverified/)).toBeNull());
  expect(screen.queryByText("Unverified")).toBeNull();
});
