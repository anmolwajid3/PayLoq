import { useEffect, useMemo, useRef, useState } from "react";
import * as api from "../api";
import type { EditableField, Run, ScenarioOutcome, ScenarioOverrides } from "../api";
import { t } from "../i18n";
import { fmtEur } from "../lib/format";
import {
  MONTHS_MAX,
  MONTHS_MIN,
  SEED_DEFAULT,
  SEED_MAX,
  SEED_MIN,
  parseSeed,
  randomSeed,
  startSeed,
} from "../lib/seed";
import { DEFAULT_OUTPUT, outputRequest, outputValid } from "../lib/outputOptions";
import { AdvancedOutput } from "./AdvancedOutput";
import { JudgeChoice } from "./JudgeChoice";

type Lang = "fi" | "en";
type SizeChoice = "keep" | "small" | "medium" | "large" | "custom";

const SIZE_PATH = "options.company_size";
const PREVIEW_DELAY_MS = 600;

/** The value shown in an input for a field's current value ("" when not set). */
function asInput(value: unknown): string {
  if (value === null || value === undefined) return "";
  return String(value);
}

function sameValue(field: EditableField, text: string): boolean {
  const before = asInput(field.value);
  if (field.format === "text") return text.trim() === before.trim();
  if (!text.trim()) return true; // empty means keep
  const a = Number(text.replace(",", "."));
  const b = Number(before);
  return before !== "" && Number.isFinite(a) && Math.abs(a - b) < 1e-9;
}

function sizeChoiceFor(value: string): SizeChoice {
  const v = value.trim().toLowerCase();
  if (v === "small" || v === "medium" || v === "large") return v;
  return "keep";
}

function unitFor(format: string, lang: Lang): string {
  if (format === "eur") return "EUR";
  if (format === "percent") return "%";
  if (format === "days") return lang === "fi" ? "pv" : "days";
  if (format === "months") return lang === "fi" ? "kk" : "months";
  return "";
}

function groupOf(field: EditableField): "company" | "money" | "timing" {
  if (field.path.startsWith("options.") || field.format === "text") return "company";
  if (field.format === "eur") return "money";
  return "timing";
}

function changeValue(value: unknown, lang: Lang): string {
  if (value === null || value === undefined || value === "") return "—";
  if (typeof value === "number") return value.toLocaleString(lang === "fi" ? "fi-FI" : "en-GB");
  return String(value);
}

export function GenerateDialog({
  slug,
  title,
  lang,
  regenerate,
  defaultSeed,
  onClose,
  onStarted,
}: {
  slug: string;
  title: string;
  lang: Lang;
  /** A pack already exists for this scenario. */
  regenerate: boolean;
  defaultSeed?: number | null;
  onClose: () => void;
  onStarted: (run: Run) => void;
}) {
  const [fields, setFields] = useState<EditableField[]>([]);
  const [values, setValues] = useState<Record<string, string>>({});
  const [sizeChoice, setSizeChoice] = useState<SizeChoice>("keep");
  const [customSize, setCustomSize] = useState("");
  const [scaleMoney, setScaleMoney] = useState(true);
  const [compareModels, setCompareModels] = useState(true);
  const [judgeChoice, setJudgeChoice] = useState<boolean | null>(null);
  const [output, setOutput] = useState(DEFAULT_OUTPUT);
  const [seedText, setSeedText] = useState(String(startSeed(defaultSeed)));
  const [language, setLanguage] = useState<Lang>(lang);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [preview, setPreview] = useState<ScenarioOutcome | null>(null);
  const [previewError, setPreviewError] = useState<string | null>(null);
  const [previewBusy, setPreviewBusy] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const dialogRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    let alive = true;
    api
      .getScenarioOutcome(slug)
      .then((out) => {
        if (!alive) return;
        const list = out.editable_fields ?? [];
        setFields(list);
        setValues(Object.fromEntries(list.map((f) => [f.path, asInput(f.value)])));
        const size = list.find((f) => f.path === SIZE_PATH);
        setSizeChoice(sizeChoiceFor(asInput(size?.value)));
      })
      .catch((e) => alive && setLoadError(e instanceof Error ? e.message : "Error"));
    return () => {
      alive = false;
    };
  }, [slug]);

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape" && !busy) onClose();
    };
    window.addEventListener("keydown", onKey);
    dialogRef.current?.focus();
    return () => window.removeEventListener("keydown", onKey);
  }, [busy, onClose]);

  const sizeField = fields.find((f) => f.path === SIZE_PATH);
  const originalSize = asInput(sizeField?.value);
  const sizeValue =
    sizeChoice === "keep" ? originalSize : sizeChoice === "custom" ? customSize.trim() : sizeChoice;

  const overrides = useMemo<ScenarioOverrides>(() => {
    const out: ScenarioOverrides = {};
    for (const field of fields) {
      if (field.path === SIZE_PATH) continue;
      const text = values[field.path] ?? "";
      if (sameValue(field, text)) continue;
      out[field.path] = field.format === "text" ? text.trim() : Number(text.replace(",", "."));
    }
    if (sizeField && sizeValue && sizeValue !== originalSize.trim()) out[SIZE_PATH] = sizeValue;
    return out;
  }, [fields, values, sizeField, sizeValue, originalSize]);

  const sizeChanged = SIZE_PATH in overrides;
  const changedCount = Object.keys(overrides).length;
  const parsedSeed = parseSeed(seedText);
  const seedOk = parsedSeed !== null;
  const seed = parsedSeed ?? SEED_DEFAULT;
  const badNumbers = fields.filter((f) => {
    const text = values[f.path] ?? "";
    if (f.format === "text" || text.trim() === "") return false;
    const number = Number(text.replace(",", "."));
    if (!Number.isFinite(number)) return true;
    return f.format === "months" && (!Number.isInteger(number) || number < MONTHS_MIN || number > MONTHS_MAX);
  });
  const previewKey = JSON.stringify({ seed, overrides, scale: sizeChanged && scaleMoney });

  useEffect(() => {
    if (!fields.length || !seedOk || badNumbers.length) return;
    let alive = true;
    setPreviewBusy(true);
    const timer = window.setTimeout(() => {
      api
        .previewScenarioOutcome(slug, {
          seed,
          overrides,
          scale_money_to_size: sizeChanged && scaleMoney,
        })
        .then((out) => {
          if (!alive) return;
          setPreview(out);
          setPreviewError(null);
        })
        .catch((e) => {
          if (!alive) return;
          setPreview(null);
          setPreviewError(e instanceof Error ? e.message : "Error");
        })
        .finally(() => alive && setPreviewBusy(false));
    }, PREVIEW_DELAY_MS);
    return () => {
      alive = false;
      window.clearTimeout(timer);
    };
    // previewKey stands for seed, overrides and scaling.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [previewKey, fields.length, slug]);

  function reset() {
    setValues(Object.fromEntries(fields.map((f) => [f.path, asInput(f.value)])));
    setSizeChoice(sizeChoiceFor(originalSize));
    setCustomSize("");
    setSeedText(String(startSeed(defaultSeed)));
    setScaleMoney(true);
  }

  async function onGenerate() {
    if (!seedOk) {
      setError(t("seedInvalid", lang));
      return;
    }
    if (!outputValid(output)) {
      setError(t("advInvalid", lang));
      return;
    }
    setBusy(true);
    setError(null);
    try {
      const run = await api.generatePreset(slug, {
        seed,
        language,
        compare: compareModels,
        judge: compareModels ? judgeChoice : false,
        background: true,
        overrides: changedCount ? overrides : undefined,
        scale_money_to_size: sizeChanged && scaleMoney,
        output: outputRequest(output),
      });
      onStarted(run);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Error");
      setBusy(false);
    }
  }

  const label = (f: EditableField) => (lang === "fi" ? f.label_fi : f.label_en);
  const groups: { key: "company" | "money" | "timing"; title: string }[] = [
    { key: "company", title: t("genGroupCompany", lang) },
    { key: "money", title: t("genGroupMoney", lang) },
    { key: "timing", title: t("genGroupTiming", lang) },
  ];
  const unmet = preview?.expectations.filter((e) => !e.met) ?? [];
  // Values the preview actually used (money scaled to a new size shows up here).
  const previewValues = new Map((preview?.editable_fields ?? []).map((f) => [f.path, f.value]));

  function fieldInput(f: EditableField) {
    if (f.path === SIZE_PATH) {
      return (
        <div key={f.path} className={`gen-field${sizeChanged ? " is-changed" : ""}`}>
          <label>
            <span className="gen-label">{label(f)}</span>
            <select
              value={sizeChoice}
              aria-label={label(f)}
              onChange={(e) => setSizeChoice(e.target.value as SizeChoice)}
            >
              {sizeChoiceFor(originalSize) === "keep" && (
                <option value="keep">
                  {t("genKeep", lang)}: {originalSize || "—"}
                </option>
              )}
              <option value="small">{t("sizeSmall", lang)}</option>
              <option value="medium">{t("sizeMedium", lang)}</option>
              <option value="large">{t("sizeLarge", lang)}</option>
              <option value="custom">{t("sizeCustom", lang)}</option>
            </select>
          </label>
          {sizeChoice === "custom" && (
            <label>
              <span className="gen-label">{t("employeeCount", lang)}</span>
              <input
                value={customSize}
                inputMode="numeric"
                aria-label={t("employeeCount", lang)}
                onChange={(e) => setCustomSize(e.target.value)}
              />
            </label>
          )}
          {sizeChanged && (
            <label className="check-row gen-scale">
              <input
                type="checkbox"
                checked={scaleMoney}
                onChange={(e) => setScaleMoney(e.target.checked)}
              />
              <span>{t("genScaleMoney", lang)}</span>
            </label>
          )}
        </div>
      );
    }
    const text = values[f.path] ?? "";
    const changed = f.path in overrides;
    const bad = badNumbers.includes(f);
    const unit = unitFor(f.format, lang);
    return (
      <div key={f.path} className={`gen-field${changed ? " is-changed" : ""}${bad ? " is-bad" : ""}`}>
        <label>
          <span className="gen-label">{label(f)}</span>
          <span className="gen-input">
            <input
              value={text}
              inputMode={f.format === "text" ? "text" : "decimal"}
              placeholder={f.value == null ? t("genNotSet", lang) : undefined}
              aria-label={label(f)}
              onChange={(e) => setValues((v) => ({ ...v, [f.path]: e.target.value }))}
            />
            {unit && <span className="gen-unit">{unit}</span>}
          </span>
        </label>
        {bad && f.format === "months" && <span className="gen-bad">{t("monthsRange", lang)}</span>}
        {changed && (
          <span className="gen-was">
            {t("genWas", lang)} {changeValue(f.value, lang)}
          </span>
        )}
        {!changed &&
          typeof f.value === "number" &&
          typeof previewValues.get(f.path) === "number" &&
          Math.abs((previewValues.get(f.path) as number) - f.value) > 1e-6 && (
            <span className="gen-scaled">
              → {changeValue(previewValues.get(f.path), lang)} {t("genScaledNote", lang)}
            </span>
          )}
      </div>
    );
  }

  return (
    <div className="modal-backdrop" onMouseDown={(e) => e.target === e.currentTarget && !busy && onClose()}>
      <div
        className="modal panel"
        role="dialog"
        aria-modal="true"
        aria-labelledby="gen-dialog-title"
        tabIndex={-1}
        ref={dialogRef}
      >
        <header className="modal-head">
          <div>
            <p className="eyebrow">{regenerate ? t("regenerate", lang) : t("generatePreset", lang)}</p>
            <h2 id="gen-dialog-title">{title}</h2>
            <p className="muted small">{t("genDialogHint", lang)}</p>
          </div>
          <button type="button" className="btn btn-ghost btn-small" onClick={onClose} disabled={busy}>
            ✕
          </button>
        </header>

        {loadError && <div className="error-banner">{loadError}</div>}

        <div className="modal-body">
          <section className="gen-run-row">
            <label>
              <span className="gen-label">{t("seed", lang)}</span>
              <span className="gen-input">
                <input
                  value={seedText}
                  type="number"
                  min={SEED_MIN}
                  max={SEED_MAX}
                  step={1}
                  inputMode="numeric"
                  aria-label={t("seed", lang)}
                  onChange={(e) => setSeedText(e.target.value)}
                />
                <button
                  type="button"
                  className="btn btn-ghost btn-small"
                  title={t("genRandomSeed", lang)}
                  onClick={() => setSeedText(String(randomSeed()))}
                >
                  🎲
                </button>
              </span>
              <span className={`field-hint${seedOk ? "" : " warn-hint"}`}>
                {seedOk ? t("seedHint", lang) : t("seedInvalid", lang)}
              </span>
            </label>
            <label>
              <span className="gen-label">{t("language", lang)}</span>
              <select value={language} onChange={(e) => setLanguage(e.target.value as Lang)}>
                <option value="fi">FI</option>
                <option value="en">EN</option>
              </select>
            </label>
            <label className="check-row gen-compare">
              <input
                type="checkbox"
                checked={compareModels}
                onChange={(e) => setCompareModels(e.target.checked)}
              />
              <span>
                {t("genCompareModels", lang)}
                <span className="field-hint">{t("genCompareModelsHint", lang)}</span>
              </span>
            </label>
            {compareModels && (
              <JudgeChoice lang={lang} value={judgeChoice} onChange={setJudgeChoice} />
            )}
            <AdvancedOutput lang={lang} value={output} onChange={setOutput} />
          </section>

          {!fields.length && !loadError && <p className="muted">{t("loading", lang)}</p>}

          {groups.map((g) => {
            const list = fields.filter((f) => groupOf(f) === g.key);
            if (!list.length) return null;
            return (
              <section key={g.key} className="gen-group">
                <h3>{g.title}</h3>
                <div className="gen-grid">{list.map(fieldInput)}</div>
              </section>
            );
          })}

          <section className={`gen-preview${previewError || unmet.length ? " is-warn" : ""}`} aria-live="polite">
            <h3>
              {t("genPreview", lang)}
              {previewBusy && <span className="muted small"> · {t("loading", lang)}</span>}
            </h3>
            {previewError && <p className="warn-hint">{previewError}</p>}
            {preview && !previewError && (
              <>
                <div className="gen-kpis">
                  <div>
                    <span>{t("genEndingCash", lang)}</span>
                    <strong>{fmtEur(preview.ending_cash_eur, lang)}</strong>
                  </div>
                  <div>
                    <span>{t("genLowestWeek", lang)}</span>
                    <strong>
                      {preview.lowest_projection ? fmtEur(preview.lowest_projection.balance, lang) : "—"}
                    </strong>
                  </div>
                  <div>
                    <span>{t("genFirstNegative", lang)}</span>
                    <strong>
                      {preview.first_negative_projection
                        ? `${t("week", lang)} ${preview.first_negative_projection.week}`
                        : t("genNever", lang)}
                    </strong>
                  </div>
                  <div>
                    <span>{t("genChecks", lang)}</span>
                    <strong className={preview.checks_ok ? "ok-text" : "bad-text"}>
                      {preview.checks_ok ? "✓" : "✗"}
                    </strong>
                  </div>
                </div>
                <ul className="gen-expect">
                  {preview.expectations.map((e) => (
                    <li key={e.en} className={e.met ? "met" : "unmet"}>
                      <span aria-hidden>{e.met ? "✓" : "✗"}</span> {lang === "fi" ? e.fi : e.en}
                    </li>
                  ))}
                </ul>
                {unmet.length > 0 && <p className="warn-hint">{t("genUnmetNote", lang)}</p>}
                {preview.problems.length > 0 && (
                  <ul className="gen-problems">
                    {(preview.problem_titles?.map((p) => (lang === "fi" ? p.fi : p.en)) ?? preview.problems).map((p) => (
                      <li key={p}>{p}</li>
                    ))}
                  </ul>
                )}
              </>
            )}
          </section>
        </div>

        {error && <div className="error-banner">{error}</div>}

        <footer className="modal-foot">
          <span className="muted small">
            {changedCount
              ? t("genChangedCount", lang).replace("{count}", String(changedCount))
              : t("genNothingChanged", lang)}
            {regenerate && ` ${t("genKeepsOld", lang)}`}
          </span>
          <div className="row-actions">
            <button type="button" className="btn btn-ghost" onClick={reset} disabled={busy}>
              {t("genReset", lang)}
            </button>
            <button type="button" className="btn btn-ghost" onClick={onClose} disabled={busy}>
              {t("cancel", lang)}
            </button>
            <button
              type="button"
              className="btn btn-primary"
              onClick={onGenerate}
              disabled={busy || !seedOk || badNumbers.length > 0 || !fields.length || (sizeChoice === "custom" && !customSize.trim())}
            >
              {busy ? t("startingBackground", lang) : regenerate ? t("regenerate", lang) : t("generatePreset", lang)}
            </button>
          </div>
        </footer>
      </div>
    </div>
  );
}
