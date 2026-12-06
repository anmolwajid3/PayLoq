import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import type { ReviewPayload } from "../api";
import { MemoryRouter } from "react-router-dom";
import { SpotcheckPage } from "./Spotcheck";

vi.mock("../api", () => ({
  getReview: vi.fn(),
  reviewAnswer: vi.fn(),
  reviewData: vi.fn(),
}));

vi.mock("../auth", () => ({
  useAuth: () => ({ lang: "en" as const }),
}));

import * as api from "../api";

const SUMMARY = {
  answers_reviewed: 0,
  agreement_with_judge: null,
  agreement_pairs: 0,
  models: [],
  data_reviewed: 0,
  data_credible_share: null,
  data_by_kind: {},
  data_notes: [],
};

const PAYLOAD: ReviewPayload = {
  benchmark_finished_at: "2026-12-01T10:00:00Z",
  summary: SUMMARY,
  data: [
    {
      id: "good|42|invoices",
      source: "good",
      kind: "invoices",
      context: {
        description_en: "A steady small shop.",
        description_fi: "Vakaa pieni kauppa.",
        industry: "retail",
        company_size: "small",
      },
      content: [{ id: "INV-1", customer: "Acme", amount_gross_eur: 1200, due_date: "2026-01-10" }],
      review: null,
    },
  ],
  answers: [
    {
      id: "a1",
      model: "",
      scenario_id: "good",
      seed: 42,
      language: "en",
      question: "Why does cash change?",
      answer: "Cash falls because invoices are paid late.",
      withheld: false,
      reviewed: false,
    },
  ],
};

afterEach(() => {
  cleanup();
  vi.clearAllMocks();
});

it("shows a data sample and saves a verdict", async () => {
  vi.mocked(api.getReview).mockResolvedValue(PAYLOAD);
  vi.mocked(api.reviewData).mockResolvedValue({
    ...PAYLOAD,
    summary: { ...SUMMARY, data_reviewed: 1, data_credible_share: 1 },
  });
  render(
    <MemoryRouter>
      <SpotcheckPage />
    </MemoryRouter>,
  );
  expect(await screen.findByText("A steady small shop.")).toBeTruthy();
  expect(screen.getByText("Acme")).toBeTruthy();
  const save = screen.getByRole("button", { name: "Save and next" }) as HTMLButtonElement;
  expect(save.disabled).toBe(true);
  fireEvent.click(screen.getByLabelText("Credible"));
  fireEvent.click(save);
  expect(api.reviewData).toHaveBeenCalledWith({
    id: "good|42|invoices",
    verdict: "credible",
    note: "",
  });
  expect(await screen.findByText("1 samples rated")).toBeTruthy();
});

it("hides the model until the answer is rated on all three points", async () => {
  vi.mocked(api.getReview).mockResolvedValue(PAYLOAD);
  vi.mocked(api.reviewAnswer).mockResolvedValue({
    ...PAYLOAD,
    answers: [
      {
        ...PAYLOAD.answers[0],
        model: "qwen2.5:7b",
        reviewed: true,
        judge_score: 0.8,
        code_score: 0.9,
        review: {
          ratings: { factual: "yes", understandable: "yes", no_invented_causes: "partly" },
          note: "",
          reviewer: "p",
          at: "now",
        },
      },
    ],
  });
  render(
    <MemoryRouter>
      <SpotcheckPage />
    </MemoryRouter>,
  );
  fireEvent.click(await screen.findByRole("tab", { name: /Model answers/ }));
  expect(screen.getByText("Cash falls because invoices are paid late.")).toBeTruthy();
  expect(screen.queryByText("qwen2.5:7b")).toBeNull();
  const groups = Array.from(document.querySelectorAll("fieldset.axis-row"));
  expect(groups).toHaveLength(3);
  const save = screen.getByRole("button", { name: "Save and next" }) as HTMLButtonElement;
  fireEvent.click(groups[0].querySelectorAll("input")[0]);
  expect(save.disabled).toBe(true);
  fireEvent.click(groups[1].querySelectorAll("input")[0]);
  fireEvent.click(groups[2].querySelectorAll("input")[1]);
  expect(save.disabled).toBe(false);
  fireEvent.click(save);
  expect(api.reviewAnswer).toHaveBeenCalledWith({
    id: "a1",
    ratings: { factual: "yes", understandable: "yes", no_invented_causes: "partly" },
    note: "",
  });
  expect(await screen.findByText("qwen2.5:7b")).toBeTruthy();
});

it("shows the three steps of the model comparison", async () => {
  vi.mocked(api.getReview).mockResolvedValue(PAYLOAD);
  render(
    <MemoryRouter initialEntries={["/spotcheck"]}>
      <SpotcheckPage />
    </MemoryRouter>,
  );
  expect(await screen.findByText("Compare models")).toBeTruthy();
  expect(screen.getByText("0 of 2 checked")).toBeTruthy();
  expect(screen.getByRole("link", { name: /Report/ }).getAttribute("href")).toBe("/report");
});

it("says when there are no answers yet", async () => {
  vi.mocked(api.getReview).mockResolvedValue({ ...PAYLOAD, answers: [] });
  render(
    <MemoryRouter>
      <SpotcheckPage />
    </MemoryRouter>,
  );
  fireEvent.click(await screen.findByRole("tab", { name: /Model answers/ }));
  expect(screen.getByText(/No answers yet/)).toBeTruthy();
});
