import type { Report, ReportModel, ReportReference } from "../api";
import type { Lang } from "../i18n";
import { dict, t, type MsgKey } from "../i18n";
import { formatEuroSmall } from "./scoreFormat";

export function score(value: number | null | undefined): string {
  return value == null ? "—" : value.toFixed(2);
}

export function seconds(ms: number | null | undefined): string {
  return ms == null ? "—" : `${(ms / 1000).toFixed(1)} s`;
}

/** Euros with enough decimals for small per-run costs (0.197 €, not €0). */
export function euros(value: number | null | undefined, lang: Lang): string {
  return formatEuroSmall(value, lang);
}

/** A scenario's name for reading (cash_critical → cash critical). */
export function scenarioName(id: string | null | undefined): string {
  return (id || "—").replace(/_/g, " ");
}

/** When the comparison finished, as a reader's date and time. */
export function finishedAt(value: string | null | undefined, lang: Lang): string {
  if (!value) return "—";
  const when = new Date(value);
  return Number.isNaN(when.getTime())
    ? value
    : when.toLocaleString(lang === "fi" ? "fi-FI" : "en-GB", {
        dateStyle: "medium",
        timeStyle: "short",
      });
}

/** Ranked models only; the others are listed apart with the reason. */
export function rankedModels(report: Report): ReportModel[] {
  return report.models.filter((m) => m.finished);
}

export function notRankedColumns(lang: Lang): string[] {
  return [t("filterModel", lang), t("reportGroup", lang), t("reportAnswered", lang), t("reportReason", lang)];
}

export function notRankedRows(report: Report, lang: Lang): string[][] {
  return report.models
    .filter((m) => !m.finished)
    .map((m) => [
      m.model,
      lang === "fi" ? m.group_label_fi : m.group_label_en,
      m.asked_sets
        ? t("reportAnsweredOf", lang)
            .replace("{n}", String(m.answered_sets ?? 0))
            .replace("{total}", String(m.asked_sets))
        : "—",
      (lang === "fi" ? m.reason_fi || m.reason : m.reason) || t("reportNotFinished", lang),
    ]);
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
    score(model.overall),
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

/** The cloud reference as a row of the models table (not ranked). */
export function referenceCells(ref: ReportReference, lang: Lang): string[] {
  if (!ref.available) {
    return [
      t("reportRefPlace", lang),
      ref.model || "—",
      t("reportRefGroup", lang),
      (lang === "fi" ? ref.reason_fi : ref.reason) || t("reportNotFinished", lang),
      ...Array(10).fill("—"),
    ];
  }
  return [
    t("reportRefPlace", lang),
    ref.model || "—",
    t("reportRefGroup", lang),
    score(ref.overall),
    score(ref.parameters),
    score(ref.reading),
    score(ref.changes),
    score(ref.interpretation),
    score(ref.finnish),
    score(ref.overall_fi),
    score(ref.overall_en),
    seconds(ref.latency_ms),
    ref.tokens_per_answer_set != null ? String(Math.round(ref.tokens_per_answer_set)) : "—",
    "—",
    euros(ref.cost_eur, lang),
    "—",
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
  const ref = report.reference;
  const best = report.models.find((m) => m.model === f.best_overall);
  if (ref?.available && ref.overall != null && best?.overall != null) {
    lines.push(
      t("reportFindReference", lang)
        .replace("{ref}", ref.model || "—")
        .replace("{value}", score(ref.overall))
        .replace("{model}", best.model)
        .replace("{local}", score(best.overall)),
    );
  }
  return lines;
}

/** A data sample's name for reading: "d|good|month" → "good – one month's …". */
export function sampleName(id: string, lang: Lang): string {
  const [, source, kind] = id.split("|");
  if (!source || !kind) return id;
  const key = `reviewKind_${kind}` as MsgKey;
  const what = key in dict ? t(key, lang) : kind;
  return `${scenarioName(source)} – ${what}`;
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
    ...s.data_notes.filter((note) => note.note).map((note) => `• ${sampleName(note.id, lang)}: ${note.note}`),
  ];
}
