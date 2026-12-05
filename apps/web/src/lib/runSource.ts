import { t, type Lang } from "../i18n";

/** Plain name for where a run's figures came from (never the internal code). */
export function sourceLabel(source: string | null | undefined, lang: Lang): string {
  switch ((source || "").trim()) {
    case "preset":
      return t("sourcePreset", lang);
    case "from_text":
      return t("sourceFromText", lang);
    case "":
      return t("sourceOther", lang);
    default: {
      const words = String(source).replace(/[_-]+/g, " ").trim();
      return words.charAt(0).toUpperCase() + words.slice(1);
    }
  }
}

/** Plain name for where one parameter value came from. */
export function fieldSourceLabel(
  source: string | null | undefined,
  lang: Lang,
  runSource?: string | null,
): string {
  switch ((source || "").trim()) {
    case "":
      return "";
    case "stated":
      // Ready-made scenarios store their values; nothing was read from text.
      return t(runSource === "preset" ? "srcScenario" : "srcStated", lang);
    case "derived":
      return t("srcDerived", lang);
    case "assumed":
      return t("srcAssumed", lang);
    case "default":
      return t("srcDefault", lang);
    default:
      return String(source).replace(/[_-]+/g, " ");
  }
}

/** FI band as shown to people. */
export function fiBandLabel(band: string | null | undefined, lang: Lang): string | null {
  if (band == null || band === "") return null;
  if (band === "n/a") return t("notApplicable", lang);
  return band;
}

/** True when the judge was skipped because live judging was switched off. */
export function isJudgeOff(reason: string | null | undefined): boolean {
  return /live judging is off|not chosen for this run/i.test(reason || "");
}
