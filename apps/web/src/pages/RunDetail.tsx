import { Fragment, useEffect, useState } from "react";
import { Link, useParams } from "react-router-dom";
import * as api from "../api";
import type { ModelComparison, Run } from "../api";
import { useAuth } from "../auth";
import { ArtifactViewer } from "../components/ArtifactViewer";
import { BalanceHistoryChart, ProjectionChart } from "../components/CashChart";
import { ChatDemo } from "../components/ChatDemo";
import { MachineDetails } from "../components/MachineDetails";
import { SoftWarnings, ValidationPanel } from "../components/SoftWarnings";
import { changeLabel, formatChangeValue } from "../lib/runChanges";
import { fmtEur } from "../lib/format";
import { formatTokens } from "../lib/scoreFormat";
import { resolveFieldSummary } from "../lib/fieldSummary";
import { formatLlmLabel } from "../lib/llmLabel";
import { fiBandLabel, fieldSourceLabel, isJudgeOff, sourceLabel } from "../lib/runSource";
import { t, type Lang } from "../i18n";

function normText(s: string | null | undefined): string {
  return (s || "").trim().replace(/\s+/g, " ");
}

function fmtScore(n: number | null | undefined): string {
  if (n == null || Number.isNaN(n)) return "—";
  return n.toFixed(2);
}

const COLUMN_HELP = [
  "helpParam",
  "helpRead",
  "helpMom",
  "helpInterp",
  "helpJudge",
  "helpFi",
  "helpTokens",
  "helpMemory",
  "helpComposite",
] as const;

/** Plain explanation of the comparison columns, folded away by default. */
function ColumnHelp({ lang }: { lang: Lang }) {
  return (
    <details className="column-help">
      <summary>{t("columnsExplained", lang)}</summary>
      <ul>
        {COLUMN_HELP.map((key) => (
          <li key={key}>{t(key, lang)}</li>
        ))}
      </ul>
    </details>
  );
}

function textsOrigin(
  texts: NonNullable<NonNullable<Run["pack_summary"]>["descriptive_texts"]>,
  lang: "fi" | "en",
): string {
  const model = texts.written_by ?? "—";
  if (texts.source === "model") return t("textsByModel", lang).replace("{model}", model);
  if (texts.source === "mixed")
    return t("textsMixed", lang)
      .replace("{model}", model)
      .replace("{n}", String(texts.replaced));
  if (texts.source === "saved") return t("textsSaved", lang);
  return texts.reason ? t("textsModelFailed", lang) : t("textsBuiltIn", lang);
}

export function RunDetailPage() {
  const { id = "" } = useParams();
  const { lang } = useAuth();
  const [run, setRun] = useState<Run | null>(null);
  const [jsonText, setJsonText] = useState<string | null>(null);
  const [jsonName, setJsonName] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [pdfBusy, setPdfBusy] = useState(false);
  const [chatWide, setChatWide] = useState(false);
  const [expandedAnswer, setExpandedAnswer] = useState<string | null>(null);

  useEffect(() => {
    const runId = Number(id);
    if (!runId) return;
    let cancelled = false;
    let timer: ReturnType<typeof setTimeout> | undefined;

    async function poll() {
      try {
        const next = await api.getRun(runId);
        if (cancelled) return;
        setRun(next);
        setError(null);
        const inFlight =
          next.status === "running" ||
          next.status === "pending" ||
          (next.progress != null && !next.progress.done);
        if (inFlight) {
          timer = setTimeout(poll, 1500);
        }
      } catch (e) {
        if (!cancelled) {
          setError(e instanceof Error ? e.message : "Error");
          timer = setTimeout(poll, 3000);
        }
      }
    }

    void poll();
    return () => {
      cancelled = true;
      if (timer) clearTimeout(timer);
    };
  }, [id]);

  async function viewJson(filename: string) {
    if (!run) return;
    try {
      const text = await api.fetchArtifactText(run.id, filename);
      setJsonName(filename);
      setJsonText(text);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Error");
    }
  }

  async function handleExportPdf() {
    if (!run || run.status !== "ok") return;
    setPdfBusy(true);
    setError(null);
    try {
      const { exportRunPdf } = await import("../lib/exportRunPdf");
      await exportRunPdf(run, lang);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Error");
    } finally {
      setPdfBusy(false);
    }
  }

  if (!run && !error) return <p className="muted">{t("loading", lang)}</p>;

  const summary = run?.pack_summary;
  const soft = summary?.nl_soft_warnings || [];
  const params = summary?.parameters;

  const fromText = normText(run?.from_text);
  const descFi = normText(summary?.description?.fi);
  const descEn = normText(summary?.description?.en);
  // Deduplicate Input text vs Description when from_text mirrors description.
  const fromTextDupesDescription =
    Boolean(fromText) && (fromText === descFi || fromText === descEn);
  const showFromText = Boolean(fromText) && !fromTextDupesDescription;
  const showDescription = Boolean(descFi || descEn);

  // Ready-made presets are built by code from stored parameters; no model is called.
  const judgeOff = isJudgeOff(run?.comparison?.judge_skipped);
  const llmLabel =
    run && run.source !== "preset" ? formatLlmLabel(run.llm_adapter, run.llm_model) : "";

  return (
    <div
      className={
        run?.status === "ok" ? `run-layout${chatWide ? " run-layout-chat-wide" : ""}` : undefined
      }
    >
      <div className="run-main">
        <p>
          <Link to="/runs">← {t("back", lang)}</Link>
        </p>
        {error && <div className="error-banner">{error}</div>}
        {run && (
          <>
            <div className="section-head">
              <div>
                <h1>Run #{run.id}</h1>
                <p>
                  {sourceLabel(run.source, lang)}
                  {llmLabel
                    ? ` · LLM: ${llmLabel}`
                    : ` · ${t(run.source === "preset" ? "noModelNeeded" : "noModelUsed", lang)}`}
                  {run.llm_fallback_note ? ` (${run.llm_fallback_note})` : ""}
                </p>
              </div>
              {run.status === "ok" && (
                <button
                  className="btn btn-primary"
                  type="button"
                  disabled={pdfBusy}
                  onClick={handleExportPdf}
                >
                  {pdfBusy ? t("exportPdfBusy", lang) : t("exportPdf", lang)}
                </button>
              )}
            </div>

            <div className="meta-row">
              <div>
                {t("status", lang)}:{" "}
                <strong
                  className={
                    run.status === "ok"
                      ? "status-ok"
                      : run.status === "running" || run.status === "pending"
                        ? "status-running"
                        : "status-err"
                  }
                >
                  {run.status}
                </strong>
              </div>
              <div>
                {t("validation", lang)}:{" "}
                {run.validation_ok == null ? (
                  <strong className="status-running">—</strong>
                ) : run.intended_failure ? (
                  <strong className="status-intended">{t("failsAsIntended", lang)}</strong>
                ) : (
                  <strong className={run.validation_ok ? "status-ok" : "status-err"}>
                    {run.validation_ok ? t("ok", lang) : t("failed", lang)}
                  </strong>
                )}
              </div>
              {summary?.last_cash != null && (
                <div>
                  {t("lastCash", lang)}:{" "}
                  <strong>{fmtEur(summary.last_cash, lang)}</strong>
                </div>
              )}
              {summary?.open_invoices != null && (
                <div>
                  {t("openInvoices", lang)}: <strong>{summary.open_invoices}</strong>
                </div>
              )}
            </div>

            {(run.status === "running" || run.status === "pending") && (
              <div className="progress-panel" role="status" aria-live="polite">
                <div className="progress-head">
                  <strong>{t("runInProgress", lang)}</strong>
                  <span className="progress-pct">
                    {Math.max(0, Math.min(100, run.progress?.percent ?? 0))}%
                  </span>
                </div>
                <div
                  className="progress-track"
                  aria-valuemin={0}
                  aria-valuemax={100}
                  aria-valuenow={run.progress?.percent ?? 0}
                  role="progressbar"
                >
                  <div
                    className="progress-fill"
                    style={{
                      width: `${Math.max(2, Math.min(100, run.progress?.percent ?? 2))}%`,
                    }}
                  />
                </div>
                <p className="progress-label muted">
                  {lang === "fi"
                    ? run.progress?.label_fi || t("runWorking", lang)
                    : run.progress?.label_en || t("runWorking", lang)}
                </p>
              </div>
            )}

            {run.error_message && <div className="error-banner">{run.error_message}</div>}
            {run.intended_failure && (
              <div className="soft-banner soft-banner-info" role="status">
                <strong>{t("failsAsIntended", lang)}</strong>
                <p>{run.intended_failure[lang] || run.intended_failure.en}</p>
              </div>
            )}

            {run.llm_fallback_note && (
              <div className="soft-banner soft-banner-info" role="status">
                <strong>{t("llmFallback", lang)}</strong>
                <span>{run.llm_fallback_note}</span>
              </div>
            )}

            {soft.length > 0 && <SoftWarnings warnings={soft} lang={lang} />}

            {run.comparison?.models && run.comparison.models.length > 0 && (
              <div className="panel">
                <h3>{t("comparison", lang)}</h3>
                <p className="muted">
                  {run.source !== "preset" && (
                    <>
                      {t("packModel", lang)}:{" "}
                      <code>{run.comparison.pack_model || run.llm_model}</code>
                    </>
                  )}
                  {run.comparison.recommended_model && (
                    <>
                      {run.source !== "preset" ? " · " : ""}
                      {t("recommended", lang)}:{" "}
                      <strong className="badge-recommended">
                        {run.comparison.recommended_model}
                      </strong>
                    </>
                  )}
                </p>
                <p className="muted">
                  {t("judgeModel", lang)}:{" "}
                  <code>
                    {run.comparison.judge_name || run.comparison.judge_model || "—"}
                  </code>
                  {judgeOff
                    ? ` – ${t("judgeNotUsed", lang)}`
                    : run.comparison.judge_skipped
                      ? ` (${run.comparison.judge_skipped})`
                      : ""}
                  {!judgeOff &&
                  run.comparison.side_by_side?.status !== "failed" &&
                  typeof run.comparison.failed_judge_count === "number"
                    ? ` · ${t("failedJudges", lang)}: ${run.comparison.failed_judge_count}`
                    : ""}
                </p>
                <SideBySidePanel comparison={run.comparison} lang={lang} />
                <p className="muted">{t("judgePanelHint", lang)}</p>
                {!judgeOff &&
                  run.comparison.side_by_side?.status === "ok" &&
                  run.comparison.judge_dashboard &&
                  run.comparison.judge_dashboard.length > 0 && (
                    <div className="table-wrap" style={{ marginBottom: "1rem" }}>
                      <h4>{t("judgeDashboard", lang)}</h4>
                      <table className="data-table compact">
                        <thead>
                          <tr>
                            <th>{t("judgeModel", lang)}</th>
                            <th className="num">{t("judgeMean", lang)}</th>
                            <th className="num">n</th>
                          </tr>
                        </thead>
                        <tbody>
                          {run.comparison.judge_dashboard.map((j) => (
                            <tr key={j.judge_model}>
                              <td>
                                <code>{j.judge_model}</code>
                                {j.is_primary ? (
                                  <span className="pill-recommended">
                                    {t("judgePrimary", lang)}
                                  </span>
                                ) : null}
                              </td>
                              <td className="num">{fmtScore(j.mean_score)}</td>
                              <td className="num">{j.n_scored ?? "—"}</td>
                            </tr>
                          ))}
                        </tbody>
                      </table>
                    </div>
                  )}
                <div className="table-wrap">
                  <table className="data-table compact">
                    <thead>
                      <tr>
                        <th>{t("ollamaModel", lang)}</th>
                        <th className="num">{t("colRank", lang)}</th>
                        <th className="num" title={t("helpParam", lang)}>
                          {t("colParam", lang)}
                        </th>
                        <th className="num" title={t("helpRead", lang)}>
                          {t("colRead", lang)}
                        </th>
                        <th className="num" title={t("helpMom", lang)}>
                          {t("colMom", lang)}
                        </th>
                        <th className="num" title={t("helpInterp", lang)}>
                          {t("colInterp", lang)}
                        </th>
                        <th className="num" title={t("helpJudge", lang)}>
                          {t("colJudgeMean", lang)}
                        </th>
                        {(run.comparison.judge_models || []).map((j) => (
                          <th key={j} className="num">
                            {j}
                          </th>
                        ))}
                        <th>{t("colFi", lang)}</th>
                        <th className="num">{t("colLatency", lang)}</th>
                        <th className="num" title={t("helpTokens", lang)}>
                          {t("colTokens", lang)}
                        </th>
                        <th className="num" title={t("helpMemory", lang)}>
                          {t("colMemory", lang)}
                        </th>
                        <th />
                      </tr>
                    </thead>
                    <tbody>
                      {run.comparison.models.map((row) => {
                        const isRec = row.model === run.comparison?.recommended_model;
                        const open = expandedAnswer === row.model;
                        const judgeCols = run.comparison?.judge_models || [];
                        const panelByTag = Object.fromEntries(
                          (row.judge_panel || []).map((c) => [c.judge_model, c]),
                        );
                        const colSpan = 11 + judgeCols.length;
                        const slotLabel = lang === "fi" ? row.slot_label_fi : row.slot_label_en;
                        const failureText =
                          lang === "fi" ? row.failure_reason_fi : row.failure_reason_en;
                        return (
                          <Fragment key={row.model}>
                            <tr className={isRec ? "row-recommended" : undefined}>
                              <td>
                                <code>{row.model}</code>
                                {isRec && (
                                  <span className="pill-recommended">{t("recommended", lang)}</span>
                                )}
                                {row.timeout && (
                                  <span className="pill-timeout">{t("timeoutMarked", lang)}</span>
                                )}
                                {slotLabel && <div className="muted small">{slotLabel}</div>}
                                {failureText && (
                                  <div className="compare-failure small">{failureText}</div>
                                )}
                              </td>
                              <td className="num">{row.side_by_side_rank ?? "—"}</td>
                              <td className="num">
                                {row.parameter_score == null && !row.timeout && row.status !== "failed"
                                  ? t("notScored", lang)
                                  : fmtScore(row.parameter_score)}
                              </td>
                              <td className="num">{fmtScore(row.reading_score)}</td>
                              <td className="num">{fmtScore(row.mom_score)}</td>
                              <td className="num">{fmtScore(row.interpretation_score)}</td>
                              <td className="num">{fmtScore(row.judge_score)}</td>
                              {judgeCols.map((j) => (
                                <td key={j} className="num">
                                  {fmtScore(panelByTag[j]?.score ?? null)}
                                </td>
                              ))}
                              <td>{fiBandLabel(row.fi_band, lang) || fmtScore(row.fi_quality_score)}</td>
                              <td className="num">
                                {row.latency_ms != null
                                  ? `${Math.round(row.latency_ms)} ms`
                                  : "—"}
                              </td>
                              <td className="num">
                                {row.tokens_total != null
                                  ? formatTokens(row.tokens_total, lang)
                                  : "—"}
                              </td>
                              <td className="num">
                                {row.resource_use?.memory_gb != null
                                  ? `${row.resource_use.memory_gb} GB`
                                  : "—"}
                              </td>
                              <td>
                                <button
                                  type="button"
                                  className="btn btn-ghost btn-small"
                                  onClick={() =>
                                    setExpandedAnswer(open ? null : row.model)
                                  }
                                >
                                  {open ? t("hideAnswer", lang) : t("showAnswer", lang)}
                                </button>
                              </td>
                            </tr>
                            {open && (
                              <tr>
                                <td colSpan={colSpan}>
                                  <pre className="compare-answer">
                                    {row.interpretation_answer || "—"}
                                  </pre>
                                  {row.score_rationale ? (
                                    <p className="muted">
                                      <strong>{t("scoreRationale", lang)}:</strong>{" "}
                                      {row.score_rationale}
                                    </p>
                                  ) : null}
                                  {(row.judge_panel || []).length > 0 ? (
                                    <div className="muted">
                                      <strong>{t("judgePanel", lang)}:</strong>
                                      <ul>
                                        {(row.judge_panel || []).map((c) => (
                                          <li key={c.judge_model}>
                                            <code>{c.judge_model}</code>:{" "}
                                            {fmtScore(c.score)}
                                            {c.notes ? ` — ${c.notes}` : ""}
                                          </li>
                                        ))}
                                      </ul>
                                    </div>
                                  ) : row.judge_notes ? (
                                    <p className="muted">
                                      <strong>{t("judgeNotes", lang)}:</strong>{" "}
                                      {row.judge_notes}
                                    </p>
                                  ) : null}
                                  {row.notes ? (
                                    <p className="muted">{row.notes}</p>
                                  ) : null}
                                </td>
                              </tr>
                            )}
                          </Fragment>
                        );
                      })}
                    </tbody>
                  </table>
                </div>
                <ColumnHelp lang={lang} />
                <MachineDetails machine={run.comparison.hardware} lang={lang} />
              </div>
            )}

            {showFromText && (
              <div className="panel">
                <h3>{t("fromTextLabel", lang)}</h3>
                <p className="quote-text">{run.from_text}</p>
              </div>
            )}

            {summary?.changes && summary.changes.length > 0 && (
              <div className="panel">
                <h3>{t("changesBeforeGenerating", lang)}</h3>
                <div className="table-wrap">
                  <table className="data-table compact changes-table">
                    <thead>
                      <tr>
                        <th>{t("changeField", lang)}</th>
                        <th>{t("changeFrom", lang)}</th>
                        <th>{t("changeTo", lang)}</th>
                      </tr>
                    </thead>
                    <tbody>
                      {summary.changes.map((c) => (
                        <tr key={c.path}>
                          <td>{changeLabel(c, lang)}</td>
                          <td className="muted">{formatChangeValue(c, c.from, lang)}</td>
                          <td>{formatChangeValue(c, c.to, lang)}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </div>
            )}

            {(params || (summary?.field_summary && summary.field_summary.length > 0)) && (
              <div className="panel">
                <h3>{t("extractedParams", lang)}</h3>
                <div className="summary-cards">
                  {resolveFieldSummary(summary, lang).map((row) => (
                    <div className="summary-card" key={row.input_name}>
                      <div className="summary-label">{row.label}</div>
                      <div className="summary-value">
                        {row.display}
                        {row.source != null && row.source !== "" && (
                          <span className="summary-hint">
                            {" "}
                            · {fieldSourceLabel(row.source, lang, run?.source)}
                          </span>
                        )}
                      </div>
                    </div>
                  ))}
                </div>
                {params?.notes != null && String(params.notes) && (
                  <p className="muted pack-note">
                    <strong>{t("paramNotes", lang)}:</strong> {String(params.notes)}
                  </p>
                )}
              </div>
            )}

            {showDescription &&
              (() => {
                const fi = descFi;
                const en = descEn;
                const identical = Boolean(fi && en && fi === en);
                const scenarioLang = String(summary?.language || "").toLowerCase();
                const primaryLabel =
                  scenarioLang === "en" || scenarioLang === "fi"
                    ? scenarioLang.toUpperCase()
                    : lang === "en"
                      ? "EN"
                      : "FI";
                // When from_text equalled description, still show once under Description.
                const heading = fromTextDupesDescription
                  ? t("description", lang)
                  : t("description", lang);

                if (identical || (!fi && en) || (fi && !en)) {
                  return (
                    <div className="panel">
                      <h3>{heading}</h3>
                      <div className="bilingual-block bilingual-block-single">
                        <div>
                          <span className="lang-chip">{primaryLabel}</span>
                          <p>{fi || en}</p>
                        </div>
                      </div>
                    </div>
                  );
                }

                return (
                  <div className="panel">
                    <h3>{heading}</h3>
                    <div className="bilingual-block">
                      <div>
                        <span className="lang-chip">FI</span>
                        <p>{fi}</p>
                      </div>
                      <div>
                        <span className="lang-chip">EN</span>
                        <p>{en}</p>
                      </div>
                    </div>
                  </div>
                );
              })()}

            {summary?.leaves_out_heading && (
              <div className="panel">
                <h3>{summary.leaves_out_heading}</h3>
                <ul>
                  {(summary.what_this_forecast_leaves_out || []).map((line) => (
                    <li key={line}>{line}</li>
                  ))}
                </ul>
              </div>
            )}

            {summary?.overdue_sales && (
              <div className="panel">
                <h3>{summary.overdue_sales.label || t("overdueSales", lang)}</h3>
                <p>
                  {summary.overdue_sales.amount_eur.toLocaleString(lang === "fi" ? "fi-FI" : "en-IE", {
                    minimumFractionDigits: 2,
                    maximumFractionDigits: 2,
                  })}{" "}
                  EUR
                  <span className="summary-hint"> · {summary.overdue_sales.source}</span>
                </p>
              </div>
            )}

            {summary?.assumed_values && (
              <div className="panel">
                <h3>{t("assumedValues", lang)}</h3>
                {summary.assumed_values.length === 0 ? (
                  <p className="muted">{t("noIssues", lang)}</p>
                ) : (
                  <ul>
                    {summary.assumed_values.map((row) => (
                      <li key={row.field}>
                        <code>{row.field}</code>: {String(row.value)} · {fieldSourceLabel(row.source, lang, run?.source)}
                      </li>
                    ))}
                  </ul>
                )}
              </div>
            )}

            {summary?.descriptive_texts && (
              <div className="panel">
                <h3>{t("textsTitle", lang)}</h3>
                <p>{textsOrigin(summary.descriptive_texts, lang)}</p>
              </div>
            )}

            {summary?.reference_only && summary.reference_only.length > 0 && (
              <div className="panel">
                <h3>{t("referenceOnly", lang)}</h3>
                <ul>
                  {summary.reference_only.map((row) => (
                    <li key={row.field}>
                      {row.label}: {String(row.value)}
                    </li>
                  ))}
                </ul>
              </div>
            )}

            {summary?.balance_history && summary.balance_history.length > 0 && (
              <div className="panel">
                <h3>{t("cashHistory", lang)}</h3>
                <BalanceHistoryChart data={summary.balance_history} lang={lang} />
              </div>
            )}

            {summary?.projection && summary.projection.length > 0 && (
              <div className="panel">
                <h3>{t("cashProjection", lang)}</h3>
                <ProjectionChart data={summary.projection} lang={lang} />
              </div>
            )}

            {run.validation_json && (
              <ValidationPanel
                issues={run.validation_json.issues}
                checklist={run.validation_json.checklist}
                lang={lang}
              />
            )}

            <div className="panel">
              <h3>{t("artifacts", lang)}</h3>
              <div className="artifact-list">
                {run.artifacts.map((name) => (
                  <div key={name} className="artifact-row">
                    {name.endsWith(".json") && (
                      <button className="btn btn-primary" type="button" onClick={() => viewJson(name)}>
                        {t("viewPack", lang)}: {name}
                      </button>
                    )}
                    <button
                      className="btn btn-ghost"
                      type="button"
                      onClick={() => api.downloadArtifact(run.id, name)}
                    >
                      {t("download", lang)} {name}
                    </button>
                  </div>
                ))}
              </div>
              {jsonText && jsonName && (
                <div className="artifact-viewer-slot">
                  <ArtifactViewer
                    filename={jsonName}
                    text={jsonText}
                    lang={lang}
                    onClose={() => {
                      setJsonText(null);
                      setJsonName(null);
                    }}
                  />
                </div>
              )}
            </div>
          </>
        )}
      </div>

      {run && run.status === "ok" && (
        <ChatDemo
          runId={run.id}
          lang={lang}
          recommendedModel={
            run.chat_recommended_model ?? run.comparison?.recommended_model ?? null
          }
          defaultModel={run.chat_default_model ?? null}
          wide={chatWide}
          onToggleWide={() => setChatWide((w) => !w)}
        />
      )}
    </div>
  );
}

function SideBySidePanel({
  comparison,
  lang,
}: {
  comparison: ModelComparison;
  lang: "fi" | "en";
}) {
  const result = comparison.side_by_side;
  if (!result) return null;
  if (result.status !== "ok") {
    return (
      <p className="muted">
        <strong>{t("sideBySideSkipped", lang)}</strong>
        {result.status === "failed"
          ? ` — ${(lang === "fi" ? result.reason_fi : result.reason_en) || t("sideBySideFailed", lang)}`
          : ""}
        {result.status === "skipped" && result.reason ? ` — ${result.reason}` : ""}
      </p>
    );
  }
  const rows = new Map(comparison.models.map((row) => [row.model, row]));
  return (
    <div className="side-by-side">
      <h4>{t("sideBySideTitle", lang)}</h4>
      <p className="muted">{t("sideBySideHint", lang)}</p>
      <ol>
        {result.ranking.map((model) => {
          const row = rows.get(model);
          const slot = lang === "fi" ? row?.slot_label_fi : row?.slot_label_en;
          return (
            <li key={model}>
              <code>{model}</code>
              {slot ? <span className="muted"> · {slot}</span> : null}
              {row?.judge_score != null ? (
                <span className="muted">
                  {" "}
                  · {t("colJudgeMean", lang)} {fmtScore(row.judge_score)}
                </span>
              ) : null}
            </li>
          );
        })}
      </ol>
      {result.reason ? <p>{result.reason}</p> : null}
    </div>
  );
}
