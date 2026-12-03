import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import type { CompanySession } from "../api";
import { CompanyDataPage } from "./CompanyData";

vi.mock("../api", () => ({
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
  expect(screen.getByText(/Expires in: 60 min · cash_and_invoices\.json/)).toBeTruthy();

  fireEvent.click(screen.getByRole("button", { name: "Discard session" }));
  await waitFor(() => {
    expect(screen.queryByRole("heading", { name: "Active session" })).toBeNull();
    expect(screen.queryByText(/Expires in/)).toBeNull();
    expect(picker().files?.length ?? 0).toBe(0);
    expect(picker().value).toBe("");
  });
  expect(api.discardCompanySession).toHaveBeenCalledOnce();
});
