import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import type { ScorecardBoard } from "../api";
import { ScorecardsPage } from "./Scorecards";

vi.mock("../api", () => ({
  getScorecards: vi.fn(),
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
  top_limit: 3,
  top_count: 2,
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
};

afterEach(() => {
  cleanup();
});

it("shows the ranked models, the stored why, and the race list", async () => {
  vi.mocked(api.getScorecards).mockResolvedValue(BOARD);
  render(<ScorecardsPage />);
  expect(await screen.findByText("Showing 2 ranked.")).toBeTruthy();
  expect(screen.getByText("Live judging is off.")).toBeTruthy();
  expect(screen.getByText(/claude-sonnet-5-5/)).toBeTruthy();
  expect(screen.getByText(BOARD.why.en)).toBeTruthy();
  expect(screen.getByText("Agreement is below the ranking threshold.")).toBeTruthy();
  expect(screen.getByText("Showing 2 ranked models by composite score then latency: mistral:7b composite 5 latency 40 ms; phi3:mini composite 4 latency 10 ms.")).toBeTruthy();
  expect(screen.getAllByText(FINGPT).length).toBeGreaterThan(0);
  expect(screen.getByText("Optional, off")).toBeTruthy();
  expect(screen.queryByText(/unavailable until a Mac/i)).toBeNull();
  expect(screen.queryByText(/sk-or/)).toBeNull();
  expect(screen.queryByText(/ANTHROPIC_API_KEY/)).toBeNull();
  expect(screen.queryByText(/OPENROUTER_API_KEY/)).toBeNull();
});
