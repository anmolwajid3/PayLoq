import { useEffect, useMemo, useState } from "react";
import * as api from "../api";
import type { SpotcheckRow, SpotcheckSheet, SpotcheckVerdict } from "../api";
import { useAuth } from "../auth";
import { t } from "../i18n";

function showAnswer(text: string, lang: "fi" | "en"): string {
  const trimmed = text.trim();
  return trimmed ? trimmed : t("answerNotStored", lang);
}

function percent(value: number): string {
  return `${Math.round(value * 100)}%`;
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
        setError(null);
      })
      .catch((err: unknown) => {
        if (!cancelled) setError(err instanceof Error ? err.message : "Error");
      });
    return () => {
      cancelled = true;
    };
  }, []);

  const fixed = useMemo(() => sheet?.rows.filter((row) => row.set === "fixed") ?? [], [sheet]);
  const random = useMemo(() => sheet?.rows.filter((row) => row.set === "random") ?? [], [sheet]);
  const nameOk = reviewer.trim().length > 0;
  const complete = sheet != null && sheet.rows.every((row) => verdicts[row.row_id]);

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
    const filled = sheet.rows.map((row) => {
      const verdict = verdicts[row.row_id];
      if (!verdict) return null;
      return { row_id: row.row_id, verdict };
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
      <p className="muted">{t("spotcheckHint", lang)}</p>
      {error && <div className="error-banner">{error}</div>}
      {sheet && (
        <>
          <p>{sheet.judge_toggle.enabled ? t("liveJudgingOn", lang) : t("liveJudgingOff", lang)}</p>
          <p>
            {t("judgeModel", lang)}: {sheet.judge.name}
          </p>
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
              </p>
              {model.decision_pending && (
                <>
                  <p>{t("belowPending", lang)}</p>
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

          <RowTable
            title={t("fixedSet", lang).replace("{seeds}", sheet.fixed_seeds.join(", "))}
            rows={fixed}
            verdicts={verdicts}
            reveal={sheet.submitted}
            lang={lang}
            onVerdict={setVerdict}
          />
          <RowTable
            title={t("randomSet", lang)
              .replace("{count}", String(sheet.random_per_model))
              .replace("{seed}", String(sheet.random_seed))}
            rows={random}
            verdicts={verdicts}
            reveal={sheet.submitted}
            lang={lang}
            onVerdict={setVerdict}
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
  lang,
  onVerdict,
}: {
  title: string;
  rows: SpotcheckRow[];
  verdicts: Record<string, SpotcheckVerdict>;
  reveal: boolean;
  lang: "fi" | "en";
  onVerdict: (rowId: string, value: string) => void;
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
                <td>{showAnswer(row.model_answer, lang)}</td>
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
                {reveal && <td>{row.judge_score == null ? "—" : String(row.judge_score)}</td>}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </>
  );
}
