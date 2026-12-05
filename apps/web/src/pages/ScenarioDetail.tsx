import { useEffect, useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import * as api from "../api";
import type { Run, Scenario, ScenarioOutcome } from "../api";
import { useAuth } from "../auth";
import { ArtifactViewer } from "../components/ArtifactViewer";
import { GenerateDialog } from "../components/GenerateDialog";
import { MonthCashChart, ProjectionChart } from "../components/CashChart";
import { IconPdf } from "../components/icons";
import { t, type Lang } from "../i18n";
import { fmtEur, fmtNum } from "../lib/format";

function signedEur(value: number, lang: Lang) {
  const text = fmtEur(Math.abs(value), lang);
  if (Math.abs(value) < 0.005) return text;
  return value > 0 ? `+${text}` : `−${text}`;
}

function Stat({
  label,
  value,
  hint,
  tone,
}: {
  label: string;
  value: string;
  hint?: string;
  tone?: "bad" | "good";
}) {
  return (
    <div
      className={`summary-card${tone === "bad" ? " tone-danger" : tone === "good" ? " tone-ok" : ""}`}
    >
      <div className="summary-label">{label}</div>
      <div className="summary-value">{value}</div>
      {hint && <div className="summary-hint">{hint}</div>}
    </div>
  );
}

function Outcome({ outcome, lang }: { outcome: ScenarioOutcome; lang: Lang }) {
  const inv = outcome.invoices;
  const status = outcome.deliberately_broken
    ? { cls: "outcome-status outcome-status-info", text: t("checksFailAsIntended", lang) }
    : outcome.checks_ok
      ? { cls: "outcome-status outcome-status-ok", text: t("checksPass", lang) }
      : { cls: "outcome-status outcome-status-bad", text: t("checksFail", lang) };
  const firstNeg = outcome.first_negative_projection;
  const low = outcome.lowest_projection;
  const dsoEnd = outcome.dso_end_days;
  const days = t("days", lang);

  return (
    <>
      <p className={status.cls} role="status">
        {status.text}
      </p>
      {!outcome.deliberately_broken && outcome.problems.length > 0 && (
        <ul className="outcome-problems">
          {(outcome.problem_titles?.map((p) => (lang === "fi" ? p.fi : p.en)) ?? outcome.problems).map((p) => (
            <li key={p}>{p}</li>
          ))}
        </ul>
      )}

      <h4 className="outcome-subhead">{t("expectations", lang)}</h4>
      <ul className="expectation-list">
        {outcome.expectations.map((row) => (
          <li key={row.en} className={row.met ? "expectation-met" : "expectation-missed"}>
            <span aria-hidden="true">{row.met ? "✓" : "✗"}</span>
            <span className="sr-only">{row.met ? "met" : "not met"}: </span>
            {lang === "fi" ? row.fi : row.en}
          </li>
        ))}
      </ul>

      <div className="summary-cards outcome-cards">
        {outcome.starting_cash_eur != null && (
          <Stat
            label={t("startingCash", lang)}
            value={fmtEur(outcome.starting_cash_eur, lang)}
            hint={outcome.months[0]?.month}
          />
        )}
        <Stat
          label={t("endingCash", lang)}
          value={fmtEur(outcome.ending_cash_eur, lang)}
          hint={`${signedEur(outcome.ending_vs_target_eur, lang)} ${t("vsTarget", lang)} ${fmtEur(outcome.target_cash_at_end_eur, lang)}`}
          tone={outcome.ending_cash_eur < 0 ? "bad" : undefined}
        />
        <Stat
          label={t("resultOverPeriod", lang)}
          value={signedEur(outcome.net_result_total_eur, lang)}
          tone={outcome.net_result_total_eur < 0 ? "bad" : "good"}
        />
        <Stat
          label={t("lowestMonthCash", lang)}
          value={fmtEur(outcome.lowest_month.cash, lang)}
          hint={outcome.lowest_month.month}
          tone={outcome.lowest_month.cash < 0 ? "bad" : undefined}
        />
        {outcome.months_of_cash_left != null && (
          <Stat
            label={t("cashLastsRecentPace", lang)}
            value={`${fmtNum(outcome.months_of_cash_left, lang, 1)} ${t("monthsShort", lang)}`}
            tone={outcome.months_of_cash_left < 8 ? "bad" : undefined}
          />
        )}
        <Stat
          label={t("firstNegativeForecast", lang)}
          value={firstNeg ? `${t("weekShort", lang)} ${firstNeg.week}` : t("notInForecast", lang)}
          hint={firstNeg ? `${firstNeg.week_end} · ${fmtEur(firstNeg.balance, lang)}` : undefined}
          tone={firstNeg ? "bad" : undefined}
        />
        {low && (
          <Stat
            label={t("forecastLow", lang)}
            value={fmtEur(low.balance, lang)}
            hint={`${t("weekShort", lang)} ${low.week} · ${low.week_end}`}
            tone={low.balance < 0 ? "bad" : undefined}
          />
        )}
        <Stat
          label={t("openInvoicesSummary", lang)}
          value={`${inv.sales_count} ${t("salesInvoicesN", lang)} · ${inv.purchase_count} ${t("purchaseInvoicesN", lang)}`}
          hint={`${inv.overdue_count} ${t("overdueN", lang)} · ${fmtEur(inv.overdue_eur, lang)}`}
        />
        <Stat
          label={t("customerPaymentTime", lang)}
          value={
            dsoEnd != null && Math.round(dsoEnd) !== Math.round(outcome.dso_start_days)
              ? `${fmtNum(outcome.dso_start_days, lang, 0)} → ${fmtNum(dsoEnd, lang, 0)} ${days}`
              : `${fmtNum(outcome.dso_start_days, lang, 0)} ${days}`
          }
        />
      </div>

      <div className="outcome-charts">
        <div>
          <h4 className="outcome-subhead">{t("monthEndCash", lang)}</h4>
          <MonthCashChart
            data={outcome.months}
            target={outcome.target_cash_at_end_eur}
            lang={lang}
          />
        </div>
        <div>
          <h4 className="outcome-subhead">{t("eightWeekForecast", lang)}</h4>
          <ProjectionChart data={outcome.projection} lang={lang} />
          <p className="muted outcome-note">{t("forecastInvoicesOnly", lang)}</p>
        </div>
      </div>
      <p className="muted outcome-note">
        {t("howItBehavesHint", lang).replace("{seed}", String(outcome.seed))}
      </p>
    </>
  );
}

export function ScenarioDetailPage() {
  const { slug = "" } = useParams();
  const { lang } = useAuth();
  const navigate = useNavigate();
  const [scenario, setScenario] = useState<Scenario | null>(null);
  // Keyed by slug, so a previous scenario's figures never show under a new title.
  const [loaded, setLoaded] = useState<{
    slug: string;
    outcome: ScenarioOutcome | null;
    error: string | null;
  } | null>(null);
  const [latest, setLatest] = useState<Run | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [dialogOpen, setDialogOpen] = useState(false);

  useEffect(() => {
    api
      .getScenario(slug)
      .then(setScenario)
      .catch((e) => setError(e instanceof Error ? e.message : "Error"));
    api
      .getScenarioOutcome(slug)
      .then((data) => setLoaded({ slug, outcome: data, error: null }))
      .catch((e) =>
        setLoaded({ slug, outcome: null, error: e instanceof Error ? e.message : "Error" }),
      );
    api
      .listRuns({ scenario: slug, status: "ok", limit: 1 })
      .then((page) => setLatest(page.items[0] ?? null))
      .catch(() => setLatest(null));
  }, [slug]);

  /** The same PDF the Runs page makes, for this scenario's latest pack. */
  async function onPdf() {
    if (!latest) return;
    setBusy(true);
    setError(null);
    try {
      const { exportRunPdf } = await import("../lib/exportRunPdf");
      await exportRunPdf(latest, lang);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Error");
    } finally {
      setBusy(false);
    }
  }

  const outcome = loaded?.slug === slug ? loaded.outcome : null;
  const outcomeError = loaded?.slug === slug ? loaded.error : null;

  if (!scenario && !error) return <p className="muted">{t("loading", lang)}</p>;

  const description = scenario
    ? lang === "fi"
      ? scenario.description_fi
      : scenario.description_en
    : "";
  const otherDescription = scenario
    ? lang === "fi"
      ? scenario.description_en
      : scenario.description_fi
    : "";
  const settings = outcome?.field_summary.filter((row) => row.value != null) ?? [];

  return (
    <div className="scenario-detail">
      <p>
        <Link to="/scenarios">← {t("back", lang)}</Link>
      </p>
      {error && <div className="error-banner">{error}</div>}
      {scenario && (
        <>
          <div className="section-head">
            <div>
              <h1>
                {lang === "fi" ? scenario.title_fi : scenario.title_en}
                {scenario.is_preset && <span className="badge">{t("preset", lang)}</span>}
              </h1>
              <p className="scenario-lead">{description}</p>
              {otherDescription && otherDescription !== description && (
                <details className="scenario-other-lang">
                  <summary>{t("otherLanguage", lang)}</summary>
                  <p>{otherDescription}</p>
                </details>
              )}
            </div>
            <div className="scenario-actions">
              <button
                className="btn btn-primary"
                type="button"
                disabled={busy}
                onClick={() => setDialogOpen(true)}
              >
                {latest ? t("regenerate", lang) : t("generatePreset", lang)}
              </button>
              {latest ? (
                <>
                  <Link className="btn btn-ghost" to={`/runs/${latest.id}`}>
                    {t("latestPack", lang)}: Run #{latest.id}
                  </Link>
                  <button className="btn btn-ghost" type="button" disabled={busy} onClick={onPdf}>
                    <IconPdf />
                    {busy ? t("exportPdfBusy", lang) : t("exportPdf", lang)}
                  </button>
                </>
              ) : (
                <span className="muted">{t("noPackYet", lang)}</span>
              )}
            </div>
          </div>

          {dialogOpen && (
            <GenerateDialog
              slug={slug}
              title={lang === "fi" ? scenario.title_fi : scenario.title_en}
              lang={lang}
              regenerate={Boolean(latest)}
              defaultSeed={latest?.seed}
              onClose={() => setDialogOpen(false)}
              onStarted={(run) => navigate(`/runs/${run.id}`)}
            />
          )}

          <section className="panel" aria-labelledby="outcome-title">
            <h3 id="outcome-title">{t("howItBehaves", lang)}</h3>
            {outcome ? (
              <Outcome outcome={outcome} lang={lang} />
            ) : outcomeError ? (
              <div className="error-banner">{outcomeError}</div>
            ) : (
              <p className="muted">{t("loading", lang)}</p>
            )}
          </section>

          {settings.length > 0 && (
            <section className="panel" aria-labelledby="settings-title">
              <h3 id="settings-title">{t("scenarioSettings", lang)}</h3>
              <div className="summary-cards">
                {settings.map((row) => (
                  <div className="summary-card" key={row.input_name}>
                    <div className="summary-label">
                      {(lang === "fi" ? row.label_fi : row.label_en) || row.label}
                    </div>
                    <div className="summary-value">
                      {(lang === "fi" ? row.display_fi : row.display_en) || row.display}
                    </div>
                  </div>
                ))}
              </div>
            </section>
          )}

          <details className="panel raw-input">
            <summary>{t("rawInput", lang)}</summary>
            <ArtifactViewer
              filename="input.json"
              text={JSON.stringify(scenario.input_json, null, 2)}
              lang={lang}
            />
          </details>
        </>
      )}
    </div>
  );
}
