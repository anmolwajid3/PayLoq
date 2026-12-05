/** Seeds users pick are whole numbers in a small range (the API checks the same). */
export const SEED_MIN = 0;
export const SEED_MAX = 100;
export const SEED_DEFAULT = 42;

/** Monthly reports cover 12–24 months (work order Task A; the API checks the same). */
export const MONTHS_MIN = 12;
export const MONTHS_MAX = 24;

export function parseSeed(text: string): number | null {
  const trimmed = text.trim();
  if (!/^\d+$/.test(trimmed)) return null;
  const seed = Number(trimmed);
  return seed >= SEED_MIN && seed <= SEED_MAX ? seed : null;
}

export function randomSeed(): number {
  return SEED_MIN + Math.floor(Math.random() * (SEED_MAX - SEED_MIN + 1));
}

/** A starting seed: the given one when it is in range, otherwise the default. */
export function startSeed(seed: number | null | undefined): number {
  return typeof seed === "number" && Number.isInteger(seed) && seed >= SEED_MIN && seed <= SEED_MAX
    ? seed
    : SEED_DEFAULT;
}
