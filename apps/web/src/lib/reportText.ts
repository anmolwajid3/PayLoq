import type { Report, ReportModel } from "../api";
import type { Lang } from "../i18n";
import { t } from "../i18n";
import { fmtEur } from "./format";

export function score(value: number | null | undefined): string {
  return value == null ? "—" : value.toFixed(2);
}

export function seconds(ms: number | null | undefined): string {
  return ms == null ? "—" : `${(ms / 1000).toFixed(1)} s`;
}

export function euros(value: number | null | undefined, lang: Lang): string {
  return value == null ? "—" : fmtEur(value, lang);
}

/** Column headers and cells for the models table, shared by the page and the PDF. */
export function modelColumns(lang: Lang): string[] {
  return [
    t("reportPlace", lang),
    t("filterModel", lang),
    t("reportGroup", lang),
    t("reportOverall", lang),
    t("reportParameters", lang),
    t("reportReading", lang),
    t("reportChanges", lang),
    t("reportInterpretation", lang),
    t("reportFinnish", lang),
    t("reportOverallFi", lang),
    t("reportOverallEn", lang),
    t("reportLatency", lang),
    t("colTokens", lang),
    t("colMemory", lang),
    t("reportCostRun", lang),
    t("reportHuman", lang),
  ];
}

export function modelCells(model: ReportModel, lang: Lang): string[] {
  return [
    model.place != null ? String(model.place) : "—",
    model.model,
    lang === "fi" ? model.group_label_fi : model.group_label_en,
    model.finished ? score(model.overall) : model.reason || t("reportNotFinished", lang),
    score(model.parameters),
    score(model.reading),
    score(model.changes),
    score(model.interpretation),
    score(model.finnish),
    score(model.overall_fi),
    score(model.overall_en),
    seconds(model.latency_ms),
    model.tokens_per_answer_set != null ? String(Math.round(model.tokens_per_answer_set)) : "—",
    model.memory_gb != null ? `${model.memory_gb} GB` : "—",
    euros(model.cost_per_run_eur, lang),
    model.human_reviewed ? `${score(model.human_score)} (${model.human_reviewed})` : "—",
  ];
}

/** Plain sentences for the findings, from the numbers only. */
export function findingLines(report: Report, lang: Lang): string[] {
  const f = report.findings;
  const lines: string[] = [];
  const say = (key: Parameters<typeof t>[0], model: string, value: string) =>
    lines.push(t(key, lang).replace("{model}", model).replace("{value}", value));
  if (f.best_overall) {
    const best = report.models.find((m) => m.model === f.best_overall);
    say("reportFindBest", f.best_overall, score(best?.overall));
  }
  for (const [, pick] of Object.entries(f.best_in_group)) {
    const model = report.models.find((m) => m.model === pick.model);
    const group = model ? (lang === "fi" ? model.group_label_fi : model.group_label_en) : "";
    lines.push(
      t("reportFindGroup", lang)
        .replace("{group}", group)
        .replace("{model}", pick.model)
        .replace("{value}", score(pick.overall)),
    );
  }
  if (f.best_interpretation)
    say("reportFindInterp", f.best_interpretation.model, score(f.best_interpretation.value));
  if (f.best_parameters)
    say("reportFindParams", f.best_parameters.model, score(f.best_parameters.value));
  if (f.best_finnish) say("reportFindFinnish", f.best_finnish.model, score(f.best_finnish.value));
  if (f.fastest) say("reportFindFastest", f.fastest.model, seconds(f.fastest.value));
  if (f.best_value) say("reportFindValue", f.best_value.model, euros(f.best_value.value, lang));
  return lines;
}

export function spotCheckLines(report: Report, lang: Lang): string[] {
  const s = report.spot_checks;
  const pct = (v: number | null) => (v == null ? "—" : `${Math.round(v * 100)} %`);
  return [
    t("reportSpotData", lang)
      .replace("{n}", String(s.data_reviewed))
      .replace("{share}", pct(s.data_credible_share)),
    t("reportSpotAnswers", lang)
      .replace("{n}", String(s.answers_reviewed))
      .replace("{share}", pct(s.agreement_with_judge)),
    ...s.data_notes.map((note) => `• ${note.id}: ${note.note}`),
  ];
}
