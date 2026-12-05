import { useEffect, useMemo, useState } from "react";
import * as api from "../api";
import type { SpotcheckFailure, SpotcheckRow, SpotcheckSheet, SpotcheckVerdict } from "../api";
import { useAuth } from "../auth";
import { JudgePanel } from "../components/JudgePanel";
import { t } from "../i18n";

function formatSeeds(seeds: number[], lang: "fi" | "en"): string {
  if (seeds.length <= 1) return seeds.join(", ");
  const head = seeds.slice(0, -1).join(", ");
  const tail = String(seeds[seeds.length - 1]);
  return lang === "fi" ? `${head} ja ${tail}` : `${head}, and ${tail}`;
}

function fill(template: string, values: Record<string, string>): string {
  return Object.entries(values).reduce((text, [key, value]) => text.replaceAll(`{${key}}`, value), template);
}

function failureLabel(item: SpotcheckFailure, lang: "fi" | "en"): string {
  if (item.reason === "timed_out") return t("failureTimedOut", lang);
  if (item.reason === "wrong_language") return t("failureWrongLanguage", lang);
  return item.reason;
}

function figureLabel(row: SpotcheckRow, lang: "fi" | "en"): string {
  return (row.figures ?? [])
    .map((figure) => {
      const label = lang === "fi" ? figure.label_fi : figure.label_en;
      const value = figure.value == null ? "—" : String(figure.value);
      return `${label}: ${value}`;
    })
    .join("; ");
}

function percent(value: number): string {
  return `${Math.round(value * 100)}%`;
}

function reviewLabel(status: string | undefined, lang: "fi" | "en"): string {
  if (status === "complete") return t("reviewComplete", lang);
  if (status === "in_progress") return t("reviewInProgress", lang);
  return t("reviewNotStarted", lang);
}

function choiceLabel(choice: string, lang: "fi" | "en"): string {
  if (choice === "withhold") return t("withholdRanking", lang);
  if (choice === "change_judge") return t("changeJudge", lang);
  return choice;
}

export function SpotcheckPage() {
  const { lang } = useAuth();
  const [sheet, setSheet] = useState<SpotcheckSheet | null>(null);
  const [reviewer, setReviewer] = useState("");
  const [verdicts, setVerdicts] = useState<Record<string, SpotcheckVerdict>>({});
  const [notes, setNotes] = useState<Record<string, string>>({});
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    let cancelled = false;
    api
      .getSpotcheck()
      .then((payload) => {
        if (cancelled) return;
        setSheet(payload);
        setReviewer(payload.reviewer ?? "");
        const stored: Record<string, SpotcheckVerdict> = {};
        for (const row of payload.rows) {
          if (row.verdict === "agree" || row.verdict === "disagree" || row.verdict === "unsure") {
            stored[row.row_id] = row.verdict;
          }
        }
        setVerdicts(stored);
        const storedNotes: Record<string, string> = {};
        for (const row of payload.rows) {
          if (row.note) storedNotes[row.row_id] = row.note;
        }
        setNotes(storedNotes);
        setError(null);
      })
      .catch((err: unknown) => {
        if (!cancelled) setError(err instanceof Error ? err.message : "Error");
      });
    return () => {
      cancelled = true;
    };
  }, []);

  const interpretation = useMemo(
    () => sheet?.rows.filter((row) => row.question_id === "interpretation" && row.model_answer.trim()) ?? [],
    [sheet],
  );
  const factual = useMemo(
    () => sheet?.rows.filter((row) => row.question_id !== "interpretation" && row.model_answer.trim()) ?? [],
    [sheet],
  );
  const visibleFailures = useMemo(
    () => (sheet?.automatic_failures ?? []).filter((item) => item.reason !== "empty"),
    [sheet],
  );
  const nameOk = reviewer.trim().length > 0;
  const reviewRows = useMemo(
    () => sheet?.rows.filter((row) => row.model_answer.trim()) ?? [],
    [sheet],
  );
  const complete = reviewRows.length > 0 && reviewRows.every((row) => verdicts[row.row_id]);
  const localStatus =
    sheet?.submitted || sheet?.review_status === "complete"
      ? "complete"
      : Object.keys(verdicts).length > 0
        ? "in_progress"
        : sheet?.review_status;

  function setVerdict(rowId: string, value: string) {
    setVerdicts((current) => {
      const next = { ...current };
      if (value === "agree" || value === "disagree" || value === "unsure") next[rowId] = value;
      else delete next[rowId];
      return next;
    });
  }

  async function onSubmit() {
    if (!sheet || !nameOk || !complete) return;
    const filled = reviewRows.map((row) => {
      const verdict = verdicts[row.row_id];
      if (!verdict) return null;
      const note = (notes[row.row_id] || "").trim();
      return note ? { row_id: row.row_id, verdict, note } : { row_id: row.row_id, verdict };
    });
    if (filled.some((item) => item == null)) return;
    setBusy(true);
    setError(null);
    try {
      const payload = await api.submitSpotcheck({
        reviewer: reviewer.trim(),
        verdicts: filled.filter((item) => item != null),
      });
      setSheet(payload);
    } catch (err: unknown) {
      setError(err instanceof Error ? err.message : "Error");
    } finally {
      setBusy(false);
    }
  }

  async function onDecision(model: string, choice: "withhold" | "change_judge") {
    if (!nameOk) return;
    setBusy(true);
    setError(null);
    try {
      const payload = await api.decideSpotcheck({
        reviewer: reviewer.trim(),
        model,
        choice,
      });
      setSheet(payload);
    } catch (err: unknown) {
      setError(err instanceof Error ? err.message : "Error");
    } finally {
      setBusy(false);
    }
  }

  return (
    <section className="panel">
      <h1>{t("spotcheck", lang)}</h1>
      <div className="page-intro">
        <strong>{t("spotcheckWhatTitle", lang)}</strong>
        <p>{t("spotcheckWhat", lang)}</p>
        <p>{t("spotcheckHowTo", lang)}</p>
      </div>
      <p className="muted">{t("spotcheckHint", lang)}</p>
      {error && <div className="error-banner">{error}</div>}
      {sheet && (
        <>
          <p>{reviewLabel(localStatus, lang)}</p>
          <p>
            {fill(t("agreementAdvisory", lang), {
              count: String(sheet.min_interpretation_reviews ?? 10),
            })}
          </p>
          <p>
            {fill(t("workingMinimum", lang), {
              count: String(sheet.min_interpretation_reviews ?? 10),
            })}
          </p>
          {(sheet.empty_count ?? 0) > 0 && (
            <p>
              {fill(t("emptyAnswers", lang), { count: String(sheet.empty_count) })}
            </p>
          )}
          <p>
            {fill(t("sampleRules", lang), {
              seeds: formatSeeds(sheet.fixed_seeds, lang),
              count: String(sheet.random_per_model),
              seed: String(sheet.random_seed),
            })}
          </p>
          <h2>{t("rubricTitle", lang)}</h2>
          <ul>
            <li>{t("rubricFactual", lang)}</li>
            <li>{t("rubricUnderstandable", lang)}</li>
            <li>{t("rubricInvented", lang)}</li>
            <li>{t("rubricFinnish", lang)}</li>
            <li>{t("rubricAgree", lang)}</li>
          </ul>
          <p>{sheet.judge_toggle.enabled ? t("liveJudgingOn", lang) : t("liveJudgingOff", lang)}</p>
          <JudgePanel
            lang={lang}
            catalog={sheet.judge_catalog ?? []}
            wireModel={sheet.judge.wire_model}
            label={sheet.judge.label || sheet.judge.name}
            prompt={sheet.judge_prompt ?? ""}
            promptCustom={Boolean(sheet.judge_prompt_custom)}
            includePreferences={sheet.include_preferences !== false}
            preferences={sheet.preferences ?? []}
            onSaved={(saved) => {
              setSheet((current) =>
                current
                  ? {
                      ...current,
                      judge: {
                        ...current.judge,
                        name: saved.name,
                        wire_model: saved.wire_model,
                        label: saved.label,
                      },
                      judge_catalog: saved.catalog,
                      judge_prompt: saved.prompt,
                      judge_prompt_custom: saved.prompt_custom,
                      include_preferences: saved.include_preferences,
                    }
                  : current,
              );
            }}
          />
          <form
            className="form"
            onSubmit={(event) => {
              event.preventDefault();
              void onSubmit();
            }}
          >
            <label>
              {t("reviewerName", lang)}
              <input
                value={reviewer}
                onChange={(event) => setReviewer(event.target.value)}
                name="reviewer"
                autoComplete="name"
                required
              />
            </label>
          </form>

          <h2>{t("modelStatus", lang)}</h2>
          {sheet.models.map((model) => (
            <div key={model.model}>
              <p>
                <span className="model-tag">{model.model}</span>
                {" — "}
                <span>{model.status}</span>
                {model.agreement != null && (
                  <>
                    {" — "}
                    {t("agreementLabel", lang)} {percent(model.agreement)}
                  </>
                )}
                {" — "}
                {fill(t("interpretationReviewCount", lang), {
                  count: String(model.interpretation_reviews ?? 0),
                })}
              </p>
              {model.decision_pending && (
                <>
                  <p>{t("belowPending", lang)}</p>
                  <p>
                    {fill(t("agreementAdvisory", lang), {
                      count: String(sheet.min_interpretation_reviews ?? 10),
                    })}
                  </p>
                  <div className="spotcheck-actions">
                    <button
                      type="button"
                      className="btn btn-small"
                      disabled={!nameOk || busy}
                      onClick={() => void onDecision(model.model, "withhold")}
                    >
                      {t("withholdRanking", lang)}
                    </button>
                    <button
                      type="button"
                      className="btn btn-small"
                      disabled={!nameOk || busy}
                      onClick={() => void onDecision(model.model, "change_judge")}
                    >
                      {t("changeJudge", lang)}
                    </button>
                  </div>
                </>
              )}
              {model.decision && (
                <p>
                  {t("recordedDecision", lang)
                    .replace("{choice}", choiceLabel(model.decision.choice, lang))
                    .replace("{reviewer}", model.decision.reviewer)
                    .replace("{date}", model.decision.date)}
                </p>
              )}
            </div>
          ))}

          {visibleFailures.length > 0 && (
            <>
              <h2>{t("automaticFailures", lang)}</h2>
              <ul>
                {visibleFailures.map((item) => (
                  <li key={item.row_id}>
                    <span className="model-tag">{item.model}</span>
                    {" — "}
                    {failureLabel(item, lang)}
                    {item.marker ? ` (${item.marker})` : ""}
                  </li>
                ))}
              </ul>
            </>
          )}

          <RowTable
            title={t("interpretationList", lang)}
            rows={interpretation}
            verdicts={verdicts}
            reveal={sheet.submitted}
            notes={notes}
            lang={lang}
            onVerdict={setVerdict}
            onNote={(rowId, value) => setNotes((current) => ({ ...current, [rowId]: value }))}
          />
          <RowTable
            title={t("factualList", lang)}
            rows={factual}
            verdicts={verdicts}
            reveal={sheet.submitted}
            notes={notes}
            lang={lang}
            onVerdict={setVerdict}
            onNote={(rowId, value) => setNotes((current) => ({ ...current, [rowId]: value }))}
          />

          <p>
            <button
              type="button"
              className="btn btn-primary"
              disabled={!nameOk || !complete || busy}
              onClick={() => void onSubmit()}
            >
              {t("submitSpotcheck", lang)}
            </button>
          </p>

          {sheet.audit.length > 0 && (
            <>
              <h2>{t("auditLog", lang)}</h2>
              <div className="table-wrap">
                <table className="data-table">
                  <thead>
                    <tr>
                      <th>{t("colReviewer", lang)}</th>
                      <th>{t("colDate", lang)}</th>
                      <th>{t("colRowId", lang)}</th>
                      <th>{t("colVerdict", lang)}</th>
                    </tr>
                  </thead>
                  <tbody>
                    {sheet.audit.map((entry, index) => (
                      <tr key={`${entry.row_id}-${entry.date}-${index}`}>
                        <td>{entry.reviewer}</td>
                        <td>{entry.date}</td>
                        <td>{entry.row_id}</td>
                        <td>{entry.verdict}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </>
          )}

          {sheet.decisions.length > 0 && (
            <>
              <h2>{t("decisionLog", lang)}</h2>
              <div className="table-wrap">
                <table className="data-table">
                  <thead>
                    <tr>
                      <th>{t("colChoice", lang)}</th>
                      <th>{t("colReviewer", lang)}</th>
                      <th>{t("colDate", lang)}</th>
                      <th>{t("modelDetail", lang)}</th>
                    </tr>
                  </thead>
                  <tbody>
                    {sheet.decisions.map((entry, index) => (
                      <tr key={`${entry.model}-${entry.date}-${index}`}>
                        <td>{choiceLabel(entry.choice, lang)}</td>
                        <td>{entry.reviewer}</td>
                        <td>{entry.date}</td>
                        <td className="model-tag">{entry.model}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </>
          )}
        </>
      )}
    </section>
  );
}

function RowTable({
  title,
  rows,
  verdicts,
  reveal,
  notes,
  lang,
  onVerdict,
  onNote,
}: {
  title: string;
  rows: SpotcheckRow[];
  verdicts: Record<string, SpotcheckVerdict>;
  reveal: boolean;
  notes: Record<string, string>;
  lang: "fi" | "en";
  onVerdict: (rowId: string, value: string) => void;
  onNote: (rowId: string, value: string) => void;
}) {
  return (
    <>
      <h2>{title}</h2>
      <div className="table-wrap">
        <table className="data-table">
          <thead>
            <tr>
              <th>{t("modelDetail", lang)}</th>
              <th>{t("scenario", lang)}</th>
              <th>{t("seed", lang)}</th>
              <th>{t("colQuestion", lang)}</th>
              <th>{t("colAnswer", lang)}</th>
              <th>{t("colVerdict", lang)}</th>
              <th>{t("whyDisagree", lang)}</th>
              {reveal && <th>{t("colJudge", lang)}</th>}
            </tr>
          </thead>
          <tbody>
            {rows.map((row) => (
              <tr key={row.row_id}>
                <td className="model-tag">{row.model}</td>
                <td>{row.scenario_id}</td>
                <td>{row.seed}</td>
                <td>{row.question}</td>
                <td>
                  {row.model_answer}
                  {row.figures && row.figures.length > 0 && <div>{figureLabel(row, lang)}</div>}
                  {row.figures_missing && <div>{t("figuresMissing", lang)}</div>}
                  {row.field_names && row.field_names.length > 0 && (
                    <div>
                      {fill(t("fieldNameFlag", lang), { names: row.field_names.join(", ") })}
                    </div>
                  )}
                </td>
                <td>
                  <select
                    aria-label={`${t("colVerdict", lang)} ${row.row_id}`}
                    value={verdicts[row.row_id] ?? ""}
                    onChange={(event) => onVerdict(row.row_id, event.target.value)}
                  >
                    <option value="">{t("chooseVerdict", lang)}</option>
                    <option value="agree">{t("agree", lang)}</option>
                    <option value="disagree">{t("disagree", lang)}</option>
                    <option value="unsure">{t("unsure", lang)}</option>
                  </select>
                </td>
                <td>
                  {verdicts[row.row_id] === "disagree" && (
                    <input
                      aria-label={`${t("whyDisagree", lang)} ${row.row_id}`}
                      value={notes[row.row_id] ?? ""}
                      onChange={(event) => onNote(row.row_id, event.target.value)}
                    />
                  )}
                </td>
                {reveal && (
                  <td>
                    {row.judge_score == null ? "—" : String(row.judge_score)}
                    {row.judge_note ? <div>{row.judge_note}</div> : null}
                  </td>
                )}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </>
  );
}
