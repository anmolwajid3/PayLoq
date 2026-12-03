import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { MemoryRouter } from "react-router-dom";
import type { Scenario } from "../api";
import { ScenariosPage } from "./Scenarios";

vi.mock("../api", () => ({
  listScenarios: vi.fn(),
  generatePreset: vi.fn(),
  listRuns: vi.fn().mockResolvedValue({ items: [], total: 0, limit: 100, offset: 0, models: [] }),
  getScorecards: vi.fn().mockResolvedValue({ by_scenario: [] }),
}));

vi.mock("../auth", () => ({
  useAuth: () => ({ lang: "en" as const }),
}));

import * as api from "../api";

const row: Scenario = {
  id: 1,
  slug: "good",
  title_fi: "Hyvä tilanne",
  title_en: "Good situation",
  description_fi: "Pieni konepaja, markkinointiteksti.",
  description_en: "A small machine shop with a healthy cash position and steady growth.",
  behaviour_profile: "good",
  behaviour_fi: "Tämän terveen tapauksen odotetaan tuottavan voittoa koko jakson aikana.",
  behaviour_en: "This healthy case is expected to make a profit across the months.",
  is_preset: true,
  input_json: {},
  created_at: "2026-01-01T00:00:00Z",
  updated_at: "2026-01-01T00:00:00Z",
};

afterEach(() => {
  cleanup();
});

it("shows the scenario's own description, and a subtitle that lists every ready scenario", async () => {
  vi.mocked(api.listScenarios).mockResolvedValue([row]);
  render(
    <MemoryRouter>
      <ScenariosPage />
    </MemoryRouter>,
  );
  expect(
    await screen.findByText("A small machine shop with a healthy cash position and steady growth."),
  ).toBeTruthy();
  expect(screen.queryByText(/konepaja/i)).toBeNull();
  expect(screen.getByText(/cash turning critical later/i)).toBeTruthy();
});
