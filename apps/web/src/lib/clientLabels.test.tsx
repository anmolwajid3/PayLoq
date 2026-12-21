import { describe, expect, it } from "vitest";
import { clientFieldLabel, clientValueLabel } from "./exportRunPdf";

describe("client statement labels", () => {
  it("translates known fields and keeps unknown keys", () => {
    expect(clientFieldLabel("reportingMonthSource", "fi")).toBe("Raportointikuukauden lähde");
    expect(clientFieldLabel("reportingMonthSource", "en")).toBe("Reporting month source");
    expect(clientFieldLabel("someNewKey", "fi")).toBe("someNewKey");
  });

  it("translates code values and formats numbers", () => {
    expect(clientValueLabel("MONTHLY_REPORTS", "fi")).toBe("Kuukausiraportit");
    expect(clientValueLabel("VAT_SCHEDULE_FALLBACK", "en")).toBe("VAT schedule (fallback)");
    expect(clientValueLabel(null, "fi")).toBe("");
    expect(clientValueLabel("2026-10-31", "fi")).toBe("2026-10-31");
  });
});
