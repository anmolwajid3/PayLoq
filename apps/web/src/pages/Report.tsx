import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import * as api from "../api";
import type { Report } from "../api";
import { useAuth } from "../auth";
import { StudySteps } from "../components/StudySteps";
import { MachineDetails } from "../components/MachineDetails";
import { t } from "../i18n";
import { exportReportPdf } from "../lib/exportReportPdf";
import {
  euros,
  finishedAt,
  findingLines,
  notRankedColumns,
  notRankedRows,
  rankedModels,
  sampleName,
  score,
  scenarioName,
  seconds,
  modelCells,
  modelColumns,
  referenceCells,
  spotCheckLines,
} from "../lib/reportText";

function downloadJson(report: Report) {
  const blob = new Blob([JSON.stringify(report, null, 2)], { type: "application/json" });
  const url = URL.createObjectURL(blob);
  const link = document.createElement("a");
  link.href = url;
  link.download = `liquidity-lab-report-${(report.finished_at || "empty").slice(0, 10)}.json`;
  link.click();
  URL.revokeObjectURL(url);
}

export function ReportPage() {
  const { lang } = useAuth();
  const [report, setReport] = useState<Report | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let cancelled = false;
    api
      .getReport()
      .then((data) => {
        if (!cancelled) setReport(data);
      })
      .catch((err: unknown) => {
        if (!cancelled) setError(err instanceof Error ? err.message : "Error");
      });
    return () => {
      cancelled = true;
    };
  }, []);

  if (error) return <div className="error-banner">{error}</div>;
  if (!report) return <p className="muted">…</p>;
  const columns = modelColumns(lang);
  const f = report.findings;
  const best = report.models.find((m) => m.model === f.best_overall);
  const finished = report.finished_at ? finishedAt(report.finished_at, lang) : null;
  const notRanked = notRankedRows(report, lang);
  const chartRows = [
    ...report.models
      .filter((m) => m.finished)
      .map((m) => ({ name: m.model, value: m.overall, reference: false })),
    ...(report.reference?.available
      ? [{ name: report.reference.model || "—", value: report.reference.overall, reference: true }]
      : []),
  ];
  const spot = report.spot_checks;
  const pct = (v: number | null) => (v == null ? "—" : `${Math.round(v * 100)} %`);

  return (
    <div className="dash">
      <StudySteps lang={lang} />
      <header className="dash-head">
        <div>
          <h1>{lang === "fi" ? report.title_fi : report.title_en}</h1>
          <p className="dash-sub">{t("reportSub", lang)}</p>
          <p className="disclaimer-pill report-disclaimer">
            {lang === "fi" ? report.disclaimer_fi : report.disclaimer_en}
          </p>
        </div>
        <div className="dash-actions">
          <button type="button" className="btn btn-primary" onClick={() => exportReportPdf(report, lang)}>
            {t("reportPdf", lang)}
          </button>
          <button type="button" className="btn btn-ghost" onClick={() => downloadJson(report)}>
            {t("reportJson", lang)}
          </button>
        </div>
      </header>
      {finished && (
        <div className="chips">
          <span className="tag">
            {t("reportFinishedShort", lang)}: <b>{finished}</b>
          </span>
          {report.scenarios?.length ? (
            <span className="tag">
              <b>{report.scenarios.length}</b> {t("reportScenarios", lang)}
            </span>
          ) : null}
          {report.seeds?.length ? (
            <span className="tag">
              <b>{report.seeds.length}</b> {t("reportDatasets", lang)}
            </span>
          ) : null}
          {report.judge_used && report.judge && (
            <span className="tag">
              {t("colJudge", lang)}: <b>{report.judge}</b>
            </span>
          )}
        </div>
      )}
      {!report.has_results ? (
        <div className="card empty-state">
          <strong>{t("benchReportEmpty", lang)}</strong>
          <Link to="/scorecards">{t("scorecards", lang)}</Link>
        </div>
      ) : (
        <>
          <div className="stat-grid">
            {best && (
              <div className="stat-card is-gold">
                <span className="stat-label">{t("statWinner", lang)}</span>
                <span className="stat-value is-name">{best.model}</span>
                <span className="stat-hint">
                  {score(best.overall)} {t("overallShort", lang)}
                </span>
              </div>
            )}
            {f.best_interpretation && (
              <div className="stat-card is-ok">
                <span className="stat-label">{t("reportInterpretation", lang)}</span>
                <span className="stat-value is-name">{f.best_interpretation.model}</span>
                <span className="stat-hint">{score(f.best_interpretation.value)}</span>
              </div>
            )}
            {f.fastest && (
              <div className="stat-card is-info">
                <span className="stat-label">{t("statFastest", lang)}</span>
                <span className="stat-value is-name">{f.fastest.model}</span>
                <span className="stat-hint">
                  {t("statPerAnswer", lang).replace("{s}", seconds(f.fastest.value))}
                </span>
              </div>
            )}
            {f.best_value && (
              <div className="stat-card">
                <span className="stat-label">{t("statValue", lang)}</span>
                <span className="stat-value is-name">{f.best_value.model}</span>
                <span className="stat-hint">
                  {t("statPerPoint", lang).replace("{eur}", euros(f.best_value.value, lang))}
                </span>
              </div>
            )}
          </div>
          <div className="dash-grid">
            <div className="dash-main">
              <section className="card">
                <h2>{t("reportFindings", lang)}</h2>
                <ul className="plain-list">
                  {findingLines(report, lang).map((line) => (
                    <li key={line}>{line}</li>
                  ))}
                </ul>
              </section>
              {chartRows.length > 0 && (
                <section className="card">
                  <h2>{t("reportChartTitle", lang)}</h2>
                  <div className="hbar-chart">
                    {chartRows.map((row) => (
                      <div
                        key={row.name}
                        className={row.reference ? "hbar-row is-reference" : "hbar-row"}
                      >
                        <span className="hbar-name" title={row.name}>
                          {row.name}
                        </span>
                        <div className={row.name === f.best_overall ? "bar bar-gold" : "bar"}>
                          <span
                            style={{
                              width: `${Math.max(0, Math.min(1, row.value ?? 0)) * 100}%`,
                            }}
                          />
                        </div>
                        <b>{score(row.value)}</b>
                      </div>
                    ))}
                  </div>
                  {report.reference?.available && (
                    <p className="field-hint">{t("reportRefLegend", lang)}</p>
                  )}
                </section>
              )}
              <section className="card table-card">
                <h2>{t("reportModels", lang)}</h2>
                <div className="table-wrap">
                  <table className="data-table compact">
                    <thead>
                      <tr>
                        {columns.map((column, index) => (
                          <th key={column} className={index > 2 ? "num" : undefined}>
                            {column}
                          </th>
                        ))}
                      </tr>
                    </thead>
                    <tbody>
                      {rankedModels(report).map((model) => (
                        <tr key={model.model}>
                          {modelCells(model, lang).map((cell, index) => (
                            <td key={columns[index]} className={index > 2 ? "num" : undefined}>
                              {index === 3 ? <strong>{cell}</strong> : cell}
                            </td>
                          ))}
                        </tr>
                      ))}
                      {report.reference && (
                        <tr className="reference-row">
                          {referenceCells(report.reference, lang).map((cell, index) => (
                            <td key={columns[index]} className={index > 2 ? "num" : undefined}>
                              {cell}
                            </td>
                          ))}
                        </tr>
                      )}
                    </tbody>
                  </table>
                </div>
                {report.reference && <p className="field-hint">{t("reportRefNote", lang)}</p>}
              </section>
              {notRanked.length > 0 && (
                <section className="card table-card">
                  <h2>{t("reportNotRanked", lang)}</h2>
                  <p className="card-hint">{t("reportNotRankedHint", lang)}</p>
                  <div className="table-wrap">
                    <table className="data-table compact">
                      <thead>
                        <tr>
                          {notRankedColumns(lang).map((column) => (
                            <th key={column}>{column}</th>
                          ))}
                        </tr>
                      </thead>
                      <tbody>
                        {notRanked.map((cells) => (
                          <tr key={cells[0]}>
                            {cells.map((cell, index) => (
                              <td
                                key={index}
                                style={index === 3 ? { whiteSpace: "normal", minWidth: "22rem" } : undefined}
                              >
                                {cell}
                              </td>
                            ))}
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                </section>
              )}
              {report.by_scenario.length > 0 && (
                <section className="card">
                  <h2>{t("reportByScenario", lang)}</h2>
                  <div className="tile-grid">
                    {report.by_scenario.map((row) => (
                      <div className="tile" key={row.scenario_id}>
                        <span className="tile-label">{scenarioName(row.scenario_id)}</span>
                        <span className="tile-value">{row.model}</span>
                        <div className="bar">
                          <span
                            style={{
                              width: `${Math.max(0, Math.min(1, row.composite ?? 0)) * 100}%`,
                            }}
                          />
                        </div>
                        <div className="tile-foot">
                          <span>
                            {score(row.composite)} {t("overallShort", lang)}
                          </span>
                        </div>
                      </div>
                    ))}
                  </div>
                </section>
              )}
              {report.judge_notes.length > 0 && (
                <section className="card">
                  <h2>{t("reportJudgeNotes", lang)}</h2>
                  <div className="note-list">
                    {report.judge_notes.map((note) => (
                      <div className="note-item" key={`${note.scenario_id}-${note.seed}`}>
                        <div className="chips">
                          <span className="tag is-gold">{scenarioName(note.scenario_id)}</span>
                          {note.ranking.map((model, i) => (
                            <span className="tag" key={model}>
                              {i + 1}. <b>{model}</b>
                            </span>
                          ))}
                        </div>
                        <p>{note.reason}</p>
                      </div>
                    ))}
                  </div>
                </section>
              )}
              <section className="card">
                <h2>{t("reportMethod", lang)}</h2>
                <ul className="plain-list">
                  {(lang === "fi" ? report.method_fi : report.method_en).map((line) => (
                    <li key={line}>{line}</li>
                  ))}
                </ul>
              </section>
            </div>
            <aside className="dash-side">
              <section className="card card-gold">
                <h2>{t("reportSpotChecks", lang)}</h2>
                <div className="stat-grid" style={{ gridTemplateColumns: "1fr 1fr" }}>
                  <div className="stat-card">
                    <span className="stat-label">{t("reviewDataDone", lang)}</span>
                    <span className="stat-value">{spot.data_reviewed}</span>
                    <span className="stat-hint">
                      {t("reportCredibleShort", lang)} {pct(spot.data_credible_share)}
                    </span>
                  </div>
                  <div className="stat-card">
                    <span className="stat-label">{t("reviewAnswersDone", lang)}</span>
                    <span className="stat-value">{spot.answers_reviewed}</span>
                    <span className="stat-hint">
                      {t("reviewJudgeAgree", lang)} {pct(spot.agreement_with_judge)}
                    </span>
                  </div>
                </div>
                <div className="sr-only">
                  {spotCheckLines(report, lang).map((line) => (
                    <p key={line}>{line}</p>
                  ))}
                </div>
                {spot.data_notes.filter((n) => n.note).length > 0 && (
                  <ul className="plain-list" style={{ marginTop: "0.75rem" }}>
                    {spot.data_notes
                      .filter((n) => n.note)
                      .map((n) => (
                        <li key={n.id}>
                          <span className="muted">{sampleName(n.id, lang)}:</span> {n.note}
                        </li>
                      ))}
                  </ul>
                )}
                <p style={{ marginBottom: 0 }}>
                  <Link className="btn btn-ghost btn-small" to="/spotcheck">
                    {t("spotcheck", lang)} →
                  </Link>
                </p>
              </section>
              {report.hardware && (
                <section className="card">
                  <MachineDetails machine={report.hardware} lang={lang} />
                </section>
              )}
              <section className="card">
                <h2>{t("reportLimitations", lang)}</h2>
                <ul className="plain-list">
                  {(lang === "fi" ? report.limitations_fi : report.limitations_en).map((line) => (
                    <li key={line}>{line}</li>
                  ))}
                </ul>
              </section>
            </aside>
          </div>
        </>
      )}
      {!report.has_results && (
        <div className="two-col">
          <section className="card">
            <h2>{t("reportMethod", lang)}</h2>
            <ul className="plain-list">
              {(lang === "fi" ? report.method_fi : report.method_en).map((line) => (
                <li key={line}>{line}</li>
              ))}
            </ul>
          </section>
          <section className="card">
            <h2>{t("reportLimitations", lang)}</h2>
            <ul className="plain-list">
              {(lang === "fi" ? report.limitations_fi : report.limitations_en).map((line) => (
                <li key={line}>{line}</li>
              ))}
            </ul>
          </section>
        </div>
      )}
    </div>
  );
}
