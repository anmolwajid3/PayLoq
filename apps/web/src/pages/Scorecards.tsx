import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import * as api from "../api";
import type { InstalledModels, RaceJob, ReviewSummary, ScorecardBoard, ScorecardModel } from "../api";
import { useAuth } from "../auth";
import { StudySteps } from "../components/StudySteps";
import { JudgePanel } from "../components/JudgePanel";
import { dict, t, type MsgKey } from "../i18n";
import { CostPanel } from "../components/CostPanel";
import { LineupPanel } from "../components/LineupPanel";
import { ModelPicker, type Depth, type Languages } from "../components/ModelPicker";
import { formatEuroSmall, formatLatencyMs, formatScore, formatTokens } from "../lib/scoreFormat";

type Lang = "fi" | "en";
type HumanCheck = { reviewed: number; human_score: number | null };

function seconds(ms: number | null | undefined, lang: Lang): string {
  if (ms == null || Number.isNaN(ms)) return "—";
  return `${(ms / 1000).toLocaleString(lang === "fi" ? "fi-FI" : "en-GB", {
    minimumFractionDigits: 1,
    maximumFractionDigits: 1,
  })} s`;
}

function memoryGb(value: ScorecardModel["resource_use"]): number | null {
  if (value && typeof value === "object" && typeof value.memory_gb === "number") {
    return value.memory_gb;
  }
  return null;
}

function tokens(row: ScorecardModel): number | null {
  if (row.tokens_total != null) return row.tokens_total;
  const value = row.resource_use;
  if (value && typeof value === "object") {
    const n = value.tokens_total ?? value.tokens;
    if (typeof n === "number") return n;
  }
  return null;
}

function pct(value: number | null | undefined): string {
  return value == null ? "—" : `${Math.round(value * 100)} %`;
}

/** Plain notes on how the judge's rating was used (only when something happened). */
function judgeNotes(row: ScorecardModel, lang: Lang): string[] {
  const notes: string[] = [];
  if ((row.judge_cap_count ?? 0) > 0)
    notes.push(t("judgeLowered", lang).replace("{n}", String(row.judge_cap_count)));
  if ((row.failed_judge_count ?? 0) > 0)
    notes.push(t("judgeMissing", lang).replace("{n}", String(row.failed_judge_count)));
  return notes;
}

function humanText(check: HumanCheck | undefined, lang: Lang): string {
  if (!check || !check.reviewed) return t("spotNone", lang);
  return t("spotSome", lang)
    .replace("{n}", String(check.reviewed))
    .replace("{score}", formatScore(check.human_score, lang));
}

function statusText(status: string | null, lang: Lang): string {
  if (!status) return "—";
  const key = `modelStatus_${status}` as MsgKey;
  return key in dict ? t(key, lang) : status.replace(/_/g, " ");
}

function progressText(job: RaceJob | undefined, lang: Lang): string {
  if (!job || job.status === "idle") return t("comparisonIdle", lang);
  const label = lang === "fi" ? job.label_fi : job.label_en;
  return `${label} (${job.percent}%)`;
}

function changedText(toggle: ScorecardBoard["judge_toggle"], lang: Lang): string | null {
  if (!toggle.updated_by || !toggle.updated_at) return null;
  const time = new Date(toggle.updated_at).toLocaleString(lang === "fi" ? "fi-FI" : "en-GB");
  return t("judgeChanged", lang).replace("{name}", toggle.updated_by).replace("{time}", time);
}

const CRITERIA: { key: keyof ScorecardModel; label: MsgKey }[] = [
  { key: "parameter_score", label: "reportParameters" },
  { key: "reading_score", label: "reportReading" },
  { key: "mom_score", label: "colMom" },
  { key: "interpretation_score", label: "reportInterpretation" },
  { key: "judge_score", label: "colJudge" },
];

function Bar({ value, gold }: { value: number | null | undefined; gold?: boolean }) {
  const width = value == null ? 0 : Math.max(0, Math.min(1, value)) * 100;
  return (
    <div className={gold ? "bar bar-gold" : "bar"} aria-hidden="true">
      <span style={{ width: `${width}%` }} />
    </div>
  );
}

function RankCard({
  row,
  place,
  group,
  human,
  lang,
}: {
  row: ScorecardModel;
  place: number;
  group: string | null;
  human: HumanCheck | undefined;
  lang: Lang;
}) {
  const memory = memoryGb(row.resource_use);
  const used = tokens(row);
  const notes = judgeNotes(row, lang);
  return (
    <article className={place === 1 ? "rank-card is-first" : "rank-card"}>
      <div className="rank-badge">{place}</div>
      <div>
        <div className="rank-name">{row.model}</div>
        {group && <div className="muted small">{group}</div>}
      </div>
      <div className="rank-score">
        <strong>{formatScore(row.composite, lang)}</strong>
        <span>{t("overallShort", lang)}</span>
      </div>
      <div className="rank-body">
        <Bar value={row.composite} gold={place === 1} />
        <div className="crit-grid">
          {CRITERIA.map(({ key, label }) => {
            const value = row[key] as number | null;
            return (
              <div className="crit" key={key}>
                <div className="crit-head">
                  <span>{t(label, lang)}</span>
                  <b>{value == null ? t("notScored", lang) : formatScore(value, lang)}</b>
                </div>
                <Bar value={value} />
              </div>
            );
          })}
        </div>
        <div className="chips">
          <span className="tag">
            ⏱ <b>{t("statPerAnswer", lang).replace("{s}", seconds(row.latency_ms, lang))}</b>
          </span>
          {used != null && (
            <span className="tag">{t("tagTokens", lang).replace("{n}", formatTokens(used, lang))}</span>
          )}
          {memory != null && (
            <span className="tag">{t("tagMemory", lang).replace("{gb}", String(memory))}</span>
          )}
          {row.cost?.cost_per_run_eur != null && (
            <span className="tag">
              {t("tagCost", lang).replace("{eur}", formatEuroSmall(row.cost.cost_per_run_eur, lang))}
              {row.cost.paid_licence && ` · ${t("costPaidLicence", lang)}`}
            </span>
          )}
          <span className={human?.reviewed ? "tag is-ok" : "tag"}>
            {t("colHumanCheck", lang)}: {humanText(human, lang)}
          </span>
          {(row.flagged_answer_count ?? 0) > 0 && (
            <span className="tag is-warn">
              {t("flaggedTag", lang).replace("{n}", String(row.flagged_answer_count))}
            </span>
          )}
          {notes.map((note) => (
            <span className="tag is-gold" key={note}>
              {note}
            </span>
          ))}
        </div>
      </div>
    </article>
  );
}

export function ScoreTable({
  rows,
  lang,
  human = {},
}: {
  rows: ScorecardModel[];
  lang: Lang;
  human?: Record<string, HumanCheck>;
}) {
  return (
    <div className="table-wrap">
      <table className="data-table compact">
        <thead>
          <tr>
            <th>{t("modelDetail", lang)}</th>
            <th className="num">{t("reportOverall", lang)}</th>
            <th className="num">{t("reportParameters", lang)}</th>
            <th className="num">{t("reportReading", lang)}</th>
            <th className="num">{t("colMom", lang)}</th>
            <th className="num">{t("reportInterpretation", lang)}</th>
            <th className="num">{t("colJudge", lang)}</th>
            <th className="num">{t("reportLatency", lang)}</th>
            <th className="num">{t("colTokens", lang)}</th>
            <th className="num">{t("colMemory", lang)}</th>
            <th className="num" title={t("costPerRunHint", lang)}>{t("colCostPerRun", lang)}</th>
            <th className="num" title={t("costPerQualityHint", lang)}>{t("colCostPerQuality", lang)}</th>
            <th className="num">{t("colFlagged", lang)}</th>
            <th>{t("colHumanCheck", lang)}</th>
          </tr>
        </thead>
        <tbody>
          {rows.map((row) => {
            const memory = memoryGb(row.resource_use);
            const notes = judgeNotes(row, lang);
            return (
              <tr key={row.model}>
                <td className="model-tag">{row.model}</td>
                <td className="num">
                  <strong>{formatScore(row.composite, lang)}</strong>
                </td>
                <td className="num">{formatScore(row.parameter_score, lang)}</td>
                <td className="num">{formatScore(row.reading_score, lang)}</td>
                <td className="num">{formatScore(row.mom_score, lang)}</td>
                <td className="num">{formatScore(row.interpretation_score, lang)}</td>
                <td className="num" title={notes.join("; ") || undefined}>
                  {formatScore(row.judge_score, lang)}
                  {notes.length > 0 && " *"}
                </td>
                <td className="num">{formatLatencyMs(row.latency_ms, lang)}</td>
                <td className="num">{formatTokens(tokens(row), lang)}</td>
                <td className="num">{memory != null ? `${memory} GB` : "—"}</td>
                <td className="num">
                  {formatEuroSmall(row.cost?.cost_per_run_eur, lang)}
                  {row.cost?.paid_licence && (
                    <span className="muted"> · {t("costPaidLicence", lang)}</span>
                  )}
                </td>
                <td className="num">{formatEuroSmall(row.cost?.cost_per_quality_eur, lang)}</td>
                <td className="num">{String(row.flagged_answer_count ?? 0)}</td>
                <td>{humanText(human[row.model], lang)}</td>
              </tr>
            );
          })}
        </tbody>
      </table>
    </div>
  );
}

export function ScorecardsPage() {
  const { lang } = useAuth();
  const [board, setBoard] = useState<ScorecardBoard | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [chosen, setChosen] = useState<string[]>([]);
  const [depth, setDepth] = useState<Depth>("quick");
  const [languages, setLanguages] = useState<Languages>("scenario");
  const [reference, setReference] = useState(false);
  const [busy, setBusy] = useState(false);
  const [watching, setWatching] = useState(false);
  const [review, setReview] = useState<ReviewSummary | null>(null);
  const [installed, setInstalled] = useState<InstalledModels | null>(null);

  useEffect(() => {
    let cancelled = false;
    // Optional extras: the human spot-check counts and each model's group.
    Promise.resolve(api.getReview?.())
      .then((payload) => {
        if (!cancelled && payload) setReview(payload.summary);
      })
      .catch(() => undefined);
    Promise.resolve(api.getInstalledModels?.())
      .then((payload) => {
        if (!cancelled && payload) setInstalled(payload);
      })
      .catch(() => undefined);
    return () => {
      cancelled = true;
    };
  }, [board?.race_job?.finished_at]);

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
    if (!chosen.length) {
      setError(t("pickAtLeastOne", lang));
      return;
    }
    if (hasResults && !window.confirm(t("replaceComparison", lang))) return;
    setBusy(true);
    setError(null);
    try {
      const job = await api.startRace({
        models: chosen,
        depth,
        languages,
        ...(reference ? { reference: true } : {}),
      });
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

  const job = board?.race_job;
  const running = job?.status === "running";
  const finished = job?.status === "done" || (board?.top_count ?? 0) > 0;
  const top = board?.top ?? [];
  const fastest = top
    .filter((row) => row.latency_ms != null)
    .reduce<ScorecardModel | null>((a, b) => (a == null || b.latency_ms! < a.latency_ms! ? b : a), null);
  const bestValue = top
    .filter((row) => row.cost?.cost_per_quality_eur != null)
    .reduce<ScorecardModel | null>(
      (a, b) =>
        a == null || b.cost!.cost_per_quality_eur! < a.cost!.cost_per_quality_eur! ? b : a,
      null,
    );
  const winner = top[0];
  const humanByModel: Record<string, HumanCheck> = Object.fromEntries(
    (review?.models ?? []).map((m) => [m.model, m]),
  );
  const groupOf = (model: string) => {
    const hit = installed?.models.find((m) => m.model === model);
    return hit ? (lang === "fi" ? hit.group_label_fi : hit.group_label_en) : null;
  };

  return (
    <div className="dash">
      <StudySteps lang={lang} />
      <header className="dash-head">
        <div>
          <h1>{t("stepCompare", lang)}</h1>
          <p className="dash-sub">{t("scoreSub", lang)}</p>
        </div>
        {finished && (
          <div className="dash-actions">
            <Link className="btn btn-primary" to="/report">
              {t("openReport", lang)}
            </Link>
            <Link className="btn btn-ghost" to="/spotcheck">
              {t("reviewSpotcheck", lang)}
            </Link>
          </div>
        )}
      </header>
      {error && <div className="error-banner">{error}</div>}
      {board && (
        <>
          {(board.fingpt.availability === "unverified" || board.fingpt_warning) && (
            <div className="error-banner" role="status">
              <p>
                {lang === "fi"
                  ? board.fingpt_warning_fi || t("fingptUnverified", lang)
                  : board.fingpt_warning || t("fingptUnverified", lang)}
              </p>
            </div>
          )}
          {winner && (
            <div className="stat-grid">
              <div className="stat-card is-gold">
                <span className="stat-label">{t("statWinner", lang)}</span>
                <span className="stat-value is-name">{winner.model}</span>
                <span className="stat-hint">
                  {formatScore(winner.composite, lang)} {t("overallShort", lang)}
                </span>
              </div>
              {fastest && (
                <div className="stat-card is-info">
                  <span className="stat-label">{t("statFastest", lang)}</span>
                  <span className="stat-value is-name">{fastest.model}</span>
                  <span className="stat-hint">
                    {t("statPerAnswer", lang).replace("{s}", seconds(fastest.latency_ms, lang))}
                  </span>
                </div>
              )}
              {bestValue && (
                <div className="stat-card is-ok">
                  <span className="stat-label">{t("statValue", lang)}</span>
                  <span className="stat-value is-name">{bestValue.model}</span>
                  <span className="stat-hint">
                    {t("statPerPoint", lang).replace(
                      "{eur}",
                      formatEuroSmall(bestValue.cost?.cost_per_quality_eur, lang),
                    )}
                  </span>
                </div>
              )}
              <div className="stat-card">
                <span className="stat-label">{t("statHuman", lang)}</span>
                <span className="stat-value">{review?.answers_reviewed ?? 0}</span>
                <span className="stat-hint">
                  {review?.answers_reviewed
                    ? t("statHumanHint", lang)
                        .replace("{n}", String(review.answers_reviewed))
                        .replace("{pct}", pct(review.agreement_with_judge))
                    : t("statHumanNone", lang)}
                </span>
              </div>
            </div>
          )}
          <div className="dash-grid">
            <div className="dash-main">
              <section className="card" id="rankings">
                <h2>
                  {t("rankingTitle", lang)}
                  <span className="muted">
                    {board.recommendation_ready
                      ? t("showingRanked", lang).replace("{count}", String(board.top_count))
                      : ""}
                  </span>
                </h2>
                {board.top_count > 0 ? (
                  <>
                    <p className="card-hint">{t("rankRule", lang)}</p>
                    <div className="rank-list">
                      {top.map((row, index) => (
                        <RankCard
                          key={row.model}
                          row={row}
                          place={index + 1}
                          group={groupOf(row.model)}
                          human={humanByModel[row.model]}
                          lang={lang}
                        />
                      ))}
                    </div>
                  </>
                ) : (
                  <div className="empty-state">
                    <strong>{t("noModelRanked", lang)}</strong>
                    {!running && t("emptyScorecards", lang)}
                  </div>
                )}
              </section>
              {(board.by_scenario ?? []).length > 0 && (
                <section className="card">
                  <h2>{t("bestByScenario", lang)}</h2>
                  <div className="tile-grid">
                    {(board.by_scenario ?? []).map((row) => (
                      <div className="tile" key={row.scenario_id}>
                        <span className="tile-label">{row.scenario_id.replace(/_/g, " ")}</span>
                        <span className="tile-value">{row.model}</span>
                        <Bar value={row.composite} />
                        <div className="tile-foot">
                          <span>
                            {formatScore(row.composite, lang)} {t("overallShort", lang)}
                          </span>
                          <span>{seconds(row.latency_ms, lang)}</span>
                        </div>
                      </div>
                    ))}
                  </div>
                </section>
              )}
              <section className="card">
                <LineupPanel lang={lang} />
              </section>
              {board.top_count > 0 && (
                <section className="card table-card">
                  <h2>{t("allNumbers", lang)}</h2>
                  <p className="card-hint">{t("allNumbersHint", lang)}</p>
                  <ScoreTable rows={top} lang={lang} human={humanByModel} />
                </section>
              )}
              {board.others.length > 0 && (
                <section className="card table-card">
                  <h2>{t("otherModels", lang)}</h2>
                  <div className="table-wrap">
                    <table className="data-table compact">
                      <thead>
                        <tr>
                          <th>{t("modelDetail", lang)}</th>
                          <th className="num">{t("reportOverall", lang)}</th>
                          <th>{t("status", lang)}</th>
                          <th>{t("colExclusion", lang)}</th>
                        </tr>
                      </thead>
                      <tbody>
                        {board.others.map((row) => (
                          <tr key={row.model}>
                            <td className="model-tag">{row.model}</td>
                            <td className="num">{formatScore(row.composite, lang)}</td>
                            <td>{statusText(row.status, lang)}</td>
                            <td style={{ whiteSpace: "normal" }}>{row.exclusion_reason || "—"}</td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                </section>
              )}
            </div>
            <aside className="dash-side">
              <section className="card card-gold">
                <h2>{t("newComparison", lang)}</h2>
                <div className={running ? "run-progress is-running" : "run-progress"}>
                  <div className="run-progress-head">
                    <span>{progressText(job, lang)}</span>
                  </div>
                  {job && job.status !== "idle" && <Bar value={job.percent / 100} gold />}
                  {job?.judge_note && <span className="muted small">{job.judge_note}</span>}
                </div>
                <hr className="side-rule" />
                <ModelPicker
                  lang={lang}
                  disabled={busy || running}
                  selected={chosen}
                  onSelected={setChosen}
                  depth={depth}
                  onDepth={setDepth}
                  languages={languages}
                  onLanguages={setLanguages}
                  reference={reference}
                  onReference={setReference}
                />
                <div className="race-actions">
                  <button
                    type="button"
                    className="btn btn-primary"
                    disabled={busy || running}
                    onClick={() => {
                      void onRun();
                    }}
                  >
                    {t("runComparison", lang)}
                  </button>
                </div>
              </section>
              <section className="card">
                <h2>{t("colJudge", lang)}</h2>
                <p className="card-hint">{t("judgeCardHint", lang)}</p>
                <label className="switch-row">
                  <span>
                    {t("liveJudgingToggle", lang)}
                    <br />
                    <span className="muted small">
                      {board.judge_toggle.enabled
                        ? t("liveJudgingOn", lang)
                        : t("liveJudgingOff", lang)}
                    </span>
                  </span>
                  <span className="switch">
                    <input
                      type="checkbox"
                      aria-label={t("liveJudgingToggle", lang)}
                      checked={board.judge_toggle.enabled}
                      onChange={(event) => {
                        void onJudge(event.target.checked);
                      }}
                    />
                    <span />
                  </span>
                </label>
                {changedText(board.judge_toggle, lang) && (
                  <p className="muted small">{changedText(board.judge_toggle, lang)}</p>
                )}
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
              </section>
              <section className="card">
                <CostPanel
                  key={JSON.stringify(board.cost_settings ?? {})}
                  lang={lang}
                  settings={board.cost_settings}
                  models={[
                    ...new Set([
                      ...board.race.map((entry) => entry.model),
                      ...board.top.map((row) => row.model),
                      ...board.others.map((row) => row.model),
                    ]),
                  ]}
                  onSaved={(payload) => setBoard(payload)}
                />
              </section>
              <details className="card help-card">
                <summary>{t("scorecardsWhatTitle", lang)}</summary>
                <p>{t("scorecardsWhat", lang)}</p>
                <p>{t("scorecardsHowTo", lang)}</p>
                <p>{t("scorecardsHint", lang)}</p>
              </details>
            </aside>
          </div>
        </>
      )}
    </div>
  );
}
