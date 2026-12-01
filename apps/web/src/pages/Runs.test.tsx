import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { MemoryRouter } from "react-router-dom";
import type { Run, RunListQuery, Scenario } from "../api";
import { RunsPage } from "./Runs";

vi.mock("../api", () => ({
  listRuns: vi.fn(),
  listScenarios: vi.fn(),
  deleteRun: vi.fn(),
  generatePreset: vi.fn(),
  generateFromText: vi.fn(),
}));

vi.mock("../auth", () => ({
  useAuth: () => ({ lang: "en" as const }),
}));

import * as api from "../api";

const SCENARIOS: Scenario[] = [
  {
    id: 1,
    slug: "good",
    title_fi: "Hyvä",
    title_en: "Good situation",
    description_fi: "",
    description_en: "",
    behaviour_profile: "good",
    behaviour_fi: "",
    behaviour_en: "",
    is_preset: true,
    input_json: {},
    created_at: "2026-01-01T00:00:00Z",
    updated_at: "2026-01-01T00:00:00Z",
  },
  {
    id: 2,
    slug: "weak",
    title_fi: "Heikko",
    title_en: "Weak result",
    description_fi: "",
    description_en: "",
    behaviour_profile: "weak",
    behaviour_fi: "",
    behaviour_en: "",
    is_preset: true,
    input_json: {},
    created_at: "2026-01-01T00:00:00Z",
    updated_at: "2026-01-01T00:00:00Z",
  },
];

function run(id: number): Run {
  const odd = id % 2 === 1;
  return {
    id,
    scenario_id: odd ? 1 : 2,
    scenario_slug: odd ? "good" : "weak",
    source: odd ? "preset" : "from_text",
    llm_adapter: "ollama",
    llm_model: odd ? "llama3.2:1b" : "qwen2.5:3b",
    llm_fallback_note: null,
    seed: id,
    status: id === 2 ? "error" : "ok",
    error_message: null,
    artifact_dir: null,
    validation_ok: true,
    validation_json: null,
    pack_summary: { scenario: odd ? "good" : "weak", last_cash: 1000 },
    from_text: null,
    created_at: odd ? "2026-03-02T12:00:00Z" : "2026-06-15T12:00:00Z",
    artifacts: [],
  };
}

const RUNS = Array.from({ length: 12 }, (_, index) => run(index + 1));

function apply(query: RunListQuery = {}) {
  let items = RUNS.slice();
  if (query.scenario) items = items.filter((row) => row.scenario_slug === query.scenario);
  if (query.status) items = items.filter((row) => row.status === query.status);
  if (query.model) items = items.filter((row) => row.llm_model === query.model);
  if (query.source) items = items.filter((row) => row.source === query.source);
  if (query.seed != null) items = items.filter((row) => row.seed === query.seed);
  if (query.date_from) {
    items = items.filter((row) => row.created_at.slice(0, 10) >= query.date_from!);
  }
  if (query.date_to) {
    items = items.filter((row) => row.created_at.slice(0, 10) <= query.date_to!);
  }
  const offset = query.offset ?? 0;
  const limit = query.limit ?? 10;
  return {
    items: items.slice(offset, offset + limit),
    total: items.length,
    limit,
    offset,
    models: ["llama3.2:1b", "qwen2.5:3b"],
  };
}

function renderPage() {
  return render(
    <MemoryRouter>
      <RunsPage />
    </MemoryRouter>,
  );
}

beforeEach(() => {
  vi.mocked(api.listRuns).mockImplementation(async (query) => apply(query));
  vi.mocked(api.listScenarios).mockResolvedValue(SCENARIOS);
  vi.mocked(api.deleteRun).mockResolvedValue({ deleted: true });
});

afterEach(() => {
  cleanup();
  vi.clearAllMocks();
});

async function shownIds() {
  await screen.findByRole("link", { name: "#1" });
  return screen.getAllByRole("link", { name: /^#\d+$/ }).map((node) => node.textContent);
}

it("filters by scenario, status, model, date range, and seed, and paginates", async () => {
  renderPage();
  expect(await shownIds()).toHaveLength(10);
  expect(screen.getByText("1 / 2")).toBeTruthy();

  fireEvent.change(screen.getByLabelText("Scenario"), { target: { value: "weak" } });
  await waitFor(() => {
    expect(api.listRuns).toHaveBeenCalledWith(expect.objectContaining({ scenario: "weak", offset: 0 }));
  });
  expect(screen.getAllByText("weak").length).toBeGreaterThan(0);
  expect(screen.queryByRole("link", { name: "#1" })).toBeNull();

  fireEvent.change(screen.getByLabelText("Status"), { target: { value: "error" } });
  await waitFor(() => {
    expect(api.listRuns).toHaveBeenCalledWith(
      expect.objectContaining({ scenario: "weak", status: "error" }),
    );
  });
  expect(screen.getByRole("link", { name: "#2" })).toBeTruthy();

  fireEvent.change(screen.getByLabelText("Status"), { target: { value: "all" } });
  fireEvent.change(screen.getByLabelText("Scenario"), { target: { value: "all" } });
  fireEvent.change(screen.getByLabelText("Model"), { target: { value: "llama3.2:1b" } });
  await waitFor(() => {
    expect(api.listRuns).toHaveBeenCalledWith(
      expect.objectContaining({ model: "llama3.2:1b", offset: 0 }),
    );
  });

  fireEvent.change(screen.getByLabelText("Model"), { target: { value: "all" } });
  fireEvent.change(screen.getByLabelText("From date"), { target: { value: "2026-03-01" } });
  fireEvent.change(screen.getByLabelText("To date"), { target: { value: "2026-03-31" } });
  await waitFor(() => {
    expect(api.listRuns).toHaveBeenCalledWith(
      expect.objectContaining({ date_from: "2026-03-01", date_to: "2026-03-31" }),
    );
  });
  expect(screen.queryByRole("link", { name: "#2" })).toBeNull();

  fireEvent.change(screen.getByLabelText("From date"), { target: { value: "" } });
  fireEvent.change(screen.getByLabelText("To date"), { target: { value: "" } });
  fireEvent.change(screen.getByLabelText("Random seed"), { target: { value: "12" } });
  await waitFor(() => {
    expect(api.listRuns).toHaveBeenCalledWith(expect.objectContaining({ seed: 12, offset: 0 }));
  });
  expect(screen.getByRole("link", { name: "#12" })).toBeTruthy();
  expect(screen.queryByRole("link", { name: "#1" })).toBeNull();

  fireEvent.change(screen.getByLabelText("Random seed"), { target: { value: "" } });
  await screen.findByRole("link", { name: "#1" });
  fireEvent.click(screen.getByRole("button", { name: "→" }));
  await waitFor(() => {
    expect(api.listRuns).toHaveBeenCalledWith(expect.objectContaining({ offset: 10, limit: 10 }));
  });
  expect(await screen.findByRole("link", { name: "#11" })).toBeTruthy();
  expect(screen.queryByRole("link", { name: "#1" })).toBeNull();
});

it("asks before delete and skips the request when cancelled", async () => {
  window.confirm = vi.fn(() => false);
  renderPage();
  await screen.findByRole("link", { name: "#1" });
  fireEvent.click(screen.getAllByRole("button", { name: "Delete" })[0]);
  expect(window.confirm).toHaveBeenCalledWith("Delete run #1?");
  expect(api.deleteRun).not.toHaveBeenCalled();
});

it("deletes after confirm", async () => {
  window.confirm = vi.fn(() => true);
  renderPage();
  await screen.findByRole("link", { name: "#1" });
  fireEvent.click(screen.getAllByRole("button", { name: "Delete" })[0]);
  await waitFor(() => expect(api.deleteRun).toHaveBeenCalledWith(1));
});
