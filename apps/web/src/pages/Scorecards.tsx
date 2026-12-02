import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import * as api from "../api";
import type { RaceJob, ScorecardBoard, ScorecardModel } from "../api";
import { useAuth } from "../auth";
import { JudgePanel } from "../components/JudgePanel";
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

function reviewLabel(status: string | undefined, lang: "fi" | "en"): string {
  if (status === "complete") return t("reviewComplete", lang);
  if (status === "in_progress") return t("reviewInProgress", lang);
  return t("reviewNotStarted", lang);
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
    const hasResults =
      (board?.top_count ?? 0) > 0 || board?.race_job?.status === "done";
    if (hasResults && !window.confirm(t("replaceComparison", lang))) return;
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
          <p>{reviewLabel(board.review_status, lang)}</p>
          {board.race_job?.status === "done" && (
            <div className="next-banner" role="status">
              <p>{t("raceFinishedBanner", lang)}</p>
              <div className="row-actions">
                <Link className="btn btn-small" to="/spotcheck">
                  {t("reviewSpotcheck", lang)}
                </Link>
                <a className="btn btn-ghost btn-small" href="#rankings">
                  {t("useRankingsNow", lang)}
                </a>
              </div>
            </div>
          )}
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
          <JudgePanel
            lang={lang}
            catalog={board.judge_catalog ?? []}
            wireModel={board.judge.wire_model}
            label={board.judge.label || board.judge.name}
            prompt={board.judge_prompt ?? ""}
            promptCustom={Boolean(board.judge_prompt_custom)}
            includePreferences={board.include_preferences !== false}
            preferences={board.preferences ?? []}
            onSaved={(saved) => {
              setBoard((current) =>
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
          <p>
            {t("agreementRule", lang).replace("{threshold}", String(Math.round(board.agreement_threshold * 100)) + "%")}
          </p>
          <p id="rankings">{t("showingRanked", lang).replace("{count}", String(board.top_count))}</p>
          {board.top_count === 0 && board.race_job?.status !== "running" && (
            <p className="muted">{t("emptyScorecards", lang)}</p>
          )}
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
          <h2>{t("bestByScenario", lang)}</h2>
          {(board.by_scenario ?? []).length === 0 ? (
            <p className="muted">{t("emptyScenarioBest", lang)}</p>
          ) : (
            <div className="table-wrap">
              <table className="data-table">
                <thead>
                  <tr>
                    <th>{t("scenario", lang)}</th>
                    <th>{t("modelDetail", lang)}</th>
                    <th>{t("colComposite", lang)}</th>
                    <th>{t("colLatency", lang)}</th>
                  </tr>
                </thead>
                <tbody>
                  {(board.by_scenario ?? []).map((row) => (
                    <tr key={row.scenario_id}>
                      <td>{row.scenario_id}</td>
                      <td className="model-tag">{row.model}</td>
                      <td>{showValue(row.composite)}</td>
                      <td>{showValue(row.latency_ms)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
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
