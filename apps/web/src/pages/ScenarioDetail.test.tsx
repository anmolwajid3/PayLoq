import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import type { Scenario, ScenarioOutcome } from "../api";
import { ScenarioDetailPage } from "./ScenarioDetail";

vi.mock("../api", () => ({
  getScenario: vi.fn(),
  getScenarioOutcome: vi.fn(),
  generatePreset: vi.fn(),
  listRuns: vi.fn(),
}));

vi.mock("../auth", () => ({
  useAuth: () => ({ lang: "en" as const }),
}));

// Recharts needs a sized container; the charts are not under test here.
vi.mock("../components/CashChart", () => ({
  MonthCashChart: () => null,
  ProjectionChart: () => null,
}));

import * as api from "../api";

const scenario: Scenario = {
  id: 4,
  slug: "cash_turning_critical_later",
  title_fi: "Kassa kriittiseksi myöhemmin",
  title_en: "Cash turning critical later",
  description_fi: "Kassa on vielä plussalla.",
  description_en:
    "Cash is still positive, but at the recent pace it runs out in about five months.",
  behaviour_profile: "cash_turning_critical_later",
  behaviour_fi: "",
  behaviour_en: "",
  is_preset: true,
  input_json: { meta: {} },
  created_at: "2026-01-01T00:00:00Z",
  updated_at: "2026-01-01T00:00:00Z",
};

const outcome: ScenarioOutcome = {
  seed: 42,
  profile: "cash_turning_critical_later",
  as_of: "2026-10-31",
  checks_ok: true,
  deliberately_broken: false,
  problems: [],
  expectations: [
    { en: "Cash is expected to stay above zero for now.", fi: "x", met: true },
    { en: "Cash is expected to fall month after month.", fi: "y", met: false },
  ],
  months: [
    { month: "2025-11", revenue: 75000, net_result: -500, cash: 115000 },
    { month: "2026-10", revenue: 75000, net_result: -700, cash: 35375.07 },
  ],
  balance_history: [],
  projection: [{ week: 1, week_end: "2026-11-07", projected_balance: 74800 }],
  starting_cash_eur: 115000,
  ending_cash_eur: 35375.07,
  target_cash_at_end_eur: 35000,
  ending_vs_target_eur: 375.07,
  net_result_total_eur: -7834,
  lowest_month: { month: "2026-10", cash: 35375.07 },
  lowest_projection: { week: 3, week_end: "2026-11-21", balance: 69300 },
  first_negative_projection: null,
  months_of_cash_left: 4.8,
  dso_start_days: 40,
  dso_end_days: 66,
  invoices: {
    sales_count: 13,
    purchase_count: 11,
    overdue_count: 3,
    overdue_eur: 39412.8,
    sales_eur: 205180.13,
    purchases_eur: 41036.03,
  },
  field_summary: [],
};

afterEach(() => {
  cleanup();
});

it("shows how the scenario behaves and links the latest pack", async () => {
  vi.mocked(api.getScenario).mockResolvedValue(scenario);
  vi.mocked(api.getScenarioOutcome).mockResolvedValue(outcome);
  vi.mocked(api.listRuns).mockResolvedValue({ items: [{ id: 7 }], total: 1 } as never);
  render(
    <MemoryRouter initialEntries={["/scenarios/cash_turning_critical_later"]}>
      <Routes>
        <Route path="/scenarios/:slug" element={<ScenarioDetailPage />} />
      </Routes>
    </MemoryRouter>,
  );
  expect(await screen.findByText("All checks pass")).toBeTruthy();
  expect(screen.getByText(/at the recent pace it runs out in about five months/)).toBeTruthy();
  expect(screen.getByText("Cash is expected to fall month after month.")).toBeTruthy();
  expect(screen.getByText(/40 → 66 days/)).toBeTruthy();
  expect(screen.getByText(/4\.8 months/)).toBeTruthy();
  expect(screen.getByText("not within the 8-week forecast")).toBeTruthy();
  expect((await screen.findByText(/Run #7/)).closest("a")?.getAttribute("href")).toBe("/runs/7");
});
