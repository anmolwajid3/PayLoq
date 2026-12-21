import { useEffect, useMemo, useState } from "react";
import type { ModelJob } from "../api";
import { Link, useNavigate } from "react-router-dom";
import * as api from "../api";
import type { Run, Scenario } from "../api";
import { useAuth } from "../auth";
import { sourceLabel } from "../lib/runSource";
import { IconDataset, IconPdf, IconRefresh, IconStatus, IconTrash } from "../components/icons";
import { fmtEur } from "../lib/format";
import { formatLlmLabel } from "../lib/llmLabel";
import { t } from "../i18n";

const PAGE_SIZE = 10;

function deleteConfirmMessage(run: Run, lang: "fi" | "en") {
  return lang === "fi" ? `Poistetaanko ajo #${run.id}?` : `Delete run #${run.id}?`;
}

export function RunsPage() {
  const { lang } = useAuth();
  const navigate = useNavigate();
  const [rows, setRows] = useState<Run[]>([]);
  const [total, setTotal] = useState(0);
  const [models, setModels] = useState<string[]>([]);
  const [scenarios, setScenarios] = useState<Scenario[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [busyId, setBusyId] = useState<number | null>(null);
  const [q, setQ] = useState("");
  const [statusFilter, setStatusFilter] = useState("all");
  const [sourceFilter, setSourceFilter] = useState("all");
  const [scenarioFilter, setScenarioFilter] = useState("all");
  const [modelFilter, setModelFilter] = useState("all");
  const [dateFrom, setDateFrom] = useState("");
  const [dateTo, setDateTo] = useState("");
  const [seedText, setSeedText] = useState("");
  const [page, setPage] = useState(1);

  const seedNum = seedText.trim() === "" ? undefined : Number(seedText);
  const query = useMemo(
    () => ({
      scenario: scenarioFilter === "all" ? undefined : scenarioFilter,
      status: statusFilter === "all" ? undefined : statusFilter,
      model: modelFilter === "all" ? undefined : modelFilter,
      source: sourceFilter === "all" ? undefined : sourceFilter,
      seed: seedNum !== undefined && Number.isFinite(seedNum) ? seedNum : undefined,
      date_from: dateFrom || undefined,
      date_to: dateTo || undefined,
      q: q.trim() || undefined,
      limit: PAGE_SIZE,
      offset: (page - 1) * PAGE_SIZE,
    }),
    [
      scenarioFilter,
      statusFilter,
      modelFilter,
      sourceFilter,
      seedNum,
      dateFrom,
      dateTo,
      q,
      page,
    ],
  );

  useEffect(() => {
    api.listScenarios().then(setScenarios).catch(() => setScenarios([]));
  }, []);

  useEffect(() => {
    let cancelled = false;
    api
      .listRuns(query)
      .then((pageResult) => {
        if (cancelled) return;
        setRows(pageResult.items);
        setTotal(pageResult.total);
        setModels(pageResult.models);
        setError(null);
      })
      .catch((e) => {
        if (!cancelled) setError(e instanceof Error ? e.message : "Error");
      });
    return () => {
      cancelled = true;
    };
  }, [query]);

  const pageCount = Math.max(1, Math.ceil(total / PAGE_SIZE));
  const pageSafe = Math.min(page, pageCount);

  useEffect(() => {
    if (page > pageCount) setPage(pageCount);
  }, [page, pageCount]);

  function resetPage() {
    setPage(1);
  }

  async function onPdf(run: Run) {
    if (run.status !== "ok") return;
    setBusyId(run.id);
    setError(null);
    try {
      const { exportRunPdf } = await import("../lib/exportRunPdf");
      await exportRunPdf(run, lang);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Error");
    } finally {
      setBusyId(null);
    }
  }

  async function onDelete(run: Run) {
    const ok = window.confirm(deleteConfirmMessage(run, lang));
    if (!ok) return;
    setBusyId(run.id);
    setError(null);
    try {
      await api.deleteRun(run.id);
      const pageResult = await api.listRuns(query);
      setRows(pageResult.items);
      setTotal(pageResult.total);
      setModels(pageResult.models);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Error");
    } finally {
      setBusyId(null);
    }
  }

  async function onRegenerate(run: Run) {
    if (run.status === "ok" && !window.confirm(t("regenerateConfirm", lang))) return;
    setBusyId(run.id);
    setError(null);
    const scenario = run.scenario_slug || run.pack_summary?.scenario;
    try {
      if (run.source === "preset" && scenario) {
        const created = await api.generatePreset(scenario, {
          seed: run.seed,
          language: lang,
          compare: true,
          background: true,
        });
        navigate(`/runs/${created.id}`);
        return;
      }
      const text = run.from_text;
      const opts = (run.pack_summary?.options || {}) as Record<string, unknown>;
      if (text && run.llm_model) {
        const months = Number(opts.months || 12);
        const created = await api.generateFromText({
          text,
          llm: "ollama",
          ollama_model: run.llm_model,
          language: opts.language === "en" ? "en" : lang,
          industry: String(opts.industry || "unspecified"),
          company_size: String(opts.company_size || "small"),
          months: Number.isFinite(months) ? months : 12,
          seed: run.seed,
          compare: true,
          background: true,
        });
        navigate(`/runs/${created.id}`);
        return;
      }
      navigate("/generate", { state: { fromRun: run } });
    } catch (e) {
      setError(e instanceof Error ? e.message : "Error");
    } finally {
      setBusyId(null);
    }
  }

  const modelOptions = useMemo(() => {
    const names = new Set(models);
    if (modelFilter !== "all") names.add(modelFilter);
    return [...names].sort();
  }, [models, modelFilter]);

  return (
    <div>
      <JobsPanel lang={lang} />
      <div className="section-head">
        <div>
          <h1>{t("runs", lang)}</h1>
          <p className="muted">{t("runsHint", lang)}</p>
        </div>
        <Link className="btn btn-primary" to="/generate">
          {t("generate", lang)}
        </Link>
      </div>
      {error && <div className="error-banner">{error}</div>}

      <div className="list-toolbar">
        <input
          className="list-search"
          value={q}
          onChange={(e) => {
            setQ(e.target.value);
            resetPage();
          }}
          placeholder={t("search", lang)}
          aria-label={t("search", lang)}
        />
        <select
          className="list-filter"
          value={scenarioFilter}
          onChange={(e) => {
            setScenarioFilter(e.target.value);
            resetPage();
          }}
          aria-label={t("scenario", lang)}
        >
          <option value="all">{t("filterAll", lang)}</option>
          {scenarios.map((s) => (
            <option key={s.slug} value={s.slug}>
              {s.slug}
            </option>
          ))}
        </select>
        <select
          className="list-filter"
          value={statusFilter}
          onChange={(e) => {
            setStatusFilter(e.target.value);
            resetPage();
          }}
          aria-label={t("status", lang)}
        >
          <option value="all">{t("filterAll", lang)}</option>
          <option value="ok">ok</option>
          <option value="error">error</option>
          <option value="running">running</option>
          <option value="pending">pending</option>
        </select>
        <select
          className="list-filter"
          value={modelFilter}
          onChange={(e) => {
            setModelFilter(e.target.value);
            resetPage();
          }}
          aria-label={t("filterModel", lang)}
        >
          <option value="all">{t("filterAll", lang)}</option>
          {modelOptions.map((name) => (
            <option key={name} value={name}>
              {name}
            </option>
          ))}
        </select>
        <select
          className="list-filter"
          value={sourceFilter}
          onChange={(e) => {
            setSourceFilter(e.target.value);
            resetPage();
          }}
          aria-label={t("source", lang)}
        >
          <option value="all">{t("filterAll", lang)}</option>
          <option value="from_text">{sourceLabel("from_text", lang)}</option>
          <option value="preset">{sourceLabel("preset", lang)}</option>
        </select>
        <input
          className="list-filter"
          type="date"
          value={dateFrom}
          onChange={(e) => {
            setDateFrom(e.target.value);
            resetPage();
          }}
          aria-label={t("filterFrom", lang)}
        />
        <input
          className="list-filter"
          type="date"
          value={dateTo}
          onChange={(e) => {
            setDateTo(e.target.value);
            resetPage();
          }}
          aria-label={t("filterTo", lang)}
        />
        <input
          className="list-filter"
          type="number"
          value={seedText}
          onChange={(e) => {
            setSeedText(e.target.value);
            resetPage();
          }}
          placeholder={t("seed", lang)}
          aria-label={t("seed", lang)}
        />
        <span className="muted list-count">{total}</span>
      </div>

      {!rows.length && !error && <p className="muted">{t("emptyRuns", lang)}</p>}

      {rows.length > 0 && (
        <div className="table-wrap panel">
          <table className="data-table compact">
            <thead>
              <tr>
                <th>#</th>
                <th>{t("scenario", lang)}</th>
                <th>{t("source", lang)}</th>
                <th>{t("status", lang)}</th>
                <th>{t("filterModel", lang)}</th>
                <th>{t("seed", lang)}</th>
                <th>{t("lastCash", lang)}</th>
                <th>{t("created", lang)}</th>
                <th>{t("actions", lang)}</th>
              </tr>
            </thead>
            <tbody>
              {rows.map((r) => {
                const llm = formatLlmLabel(r.llm_adapter, r.llm_model) || "—";
                const created = r.created_at
                  ? new Date(r.created_at).toLocaleString(lang === "fi" ? "fi-FI" : "en-IE")
                  : "—";
                const scenario = r.scenario_slug || r.pack_summary?.scenario || "—";
                return (
                  <tr key={r.id}>
                    <td>
                      <Link to={`/runs/${r.id}`}>#{r.id}</Link>
                    </td>
                    <td>
                      <code>{scenario}</code>
                    </td>
                    <td>
                      {sourceLabel(r.source, lang)}
                    </td>
                    <td>
                      <span
                        className={
                          r.status === "ok"
                            ? "status-ok"
                            : r.status === "running" || r.status === "pending"
                              ? "status-running"
                              : "status-err"
                        }
                      >
                        <IconStatus status={r.status} />
                        {r.status}
                      </span>
                    </td>
                    <td className="muted">{llm}</td>
                    <td className="num">{r.seed}</td>
                    <td className="num">
                      {r.pack_summary?.last_cash != null
                        ? fmtEur(r.pack_summary.last_cash, lang)
                        : "—"}
                    </td>
                    <td className="muted">{created}</td>
                    <td>
                      <div className="row-actions">
                        <Link className="btn btn-ghost btn-small" to={`/runs/${r.id}`}>
                          <IconDataset />
                          {r.status === "ok" ? t("viewDataset", lang) : t("open", lang)}
                        </Link>
                        <button
                          type="button"
                          className="btn btn-ghost btn-small"
                          disabled={busyId === r.id}
                          onClick={() => onRegenerate(r)}
                        >
                          <IconRefresh />
                          {t("regenerate", lang)}
                        </button>
                        <button
                          type="button"
                          className="btn btn-ghost btn-small"
                          disabled={busyId === r.id || r.status !== "ok"}
                          onClick={() => onPdf(r)}
                        >
                          <IconPdf />
                          {t("exportPdf", lang)}
                        </button>
                        <button
                          type="button"
                          className="btn btn-ghost btn-small"
                          disabled={busyId === r.id}
                          onClick={() => onDelete(r)}
                        >
                          <IconTrash />
                          {t("delete", lang)}
                        </button>
                      </div>
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      )}

      {pageCount > 1 && (
        <div className="pagination">
          <button
            type="button"
            className="btn btn-ghost btn-small"
            disabled={pageSafe <= 1}
            onClick={() => setPage((p) => Math.max(1, p - 1))}
          >
            ←
          </button>
          <span className="muted">
            {pageSafe} / {pageCount}
          </span>
          <button
            type="button"
            className="btn btn-ghost btn-small"
            disabled={pageSafe >= pageCount}
            onClick={() => setPage((p) => Math.min(pageCount, p + 1))}
          >
            →
          </button>
        </div>
      )}
    </div>
  );
}

function JobsPanel({ lang }: { lang: "en" | "fi" }) {
  const [jobs, setJobs] = useState<ModelJob[]>([]);
  const [message, setMessage] = useState<string | null>(null);

  useEffect(() => {
    let alive = true;
    async function load() {
      try {
        const res = await api.listJobs();
        if (alive) setJobs(res.jobs ?? []);
      } catch {
        // Keep the last list when the server cannot be reached.
      }
    }
    void load();
    const timer = window.setInterval(load, 5000);
    return () => {
      alive = false;
      window.clearInterval(timer);
    };
  }, []);

  async function onStop(job: ModelJob) {
    setMessage(null);
    try {
      await api.stopJob(job.id);
      setMessage(
        lang === "fi"
          ? "Pysäytys pyydetty. Malli pysähtyy, kun nykyinen vastaus on valmis."
          : "Stop requested. The model stops when the answer it is writing now is finished.",
      );
    } catch (e) {
      setMessage(e instanceof Error ? e.message : "Error");
    }
  }

  if (jobs.length === 0) return null;
  return (
    <section className="panel" aria-label={lang === "fi" ? "Käynnissä olevat mallityöt" : "Running model jobs"}>
      <h3>{lang === "fi" ? "Käynnissä olevat mallityöt" : "Running model jobs"}</h3>
      <ul>
        {jobs.map((job) => (
          <li key={job.id}>
            <strong>{job.label}</strong> · {lang === "fi" ? "alkoi" : "started"}{" "}
            {new Date(job.started_at).toLocaleTimeString()}
            {job.stop_requested ? (
              <span> · {lang === "fi" ? "pysäytys pyydetty" : "stop requested"}</span>
            ) : null}
            {!job.stoppable ? (
              <span> · {lang === "fi" ? "ei voi vielä pysäyttää" : "cannot be stopped yet"}</span>
            ) : null}
            {job.stoppable && !job.stop_requested ? (
              <button type="button" onClick={() => void onStop(job)}>
                {lang === "fi" ? "Pysäytä" : "Stop"}
              </button>
            ) : null}
          </li>
        ))}
      </ul>
      {message ? <p role="status">{message}</p> : null}
    </section>
  );
}
