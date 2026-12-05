import type { OutputOptions } from "../api";

/** Limits match the generator (payloq_schemas.constants). */
export const OUTPUT_LIMITS = {
  invoices: [10, 60],
  history: [8, 104],
  projection: [6, 13],
} as const;

export const DEFAULT_OUTPUT: Required<Omit<OutputOptions, "invoice_count">> & {
  invoice_count: number | null;
} = {
  invoice_count: null,
  history_weeks: 26,
  projection_weeks: 8,
  accounting_entries: true,
  excel: true,
  csv: false,
  number_style: "fi",
  date_style: "iso",
};

export type OutputChoice = typeof DEFAULT_OUTPUT;

function within(value: number, [low, high]: readonly [number, number]): boolean {
  return Number.isInteger(value) && value >= low && value <= high;
}

/** True when every number is inside its limits. */
export function outputValid(value: OutputChoice): boolean {
  return (
    (value.invoice_count == null || within(value.invoice_count, OUTPUT_LIMITS.invoices)) &&
    within(value.history_weeks, OUTPUT_LIMITS.history) &&
    within(value.projection_weeks, OUTPUT_LIMITS.projection)
  );
}

/** Only the settings that differ from the defaults, or undefined when none do. */
export function outputRequest(value: OutputChoice): OutputOptions | undefined {
  const changed = Object.fromEntries(
    Object.entries(value).filter(
      ([key, v]) => v !== DEFAULT_OUTPUT[key as keyof OutputChoice],
    ),
  ) as OutputOptions;
  return Object.keys(changed).length ? changed : undefined;
}
