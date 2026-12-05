import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import * as api from "../api";
import type { Report } from "../api";
import { useAuth } from "../auth";
import { MachineDetails } from "../components/MachineDetails";
import { t } from "../i18n";
import { exportReportPdf } from "../lib/exportReportPdf";
import {
  findingLines,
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
  link.download = `payloq-report-${(report.finished_at || "empty").slice(0, 10)}.json`;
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

  return (
    <section className="panel">
      <h1>{lang === "fi" ? report.title_fi : report.title_en}</h1>
      <p className="report-disclaimer">
        {lang === "fi" ? report.disclaimer_fi : report.disclaimer_en}
      </p>
      <div className="page-intro">
        <p>{t("reportWhat", lang)}</p>
      </div>
      <div className="race-actions">
        <button
          type="button"
          className="btn btn-primary btn-small"
          onClick={() => exportReportPdf(report, lang)}
        >
          {t("reportPdf", lang)}
        </button>
        <button type="button" className="btn btn-ghost btn-small" onClick={() => downloadJson(report)}>
          {t("reportJson", lang)}
        </button>
      </div>
      {report.finished_at && (
        <p className="muted">
          {t("reportFinishedAt", lang)}: {report.finished_at}
          {report.scenarios?.length ? ` · ${report.scenarios.length} ${t("reportScenarios", lang)}` : ""}
          {report.seeds?.length ? ` · ${report.seeds.length} ${t("reportDatasets", lang)}` : ""}
          {report.judge_used && report.judge ? ` · ${t("colJudge", lang)}: ${report.judge}` : ""}
        </p>
      )}
      {!report.has_results ? (
        <p>
          {t("benchReportEmpty", lang)} <Link to="/scorecards">{t("scorecards", lang)}</Link>
        </p>
      ) : (
        <>
          <div className="report-section">
            <h2>{t("reportFindings", lang)}</h2>
            <ul>
              {findingLines(report, lang).map((line) => (
                <li key={line}>{line}</li>
              ))}
            </ul>
          </div>
          <div className="report-section">
            <h2>{t("reportModels", lang)}</h2>
            <div className="table-wrap">
              <table className="data-table compact">
                <thead>
                  <tr>
                    {columns.map((column) => (
                      <th key={column}>{column}</th>
                    ))}
                  </tr>
                </thead>
                <tbody>
                  {report.models.map((model) => (
                    <tr key={model.model}>
                      {modelCells(model, lang).map((cell, index) => (
                        <td key={columns[index]} className={index > 2 ? "num" : undefined}>
                          {cell}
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
          </div>
          {report.by_scenario.length > 0 && (
            <div className="report-section">
              <h2>{t("reportByScenario", lang)}</h2>
              <table className="data-table compact">
                <tbody>
                  {report.by_scenario.map((row) => (
                    <tr key={row.scenario_id}>
                      <td>{row.scenario_id}</td>
                      <td>{row.model}</td>
                      <td className="num">{row.composite == null ? "—" : row.composite.toFixed(2)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
          <div className="report-section">
            <h2>{t("reportSpotChecks", lang)}</h2>
            {spotCheckLines(report, lang).map((line) => (
              <p key={line}>{line}</p>
            ))}
            <Link to="/spotcheck">{t("spotcheck", lang)}</Link>
          </div>
          {report.judge_notes.length > 0 && (
            <div className="report-section">
              <h2>{t("reportJudgeNotes", lang)}</h2>
              <ul>
                {report.judge_notes.map((note) => (
                  <li key={`${note.scenario_id}-${note.seed}`}>
                    <strong>{note.scenario_id}</strong>: {note.ranking.join(" > ")} – {note.reason}
                  </li>
                ))}
              </ul>
            </div>
          )}
          <div className="report-section">
            <MachineDetails machine={report.hardware} lang={lang} />
          </div>
        </>
      )}
      <div className="report-section">
        <h2>{t("reportMethod", lang)}</h2>
        <ul>
          {(lang === "fi" ? report.method_fi : report.method_en).map((line) => (
            <li key={line}>{line}</li>
          ))}
        </ul>
      </div>
      <div className="report-section">
        <h2>{t("reportLimitations", lang)}</h2>
        <ul>
          {(lang === "fi" ? report.limitations_fi : report.limitations_en).map((line) => (
            <li key={line}>{line}</li>
          ))}
        </ul>
      </div>
    </section>
  );
}
