import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import type { CompanySession } from "../api";
import { CompanyDataPage } from "./CompanyData";

vi.mock("../api", () => ({
  ApiError: class ApiError extends Error {
    status: number;
    constructor(status: number, message: string) {
      super(message);
      this.status = status;
    }
  },
  getCompanySession: vi.fn(),
  uploadCompanyFiles: vi.fn(),
  discardCompanySession: vi.fn(),
  companySituationReport: vi.fn(),
  companyChat: vi.fn(),
}));

vi.mock("../auth", () => ({
  useAuth: () => ({ lang: "en" as const }),
}));

import * as api from "../api";

const SESSION: CompanySession = {
  username: "payloq",
  created_at: 1,
  expires_at: 2,
  ttl_remaining_s: 3600,
  filenames: ["cash_and_invoices.json"],
  notes: [],
  model: null,
  has_figures: true,
  figure_summary: {},
  situation_report: null,
  chat: [],
};

function picker(): HTMLInputElement {
  const input = document.querySelector('input[type="file"]');
  if (!(input instanceof HTMLInputElement)) {
    throw new Error("file picker missing");
  }
  return input;
}

beforeEach(() => {
  vi.mocked(api.getCompanySession).mockImplementation(() => new Promise(() => {}));
  vi.mocked(api.uploadCompanyFiles).mockResolvedValue(SESSION);
  vi.mocked(api.discardCompanySession).mockResolvedValue({ cleared: true });
});

afterEach(() => {
  cleanup();
  vi.clearAllMocks();
});

it("clears the uploaded file list and the file picker on discard", async () => {
  render(<CompanyDataPage />);
  const file = new File(["{}"], "cash_and_invoices.json", { type: "application/json" });
  const input = picker();
  fireEvent.change(input, { target: { files: [file] } });
  expect(input.files?.length).toBe(1);
  fireEvent.submit(input.closest("form") as HTMLFormElement);
  expect(await screen.findByRole("heading", { name: "Active session" })).toBeTruthy();
  expect(screen.getByText(/Expires in: 60 min/)).toBeTruthy();
  expect(screen.getByText("cash_and_invoices.json")).toBeTruthy();

  fireEvent.click(screen.getByRole("button", { name: "Discard session" }));
  await waitFor(() => {
    expect(screen.queryByRole("heading", { name: "Active session" })).toBeNull();
    expect(screen.queryByText(/Expires in/)).toBeNull();
    expect(picker().files?.length ?? 0).toBe(0);
    expect(picker().value).toBe("");
  });
  expect(api.discardCompanySession).toHaveBeenCalledOnce();
});

it("renders the report as formatted text and explains a withheld answer", async () => {
  const report = "### Report\n\n**Cash:** 330,000\n- Lowest 287,739\n  - Week 1: 384,908";
  vi.mocked(api.getCompanySession).mockResolvedValue({
    ...SESSION,
    situation_report: report,
  });
  vi.mocked(api.companyChat).mockRejectedValue(
    new api.ApiError(422, "653254.00 is not in the figures; 653254.00 is not in the figures"),
  );
  render(<CompanyDataPage />);
  expect(await screen.findByRole("heading", { name: "Report" })).toBeTruthy();
  expect(screen.queryByText(/###/)).toBeNull();
  expect(screen.getByText("Cash:").tagName).toBe("STRONG");
  expect(screen.getByText("Week 1: 384,908").tagName).toBe("LI");

  const box = screen.getByLabelText("Ask about the figures");
  fireEvent.change(box, { target: { value: "What was revenue?" } });
  fireEvent.submit(box.closest("form") as HTMLFormElement);
  expect(await screen.findByText("The answer was not shown")).toBeTruthy();
  expect(screen.getByText("What was revenue?")).toBeTruthy();
  expect(screen.getByText("Show details (1)")).toBeTruthy();
  expect(screen.queryByText(/653254/)?.closest("details")).toBeTruthy();
});
