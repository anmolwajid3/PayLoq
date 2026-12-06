import { useEffect, useState } from "react";
import * as api from "../api";
import type { AnswerCard, DataCard, Rating, ReviewPayload } from "../api";
import { useAuth } from "../auth";
import { StudySteps } from "../components/StudySteps";
import { fmtEur } from "../lib/format";
import { t, type MsgKey } from "../i18n";
import { isTotalLine, itemLabel, valueLabel } from "../lib/itemLabels";

type Lang = "fi" | "en";
type Tab = "data" | "answers";

const AXES = ["factual", "understandable", "no_invented_causes"] as const;
const RATINGS: Rating[] = ["yes", "partly", "no"];
const VERDICTS = ["credible", "not_credible", "unsure"] as const;

function pct(value: number | null | undefined): string {
  return value == null ? "—" : `${Math.round(value * 100)} %`;
}

function score(value: number | null | undefined): string {
  return value == null ? "—" : value.toFixed(2);
}

function money(value: unknown, lang: Lang): string {
  return typeof value === "number" ? fmtEur(value, lang) : String(value ?? "—");
}

function SheetTable({ data, lang }: { data: Record<string, unknown>; lang: Lang }) {
  const rows: { key: string; label: string; value?: unknown; group?: boolean }[] = [];
  for (const [key, value] of Object.entries(data)) {
    if (value && typeof value === "object" && !Array.isArray(value)) {
      rows.push({ key, label: itemLabel(key, lang), group: true });
      for (const [inner, v] of Object.entries(value as Record<string, unknown>)) {
        if (!v || typeof v !== "object") rows.push({ key: inner, label: itemLabel(inner, lang), value: v });
      }
    } else {
      rows.push({ key, label: itemLabel(key, lang), value });
    }
  }
  return (
    <table className="data-table compact sheet-table">
      <tbody>
        {rows.map((row, index) =>
          row.group ? (
            <tr key={`${row.key}-${index}`} className="is-group">
              <td colSpan={2}>{row.label}</td>
            </tr>
          ) : (
            <tr key={`${row.key}-${index}`} className={isTotalLine(row.key) ? "is-total" : undefined}>
              <td>{row.label}</td>
              <td className="num">{money(row.value, lang)}</td>
            </tr>
          ),
        )}
      </tbody>
    </table>
  );
}

const HIDDEN_COLUMNS = ["vat_eur", "amount_net_eur"];

function RowsTable({ rows, lang }: { rows: Record<string, unknown>[]; lang: Lang }) {
  if (!rows.length) return <p className="muted">—</p>;
  const keys = Object.keys(rows[0]).filter((key) => !HIDDEN_COLUMNS.includes(key));
  return (
    <div className="table-wrap">
      <table className="data-table compact sheet-table">
        <thead>
          <tr>
            {keys.map((key) => (
              <th key={key} className={typeof rows[0][key] === "number" ? "num" : undefined}>
                {itemLabel(key, lang)}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {rows.map((row, index) => (
            <tr key={index}>
              {keys.map((key) => {
                const value = row[key];
                return (
                  <td key={key} className={typeof value === "number" ? "num" : undefined}>
                    {typeof value === "number" && key !== "week"
                      ? money(value, lang)
                      : typeof value === "string"
                        ? valueLabel(value, lang)
                        : String(value ?? "—")}
                  </td>
                );
              })}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function DataContent({ card, lang }: { card: DataCard; lang: Lang }) {
  if (card.kind === "month") {
    const content = card.content as {
      month: string;
      income_statement: Record<string, unknown>;
      balance_sheet: Record<string, unknown>;
    };
    return (
      <>
        <p className="tag is-gold" style={{ width: "fit-content" }}>
          {content.month}
        </p>
        <div className="two-col">
          <div>
            <h4>{t("incomeStatement", lang)}</h4>
            <SheetTable data={content.income_statement} lang={lang} />
          </div>
          <div>
            <h4>{t("balanceSheet", lang)}</h4>
            <SheetTable data={content.balance_sheet} lang={lang} />
          </div>
        </div>
      </>
    );
  }
  return <RowsTable rows={card.content as Record<string, unknown>[]} lang={lang} />;
}

const VERDICT_STYLE: Record<string, string> = {
  credible: "is-yes",
  not_credible: "is-no",
  unsure: "is-maybe",
};
const RATING_STYLE: Record<string, string> = { yes: "is-yes", partly: "is-maybe", no: "is-no" };

function DataReview({
  card,
  lang,
  onSaved,
}: {
  card: DataCard;
  lang: Lang;
  onSaved: (payload: ReviewPayload) => void;
}) {
  const [verdict, setVerdict] = useState(card.review?.verdict ?? "");
  const [note, setNote] = useState(card.review?.note ?? "");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function save() {
    setBusy(true);
    setError(null);
    try {
      onSaved(await api.reviewData({ id: card.id, verdict, note }));
    } catch (err: unknown) {
      setError(err instanceof Error ? err.message : "Error");
    } finally {
      setBusy(false);
    }
  }

  const description = lang === "fi" ? card.context.description_fi : card.context.description_en;
  return (
    <div>
      <div className="chips" style={{ marginBottom: "0.75rem" }}>
        <span className="tag">
          {t("reviewSource", lang)}: <b>{card.source.replace(/_/g, " ")}</b>
        </span>
        <span className="tag">{t(`reviewKind_${card.kind}` as MsgKey, lang)}</span>
        <span className="tag">
          {card.context.industry} · {card.context.company_size}
        </span>
      </div>
      <blockquote className="review-quote">{description}</blockquote>
      <DataContent card={card} lang={lang} />
      <fieldset className="review-choice-plain">
        <legend className="review-question">{t("reviewDataQuestion", lang)}</legend>
        <div className="choice-grid">
          {VERDICTS.map((value) => (
            <label key={value} className={`choice-btn ${VERDICT_STYLE[value]}`}>
              <input
                type="radio"
                name={`verdict-${card.id}`}
                checked={verdict === value}
                onChange={() => setVerdict(value)}
              />
              {t(`verdict_${value}` as MsgKey, lang)}
            </label>
          ))}
        </div>
      </fieldset>
      <div className="review-foot">
        <label>
          {t("reviewNote", lang)}
          <textarea value={note} rows={2} onChange={(event) => setNote(event.target.value)} />
        </label>
        <button
          type="button"
          className="btn btn-primary"
          disabled={busy || !verdict}
          onClick={() => void save()}
        >
          {card.review ? t("reviewSaveAgain", lang) : t("reviewSaveNext", lang)}
        </button>
      </div>
      {error && <p className="error-banner">{error}</p>}
    </div>
  );
}

function AnswerReview({
  card,
  lang,
  onSaved,
}: {
  card: AnswerCard;
  lang: Lang;
  onSaved: (payload: ReviewPayload) => void;
}) {
  const [ratings, setRatings] = useState<Record<string, Rating>>(card.review?.ratings ?? {});
  const [note, setNote] = useState(card.review?.note ?? "");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const complete = AXES.every((axis) => ratings[axis]);

  async function save() {
    setBusy(true);
    setError(null);
    try {
      onSaved(await api.reviewAnswer({ id: card.id, ratings, note }));
    } catch (err: unknown) {
      setError(err instanceof Error ? err.message : "Error");
    } finally {
      setBusy(false);
    }
  }

  return (
    <div>
      <div className="chips" style={{ marginBottom: "0.75rem" }}>
        <span className="tag">
          {t("reviewScenario", lang)}: <b>{card.scenario_id.replace(/_/g, " ")}</b>
        </span>
        <span className="tag">{card.language === "fi" ? "suomi" : "English"}</span>
        <span className="tag is-gold">{t("reviewModelHidden", lang)}</span>
      </div>
      {card.question && (
        <>
          <div className="stat-label">{t("reviewQuestionLabel", lang)}</div>
          <p style={{ marginTop: "0.25rem" }}>{card.question}</p>
        </>
      )}
      <div className="stat-label">{t("reviewAnswerTitle", lang)}</div>
      <pre className="answer-box" style={{ marginTop: "0.35rem" }}>
        {card.answer || "—"}
      </pre>
      {card.withheld && <p className="muted">{t("reviewWithheld", lang)}</p>}
      <h3 className="review-question">{t("reviewRateTitle", lang)}</h3>
      {AXES.map((axis) => (
        <fieldset key={axis} className="axis-row">
          <legend>{t(`axis_${axis}` as MsgKey, lang)}</legend>
          <div className="choice-grid">
            {RATINGS.map((value) => (
              <label key={value} className={`choice-btn ${RATING_STYLE[value]}`}>
                <input
                  type="radio"
                  name={`${card.id}-${axis}`}
                  checked={ratings[axis] === value}
                  onChange={() => setRatings({ ...ratings, [axis]: value })}
                />
                {t(`rating_${value}` as MsgKey, lang)}
              </label>
            ))}
          </div>
        </fieldset>
      ))}
      <div className="review-foot">
        <label>
          {t("reviewNote", lang)}
          <textarea value={note} rows={2} onChange={(event) => setNote(event.target.value)} />
        </label>
        <button
          type="button"
          className="btn btn-primary"
          disabled={busy || !complete}
          onClick={() => void save()}
        >
          {card.reviewed ? t("reviewSaveAgain", lang) : t("reviewSaveNext", lang)}
        </button>
      </div>
      {error && <p className="error-banner">{error}</p>}
      {card.reviewed && (
        <div className="reveal-card">
          <div>
            <span className="stat-label">{t("reviewRevealTitle", lang)}</span>{" "}
            <strong>{card.model}</strong>
          </div>
          <div className="chips">
            <span className="tag">
              {t("colJudge", lang)}: <b>{score(card.judge_score)}</b>
            </span>
            <span className="tag">
              {t("reviewCodeScore", lang)}: <b>{score(card.code_score)}</b>
            </span>
          </div>
          {card.judge_notes && <p className="muted" style={{ margin: 0 }}>{card.judge_notes}</p>}
        </div>
      )}
    </div>
  );
}

export function SpotcheckPage() {
  const { lang } = useAuth();
  const [payload, setPayload] = useState<ReviewPayload | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [tab, setTab] = useState<Tab>("data");
  const [index, setIndex] = useState(0);

  useEffect(() => {
    let cancelled = false;
    api
      .getReview()
      .then((data) => {
        if (!cancelled) setPayload(data);
      })
      .catch((err: unknown) => {
        if (!cancelled) setError(err instanceof Error ? err.message : "Error");
      });
    return () => {
      cancelled = true;
    };
  }, []);

  const cards: (DataCard | AnswerCard)[] =
    tab === "data" ? (payload?.data ?? []) : (payload?.answers ?? []);
  const done = cards.filter((card) =>
    "kind" in card ? Boolean(card.review) : (card as AnswerCard).reviewed,
  ).length;
  const current = cards[Math.min(index, Math.max(cards.length - 1, 0))];
  const summary = payload?.summary;

  function saved(next: ReviewPayload) {
    setPayload(next);
    if (index < cards.length - 1) setIndex(index + 1);
  }

  const dataDone = (payload?.data ?? []).filter((card) => card.review).length;
  const answersDone = (payload?.answers ?? []).filter((card) => card.reviewed).length;
  const position = Math.min(index, Math.max(cards.length - 1, 0));

  function switchTab(next: Tab) {
    setTab(next);
    setIndex(0);
  }

  function dotClass(card: DataCard | AnswerCard): string {
    if ("kind" in card) {
      if (!card.review) return "sample-dot";
      if (card.review.verdict === "not_credible") return "sample-dot is-bad";
      if (card.review.verdict === "unsure") return "sample-dot is-unsure";
      return "sample-dot is-done";
    }
    return card.reviewed ? "sample-dot is-done" : "sample-dot";
  }

  return (
    <div className="dash">
      <StudySteps lang={lang} review={payload} />
      <header className="dash-head">
        <div>
          <h1>{t("spotcheck", lang)}</h1>
          <p className="dash-sub">{t("spotSub", lang)}</p>
        </div>
      </header>
      {error && <div className="error-banner">{error}</div>}
      {summary && payload && (
        <div className="stat-grid">
          <div className="stat-card is-gold">
            <span className="stat-label">{t("reviewDataDone", lang)}</span>
            <span className="stat-value">
              {t("statOfTotal", lang)
                .replace("{n}", String(dataDone))
                .replace("{total}", String(payload.data.length))}
            </span>
            <div className="bar bar-gold">
              <span style={{ width: `${payload.data.length ? (dataDone / payload.data.length) * 100 : 0}%` }} />
            </div>
          </div>
          <div className="stat-card is-ok">
            <span className="stat-label">{t("reviewDataCredible", lang)}</span>
            <span className="stat-value">{pct(summary.data_credible_share)}</span>
            <span className="stat-hint">
              {t("statRatedSamples", lang).replace("{n}", String(summary.data_reviewed))}
            </span>
          </div>
          <div className="stat-card is-gold">
            <span className="stat-label">{t("reviewAnswersDone", lang)}</span>
            <span className="stat-value">
              {t("statOfTotal", lang)
                .replace("{n}", String(answersDone))
                .replace("{total}", String(payload.answers.length))}
            </span>
            <div className="bar bar-gold">
              <span
                style={{
                  width: `${payload.answers.length ? (answersDone / payload.answers.length) * 100 : 0}%`,
                }}
              />
            </div>
          </div>
          <div className="stat-card is-info">
            <span className="stat-label">{t("reviewJudgeAgree", lang)}</span>
            <span className="stat-value">{pct(summary.agreement_with_judge)}</span>
            <span className="stat-hint">
              {t("statComparedPairs", lang).replace("{n}", String(summary.agreement_pairs))}
            </span>
          </div>
        </div>
      )}
      <div className="dash-grid">
        <div className="dash-main">
          <section className="card">
            <div className="review-head">
              <div className="seg-tabs" role="tablist">
                <button
                  type="button"
                  role="tab"
                  aria-selected={tab === "data"}
                  className={tab === "data" ? "is-active" : undefined}
                  onClick={() => switchTab("data")}
                >
                  {t("reviewTabData", lang)}
                  <span className="count">{payload?.data.length ?? 0}</span>
                </button>
                <button
                  type="button"
                  role="tab"
                  aria-selected={tab === "answers"}
                  className={tab === "answers" ? "is-active" : undefined}
                  onClick={() => switchTab("answers")}
                >
                  {t("reviewTabAnswers", lang)}
                  <span className="count">{payload?.answers.length ?? 0}</span>
                </button>
              </div>
              {current && (
                <div className="row-actions" style={{ alignItems: "center" }}>
                  <button
                    type="button"
                    className="btn btn-ghost btn-small"
                    disabled={position === 0}
                    onClick={() => setIndex(position - 1)}
                  >
                    ← {t("previous", lang)}
                  </button>
                  <span className="muted small">
                    {t("reviewItemOf", lang)
                      .replace("{n}", String(position + 1))
                      .replace("{total}", String(cards.length))
                      .replace("{done}", String(done))}
                  </span>
                  <button
                    type="button"
                    className="btn btn-ghost btn-small"
                    disabled={position >= cards.length - 1}
                    onClick={() => setIndex(position + 1)}
                  >
                    {t("next", lang)} →
                  </button>
                </div>
              )}
            </div>
            {payload && !cards.length && (
              <div className="empty-state">
                {tab === "answers" ? t("reviewNoAnswers", lang) : t("reviewNoData", lang)}
              </div>
            )}
            {cards.length > 0 && done === cards.length && (
              <p className="tag is-ok" style={{ width: "fit-content", whiteSpace: "normal" }}>
                ✓ {t("reviewAllDone", lang)}
              </p>
            )}
            {current &&
              ("kind" in current ? (
                <DataReview key={current.id} card={current} lang={lang} onSaved={saved} />
              ) : (
                <AnswerReview key={current.id} card={current} lang={lang} onSaved={saved} />
              ))}
          </section>
        </div>
        <aside className="dash-side">
          {cards.length > 0 && (
            <section className="card">
              <h2>
                {t("reviewSamples", lang)}
                <span className="muted">
                  {done} / {cards.length}
                </span>
              </h2>
              <div className="sample-list">
                {cards.map((card, i) => (
                  <button
                    type="button"
                    key={card.id}
                    className={i === position ? "sample-item is-current" : "sample-item"}
                    onClick={() => setIndex(i)}
                  >
                    <span className={dotClass(card)}>{i + 1}</span>
                    <span className="sample-text">
                      {"kind" in card ? (
                        <>
                          {card.source.replace(/_/g, " ")}
                          <small>{t(`reviewKind_${card.kind}` as MsgKey, lang)}</small>
                        </>
                      ) : (
                        <>
                          {card.scenario_id.replace(/_/g, " ")}
                          <small>{card.question || "—"}</small>
                        </>
                      )}
                    </span>
                  </button>
                ))}
              </div>
            </section>
          )}
          <details className="card help-card" open>
            <summary>{t("spotcheckWhatTitle", lang)}</summary>
            <p>{t("reviewWhat", lang)}</p>
            <p>{t("reviewHowTo", lang)}</p>
          </details>
        </aside>
      </div>
    </div>
  );
}
