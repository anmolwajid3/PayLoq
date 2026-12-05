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
