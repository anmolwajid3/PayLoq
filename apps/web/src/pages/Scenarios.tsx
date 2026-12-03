import { useEffect, useMemo, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { jsPDF } from "jspdf";
import * as api from "../api";
import type { Run, Scenario } from "../api";
import { useAuth } from "../auth";
import { IconDataset, IconOpen, IconPdf, IconRefresh } from "../components/icons";
import { t } from "../i18n";

const PAGE_SIZE = 10;

function ClampText({ text, lang }: { text: string; lang: "fi" | "en" }) {
  const [open, setOpen] = useState(false);
  const long = text.trim().length > 320;
  return (
    <div>
      <p className={long && !open ? "desc-clamp" : "desc-full"}>{text}</p>
      {long && (
        <button type="button" className="btn btn-ghost btn-small" onClick={() => setOpen((value) => !value)}>
          {open ? t("showLess", lang) : t("showMore", lang)}
        </button>
      )}
    </div>
  );
}

function behaviourText(s: Scenario, lang: "fi" | "en") {
  if (lang === "fi") return s.behaviour_fi || s.description_fi;
  return s.behaviour_en || s.description_en;
}

/** The scenario's own plain description; the rule-based behaviour text is the fallback. */
function descriptionText(s: Scenario, lang: "fi" | "en") {
  if (lang === "fi") return s.description_fi || s.behaviour_fi;
  return s.description_en || s.behaviour_en;
}

function exportScenarioPdf(s: Scenario, lang: "fi" | "en") {
  const doc = new jsPDF({ unit: "mm", format: "a4" });
  const margin = 14;
  const maxW = 210 - margin * 2;
  let y = margin;
  const write = (text: string, bold = false, size = 10) => {
    doc.setFont("helvetica", bold ? "bold" : "normal");
    doc.setFontSize(size);
    const lines = doc.splitTextToSize(text || "—", maxW) as string[];
    for (const line of lines) {
      if (y > 280) {
        doc.addPage();
        y = margin;
      }
      doc.text(line, margin, y);
      y += size * 0.45;
    }
    y += 2;
  };
  const title = lang === "fi" ? s.title_fi : s.title_en;
  write("PayLoq", true, 16);
  write(title, true, 13);
  write(`slug: ${s.slug}${s.is_preset ? " · preset" : ""}`, false, 9);
  write(t("description", lang), true, 11);
  write(descriptionText(s, lang), false, 9);
  write(t("behaviour", lang), true, 11);
  if (s.behaviour_profile) write(`behaviour: ${s.behaviour_profile}`, false, 9);
  write(behaviourText(s, lang), false, 9);
  write("FI", true, 10);
  write(behaviourText(s, "fi"), false, 8);
  write("EN", true, 10);
  write(behaviourText(s, "en"), false, 8);
  doc.save(`payloq-scenario-${s.slug}.pdf`);
}

export function ScenariosPage() {
  const { lang } = useAuth();
  const navigate = useNavigate();
  const [rows, setRows] = useState<Scenario[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [busySlug, setBusySlug] = useState<string | null>(null);
  const [q, setQ] = useState("");
  const [kind, setKind] = useState<"all" | "preset" | "custom">("all");
  const [page, setPage] = useState(1);
  const [latestRun, setLatestRun] = useState<Record<string, Run>>({});
  const [bestModel, setBestModel] = useState<Record<string, string>>({});

  useEffect(() => {
    api
      .listScenarios()
      .then(setRows)
      .catch((e) => setError(e instanceof Error ? e.message : "Error"));
    api
      .listRuns({ status: "ok", limit: 100 })
      .then((pageResult) => {
        const next: Record<string, Run> = {};
        for (const run of pageResult.items) {
          const slug = run.scenario_slug || run.pack_summary?.scenario;
          if (!slug || next[slug]) continue;
          next[slug] = run;
        }
        setLatestRun(next);
      })
      .catch(() => setLatestRun({}));
    api
      .getScorecards()
      .then((board) => {
        const next: Record<string, string> = {};
        for (const row of board.by_scenario ?? []) {
          if (row.scenario_id && row.model) next[row.scenario_id] = row.model;
        }
        setBestModel(next);
      })
      .catch(() => setBestModel({}));
  }, []);

  const filtered = useMemo(() => {
    const needle = q.trim().toLowerCase();
    return rows.filter((s) => {
      if (kind === "preset" && !s.is_preset) return false;
      if (kind === "custom" && s.is_preset) return false;
      if (!needle) return true;
      const blob = [
        s.slug,
        s.title_fi,
        s.title_en,
        s.behaviour_fi,
        s.behaviour_en,
        s.behaviour_profile,
        s.description_fi,
        s.description_en,
      ]
        .join(" ")
        .toLowerCase();
      return blob.includes(needle);
    });
  }, [rows, q, kind]);

  const pageCount = Math.max(1, Math.ceil(filtered.length / PAGE_SIZE));
  const pageSafe = Math.min(page, pageCount);
  const pageRows = filtered.slice((pageSafe - 1) * PAGE_SIZE, pageSafe * PAGE_SIZE);

  useEffect(() => {
    setPage(1);
  }, [q, kind]);

  async function onGenerate(s: Scenario) {
    if (latestRun[s.slug] && !window.confirm(t("regenerateConfirm", lang))) return;
    setBusySlug(s.slug);
    setError(null);
    try {
      const run = await api.generatePreset(s.slug, {
        language: lang,
        compare: false,
        background: true,
      });
      navigate(`/runs/${run.id}`);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Error");
    } finally {
      setBusySlug(null);
    }
  }

  return (
    <div>
      <div className="section-head">
        <div>
          <h1>{t("scenarios", lang)}</h1>
          <p className="muted">{t("scenariosHint", lang)}</p>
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
          onChange={(e) => setQ(e.target.value)}
          placeholder={t("search", lang)}
          aria-label={t("search", lang)}
        />
        <select
          value={kind}
          onChange={(e) => setKind(e.target.value as typeof kind)}
          aria-label={t("preset", lang)}
        >
          <option value="all">{t("filterAll", lang)}</option>
          <option value="preset">{t("preset", lang)}</option>
          <option value="custom">{t("customScenario", lang)}</option>
        </select>
        <span className="muted list-count">
          {filtered.length} / {rows.length}
        </span>
      </div>

      {!filtered.length && !error && <p className="muted">{t("emptyScenarios", lang)}</p>}

      {filtered.length > 0 && (
        <div className="table-wrap panel">
          <table className="data-table compact">
            <thead>
              <tr>
                <th>{t("scenario", lang)}</th>
                <th>Slug</th>
                <th>{t("type", lang)}</th>
                <th>{t("description", lang)}</th>
                <th>{t("actions", lang)}</th>
              </tr>
            </thead>
            <tbody>
              {pageRows.map((s) => {
                const title = lang === "fi" ? s.title_fi : s.title_en;
                const desc = descriptionText(s, lang);
                const cached = latestRun[s.slug];
                const pin =
                  bestModel[s.slug] || cached?.comparison?.recommended_model || "";
                return (
                  <tr key={s.id}>
                    <td>
                      <Link to={`/scenarios/${s.slug}`}>{title}</Link>
                    </td>
                    <td>
                      <code>{s.slug}</code>
                    </td>
                    <td>
                      {s.is_preset ? (
                        <span className="badge">{t("preset", lang)}</span>
                      ) : (
                        t("customScenario", lang)
                      )}
                    </td>
                    <td className="muted desc-cell">
                      <ClampText text={desc} lang={lang} />
                      {pin && (
                        <p className="pin-line">
                          {t("bestQa", lang)}: <span className="model-tag">{pin}</span>
                        </p>
                      )}
                    </td>
                    <td>
                      <div className="row-actions">
                        <Link
                          className="btn btn-ghost btn-small"
                          to={`/scenarios/${s.slug}`}
                        >
                          <IconOpen />
                          {t("open", lang)}
                        </Link>
                        {cached && (
                          <Link className="btn btn-ghost btn-small" to={`/runs/${cached.id}`}>
                            <IconDataset />
                            {t("viewDataset", lang)}
                          </Link>
                        )}
                        <button
                          type="button"
                          className="btn btn-ghost btn-small"
                          disabled={busySlug === s.slug}
                          onClick={() => onGenerate(s)}
                        >
                          <IconRefresh />
                          {busySlug === s.slug
                            ? t("startingBackground", lang)
                            : cached
                              ? t("regenerate", lang)
                              : t("generatePreset", lang)}
                        </button>
                        <button
                          type="button"
                          className="btn btn-ghost btn-small"
                          onClick={() => exportScenarioPdf(s, lang)}
                        >
                          <IconPdf />
                          {t("exportPdf", lang)}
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
