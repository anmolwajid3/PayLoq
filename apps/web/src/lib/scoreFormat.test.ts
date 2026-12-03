import { expect, it } from "vitest";
import { formatLatencyMs, formatScore, formatTokens } from "./scoreFormat";

it("shows latency as whole milliseconds, scores to two decimals, and grouped tokens", () => {
  expect(formatLatencyMs(10543.21, "en")).toBe("10,543 ms");
  expect(formatLatencyMs(40, "en")).toBe("40 ms");
  expect(formatLatencyMs(10543.21, "en").includes("s")).toBe(true);
  expect(formatLatencyMs(10543.21, "en").includes("10.5")).toBe(false);
  expect(formatScore(0.8142, "en")).toBe("0.81");
  expect(formatScore(5, "en")).toBe("5.00");
  expect(formatTokens(12345, "en")).toBe("12,345");
});
