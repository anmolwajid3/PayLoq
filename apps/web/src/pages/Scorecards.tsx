import { useEffect, useState } from "react";
import * as api from "../api";
import type { ScorecardBoard, ScorecardModel } from "../api";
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

export function ScorecardsPage() {
  const { lang } = useAuth();
  const [board, setBoard] = useState<ScorecardBoard | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let cancelled = false;
    api
      .getScorecards()
      .then((payload) => {
        if (!cancelled) {
          setBoard(payload);
          setError(null);
        }
      })
      .catch((err: unknown) => {
        if (!cancelled) setError(err instanceof Error ? err.message : "Error");
      });
    return () => {
      cancelled = true;
    };
  }, []);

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
