import { expect, it } from "vitest";
import { extraAssumedRows } from "./fieldSummary";

const ASSUMED = [
  { field: "cost_shares_of_revenue", value: { materials: 0.4, personnel: 0.3 }, source: "assumed" },
  { field: "cost_shares_of_revenue.materials", value: 0.4, source: "assumed" },
  { field: "covenant_min_cash_eur", value: 38538.65, source: "assumed" },
  { field: "days_payables_outstanding", value: 28.7, source: "assumed" },
  { field: "special_investment_month", value: 2, source: "assumed" },
  { field: "partly_fixed_costs", value: true, source: "assumed" },
  { field: "some_new_value_eur", value: 1200, source: "assumed" },
];

it("shows only values the parameter table does not already show, in plain words", () => {
  const rows = extraAssumedRows(ASSUMED, "en");
  expect(rows.map((r) => r.field)).toEqual([
    "cost_shares_of_revenue",
    "partly_fixed_costs",
    "some_new_value_eur",
  ]);
  const text = rows.map((r) => `${r.label}: ${r.display}`).join("\n");
  expect(text).not.toContain("[object Object]");
  expect(text).not.toContain("_");
  expect(rows[0].display).toContain("Materials, share of sales");
  expect(rows[1].display).toBe("yes");
  expect(rows[2].label).toBe("Some new value");
});

it("returns nothing when there are no assumed values", () => {
  expect(extraAssumedRows(undefined, "fi")).toEqual([]);
});
