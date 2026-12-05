import { describe, expect, it } from "vitest";
import { SEED_MAX, SEED_MIN, parseSeed, randomSeed, startSeed } from "./seed";

describe("seed", () => {
  it("accepts whole numbers from 0 to 100 only", () => {
    expect(parseSeed("0")).toBe(0);
    expect(parseSeed(" 100 ")).toBe(100);
    for (const bad of ["", "-1", "101", "4.5", "abc", "1e2"]) expect(parseSeed(bad)).toBeNull();
  });

  it("random seeds and starting seeds stay in range", () => {
    for (let i = 0; i < 200; i++) {
      const s = randomSeed();
      expect(s).toBeGreaterThanOrEqual(SEED_MIN);
      expect(s).toBeLessThanOrEqual(SEED_MAX);
    }
    expect(startSeed(7)).toBe(7);
    expect(startSeed(54321)).toBe(42);
    expect(startSeed(null)).toBe(42);
  });
});
