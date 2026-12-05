import { useEffect, useState } from "react";
import * as api from "../api";
import type { AnswerCard, DataCard, Rating, ReviewPayload } from "../api";
import { useAuth } from "../auth";
import { fmtEur } from "../lib/format";
import { t, type MsgKey } from "../i18n";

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

function label(key: string): string {
  return key.replaceAll("_", " ");
}

function money(value: unknown, lang: Lang): string {
  return typeof value === "number" ? fmtEur(value, lang) : String(value ?? "—");
}

function KeyValueTable({ data, lang }: { data: Record<string, unknown>; lang: Lang }) {
  return (
    <table className="data-table compact">
      <tbody>
        {Object.entries(data).map(([key, value]) =>
          value && typeof value === "object" && !Array.isArray(value) ? (
            <tr key={key}>
              <th colSpan={2}>{label(key)}</th>
            </tr>
          ) : (
            <tr key={key}>
              <td>{label(key)}</td>
              <td className="num">{money(value, lang)}</td>
            </tr>
          ),
        )}
        {Object.entries(data)
          .filter(([, value]) => value && typeof value === "object" && !Array.isArray(value))
          .map(([key, value]) =>
            Object.entries(value as Record<string, unknown>).map(([inner, v]) =>
              v && typeof v === "object" ? null : (
                <tr key={`${key}.${inner}`}>
                  <td>
                    {label(key)} · {label(inner)}
                  </td>
                  <td className="num">{money(v, lang)}</td>
                </tr>
              ),
            ),
          )}
      </tbody>
    </table>
  );
}

function RowsTable({ rows, lang }: { rows: Record<string, unknown>[]; lang: Lang }) {
  if (!rows.length) return <p className="muted">—</p>;
  const keys = Object.keys(rows[0]).filter((key) => !["vat_eur", "amount_net_eur"].includes(key));
  return (
    <div className="table-wrap">
      <table className="data-table compact">
        <thead>
          <tr>
            {keys.map((key) => (
              <th key={key}>{label(key)}</th>
            ))}
          </tr>
        </thead>
        <tbody>
          {rows.map((row, index) => (
            <tr key={index}>
              {keys.map((key) => (
                <td key={key} className={typeof row[key] === "number" ? "num" : undefined}>
                  {typeof row[key] === "number" && key !== "week"
                    ? money(row[key], lang)
                    : String(row[key] ?? "—")}
                </td>
              ))}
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
        <p>
          <strong>{content.month}</strong>
        </p>
        <div className="two-col">
          <div>
            <h4>{t("incomeStatement", lang)}</h4>
            <KeyValueTable data={content.income_statement} lang={lang} />
          </div>
          <div>
            <h4>{t("balanceSheet", lang)}</h4>
            <KeyValueTable data={content.balance_sheet} lang={lang} />
          </div>
        </div>
      </>
    );
  }
  return <RowsTable rows={card.content as Record<string, unknown>[]} lang={lang} />;
}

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
    <div className="review-card">
      <p className="muted">
        {t("reviewSource", lang)}: <strong>{card.source}</strong> ·{" "}
        {t(`reviewKind_${card.kind}` as MsgKey, lang)}
      </p>
      <blockquote className="quote-text">{description}</blockquote>
      <p className="muted">
        {card.context.industry} · {card.context.company_size}
      </p>
      <DataContent card={card} lang={lang} />
      <fieldset className="review-choice">
        <legend>{t("reviewDataQuestion", lang)}</legend>
        {VERDICTS.map((value) => (
          <label key={value} className="check-row">
            <input
              type="radio"
              name={`verdict-${card.id}`}
              checked={verdict === value}
              onChange={() => setVerdict(value)}
            />
            {t(`verdict_${value}` as MsgKey, lang)}
          </label>
        ))}
      </fieldset>
      <label className="field">
        {t("reviewNote", lang)}
        <textarea value={note} rows={2} onChange={(event) => setNote(event.target.value)} />
      </label>
      {error && <p className="error-banner">{error}</p>}
      <button
        type="button"
        className="btn btn-primary btn-small"
        disabled={busy || !verdict}
        onClick={() => void save()}
      >
        {card.review ? t("reviewSaveAgain", lang) : t("reviewSave", lang)}
      </button>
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
    <div className="review-card">
      <p className="muted">
        {t("reviewScenario", lang)}: <strong>{card.scenario_id}</strong> ·{" "}
        {t("reviewModelHidden", lang)}
      </p>
      {card.question && <p className="muted">{card.question}</p>}
      <pre className="compare-answer">{card.answer || "—"}</pre>
      {card.withheld && <p className="muted">{t("reviewWithheld", lang)}</p>}
      {AXES.map((axis) => (
        <fieldset key={axis} className="review-choice">
          <legend>{t(`axis_${axis}` as MsgKey, lang)}</legend>
          {RATINGS.map((value) => (
            <label key={value} className="check-row">
              <input
                type="radio"
                name={`${card.id}-${axis}`}
                checked={ratings[axis] === value}
                onChange={() => setRatings({ ...ratings, [axis]: value })}
              />
              {t(`rating_${value}` as MsgKey, lang)}
            </label>
          ))}
        </fieldset>
      ))}
      <label className="field">
        {t("reviewNote", lang)}
        <textarea value={note} rows={2} onChange={(event) => setNote(event.target.value)} />
      </label>
      {error && <p className="error-banner">{error}</p>}
      <button
        type="button"
        className="btn btn-primary btn-small"
        disabled={busy || !complete}
        onClick={() => void save()}
      >
        {card.reviewed ? t("reviewSaveAgain", lang) : t("reviewSave", lang)}
      </button>
      {card.reviewed && (
        <div className="review-reveal">
          <p>
            <strong>{t("reviewRevealTitle", lang)}</strong> {card.model}
          </p>
          <p>
            {t("colJudge", lang)}: {score(card.judge_score)} · {t("reviewCodeScore", lang)}:{" "}
            {score(card.code_score)}
          </p>
          {card.judge_notes && <p className="muted">{card.judge_notes}</p>}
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

  return (
    <section className="panel">
      <h1>{t("spotcheck", lang)}</h1>
      <div className="page-intro">
        <strong>{t("spotcheckWhatTitle", lang)}</strong>
        <p>{t("reviewWhat", lang)}</p>
        <p>{t("reviewHowTo", lang)}</p>
      </div>
      {error && <div className="error-banner">{error}</div>}
      {summary && (
        <div className="review-summary">
          <div>
            <span className="muted">{t("reviewDataDone", lang)}</span>
            <strong>
              {summary.data_reviewed} · {t("reviewCredible", lang)} {pct(summary.data_credible_share)}
            </strong>
          </div>
          <div>
            <span className="muted">{t("reviewAnswersDone", lang)}</span>
            <strong>
              {summary.answers_reviewed} · {t("reviewAgreement", lang)}{" "}
              {pct(summary.agreement_with_judge)}
            </strong>
          </div>
        </div>
      )}
      <div className="tabs">
        <button
          type="button"
          className={tab === "data" ? "btn btn-small active" : "btn btn-ghost btn-small"}
          onClick={() => {
            setTab("data");
            setIndex(0);
          }}
        >
          {t("reviewTabData", lang)}
        </button>
        <button
          type="button"
          className={tab === "answers" ? "btn btn-small active" : "btn btn-ghost btn-small"}
          onClick={() => {
            setTab("answers");
            setIndex(0);
          }}
        >
          {t("reviewTabAnswers", lang)}
        </button>
      </div>
      {payload && !cards.length && (
        <p className="muted">
          {tab === "answers" ? t("reviewNoAnswers", lang) : t("reviewNoData", lang)}
        </p>
      )}
      {current && (
        <>
          <div className="row-actions">
            <button
              type="button"
              className="btn btn-ghost btn-small"
              disabled={index === 0}
              onClick={() => setIndex(index - 1)}
            >
              {t("previous", lang)}
            </button>
            <span>
              {t("reviewItemOf", lang)
                .replace("{n}", String(Math.min(index, cards.length - 1) + 1))
                .replace("{total}", String(cards.length))
                .replace("{done}", String(done))}
            </span>
            <button
              type="button"
              className="btn btn-ghost btn-small"
              disabled={index >= cards.length - 1}
              onClick={() => setIndex(index + 1)}
            >
              {t("next", lang)}
            </button>
          </div>
          {"kind" in current ? (
            <DataReview key={current.id} card={current} lang={lang} onSaved={saved} />
          ) : (
            <AnswerReview key={current.id} card={current} lang={lang} onSaved={saved} />
          )}
        </>
      )}
    </section>
  );
}
