import { useEffect, useState } from "react";
import * as api from "../api";
import type { RaceJob, ScorecardBoard, ScorecardModel } from "../api";
import { useAuth } from "../auth";
import { t } from "../i18n";

function showValue(value: number | string | null | undefined): string {
  if (value == null || value === "") return "—";
  return String(value);
}

function showResource(value: ScorecardModel["resource_use"]): string {
  if (value == null || value === "") return "—";
  if (typeof value === "string" || typeof value === "number") return String(value);
  return JSON.stringify(value);
}

function raceLabel(availability: string, lang: "fi" | "en"): string {
  if (availability === "off") return t("raceOptionalOff", lang);
  if (availability === "unavailable") return t("raceUnavailable", lang);
  return t("raceOn", lang);
}

function progressText(job: RaceJob | undefined, lang: "fi" | "en"): string {
  if (!job || job.status === "idle") return t("comparisonIdle", lang);
  const label = lang === "fi" ? job.label_fi : job.label_en;
  return `${label} (${job.percent}%)`;
}

function changedText(
  toggle: ScorecardBoard["judge_toggle"],
  lang: "fi" | "en",
): string | null {
  if (!toggle.updated_by || !toggle.updated_at) return null;
  const time = new Date(toggle.updated_at).toLocaleString(lang === "fi" ? "fi-FI" : "en-GB");
  return t("judgeChanged", lang).replace("{name}", toggle.updated_by).replace("{time}", time);
}

export function ScorecardsPage() {
  const { lang } = useAuth();
  const [board, setBoard] = useState<ScorecardBoard | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [includeOptional, setIncludeOptional] = useState(false);
  const [busy, setBusy] = useState(false);
  const [watching, setWatching] = useState(false);

  useEffect(() => {
    let cancelled = false;
    api
      .getScorecards()
      .then((payload) => {
        if (cancelled) return;
        setBoard(payload);
        setError(null);
        if (payload.race_job?.status === "running") setWatching(true);
      })
      .catch((err: unknown) => {
        if (!cancelled) setError(err instanceof Error ? err.message : "Error");
      });
    return () => {
      cancelled = true;
    };
  }, []);

  useEffect(() => {
    if (!watching) return;
    let cancelled = false;

    async function follow() {
      try {
        const job = await api.getRace();
        if (cancelled) return;
        if (job.status === "running") {
          setBoard((current) => (current ? { ...current, race_job: job } : current));
          return;
        }
        const payload = await api.getScorecards();
        if (cancelled) return;
        setBoard(payload);
        setError(null);
        setWatching(false);
      } catch (err: unknown) {
        if (!cancelled) setError(err instanceof Error ? err.message : "Error");
      }
    }

    void follow();
    const timer = setInterval(() => {
      void follow();
    }, 1000);
    return () => {
      cancelled = true;
      clearInterval(timer);
    };
  }, [watching]);

  async function onRun() {
    setBusy(true);
    setError(null);
    try {
      const job = await api.startRace({ include_optional: includeOptional });
      setBoard((current) => (current ? { ...current, race_job: job } : current));
      if (job.status === "running") setWatching(true);
      else {
        const payload = await api.getScorecards();
        setBoard(payload);
      }
    } catch (err: unknown) {
      setError(err instanceof Error ? err.message : "Error");
    } finally {
      setBusy(false);
    }
  }

  async function onJudge(enabled: boolean) {
    setError(null);
    try {
      const toggle = await api.setLiveJudging(enabled);
      setBoard((current) =>
        current
          ? { ...current, judge_toggle: toggle, judge: { ...current.judge, live: toggle.enabled } }
          : current,
      );
    } catch (err: unknown) {
      setError(err instanceof Error ? err.message : "Error");
    }
  }

  return (
    <section className="panel">
      <h1>{t("scorecards", lang)}</h1>
      <p className="muted">{t("scorecardsHint", lang)}</p>
      {error && <div className="error-banner">{error}</div>}
      {board && (
        <>
          <p>
            {board.judge_toggle.enabled ? t("liveJudgingOn", lang) : t("liveJudgingOff", lang)}
          </p>
          <label className="check-row">
            <input
              type="checkbox"
              checked={board.judge_toggle.enabled}
              onChange={(event) => {
                void onJudge(event.target.checked);
              }}
            />
            {t("liveJudgingToggle", lang)}
          </label>
          {changedText(board.judge_toggle, lang) && <p>{changedText(board.judge_toggle, lang)}</p>}
          <div className="race-actions">
            <button
              type="button"
              className="btn btn-primary"
              disabled={busy || board.race_job?.status === "running"}
              onClick={() => {
                void onRun();
              }}
            >
              {t("runComparison", lang)}
            </button>
            <label className="check-row">
              <input
                type="checkbox"
                checked={includeOptional}
                disabled={busy || board.race_job?.status === "running"}
                onChange={(event) => setIncludeOptional(event.target.checked)}
              />
              {t("includeOptionalGemma", lang)}
            </label>
          </div>
          <p>{progressText(board.race_job, lang)}</p>
          {board.race_job?.judge_note && <p>{board.race_job.judge_note}</p>}
          <p>
            {t("judgeModel", lang)}: {board.judge.name}
          </p>
          <p>
            {t("agreementRule", lang).replace("{threshold}", String(board.agreement_threshold))}
          </p>
          <p>{t("showingRanked", lang).replace("{count}", String(board.top_count))}</p>
          <div className="table-wrap">
            <table className="data-table">
              <thead>
                <tr>
                  <th>{t("modelDetail", lang)}</th>
                  <th>{t("colComposite", lang)}</th>
                  <th>{t("colParam", lang)}</th>
                  <th>{t("colRead", lang)}</th>
                  <th>{t("colMom", lang)}</th>
                  <th>{t("colInterp", lang)}</th>
                  <th>{t("colJudge", lang)}</th>
                  <th>{t("colLatency", lang)}</th>
                  <th>{t("colResource", lang)}</th>
                  <th>{t("colSpotCheck", lang)}</th>
                </tr>
              </thead>
              <tbody>
                {board.top.map((row) => (
                  <tr key={row.model}>
                    <td className="model-tag">{row.model}</td>
                    <td>{showValue(row.composite)}</td>
                    <td>{showValue(row.parameter_score)}</td>
                    <td>{showValue(row.reading_score)}</td>
                    <td>{showValue(row.mom_score)}</td>
                    <td>{showValue(row.interpretation_score)}</td>
                    <td>{showValue(row.judge_score)}</td>
                    <td>{showValue(row.latency_ms)}</td>
                    <td>{showResource(row.resource_use)}</td>
                    <td>{showValue(row.spot_check_status)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <h2>{t("whyThese", lang)}</h2>
          <p>{lang === "fi" ? board.why.fi : board.why.en}</p>
          <h2>{t("otherModels", lang)}</h2>
          <div className="table-wrap">
            <table className="data-table">
              <thead>
                <tr>
                  <th>{t("modelDetail", lang)}</th>
                  <th>{t("status", lang)}</th>
                  <th>{t("colExclusion", lang)}</th>
                </tr>
              </thead>
              <tbody>
                {board.others.map((row) => (
                  <tr key={row.model}>
                    <td className="model-tag">{row.model}</td>
                    <td>{showValue(row.status)}</td>
                    <td>{showValue(row.exclusion_reason)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <h2>{t("raceModels", lang)}</h2>
          <ul>
            {board.race.map((entry) => (
              <li key={entry.model}>
                <span className="model-tag">{entry.model}</span>
                {" — "}
                <span>{raceLabel(entry.availability, lang)}</span>
                {entry.message ? ` — ${lang === "fi" && entry.message_fi ? entry.message_fi : entry.message}` : ""}
              </li>
            ))}
          </ul>
        </>
      )}
    </section>
  );
}
