import { useEffect, useState, type FormEvent } from "react";
import { useLocation, useNavigate } from "react-router-dom";
import * as api from "../api";
import type { OllamaModel, Run } from "../api";
import { useAuth } from "../auth";
import { t } from "../i18n";
import {
  MONTHS_MAX,
  MONTHS_MIN,
  SEED_MAX,
  SEED_MIN,
  parseSeed,
  randomSeed,
  startSeed,
} from "../lib/seed";
import { AdvancedOutput } from "../components/AdvancedOutput";
import { DEFAULT_OUTPUT, outputRequest, outputValid } from "../lib/outputOptions";
import { JudgeChoice } from "../components/JudgeChoice";

const FI_DESC_PLACEHOLDER =
  "Pieni konepaja, kassa on kriittinen kolmen viikon päästä.";
const EN_DESC_PLACEHOLDER =
  "Small machine shop; cash is critical within three weeks.";

const FI_EXAMPLES = [
  "Pieni leipomo, myynti kasvaa tasaisesti ja kassa on vahva.",
  "Keskikokoinen konepaja, asiakkaat maksavat myöhässä ja kassa hupenee.",
  "Hotelli, jonka myynti on kausiluonteista; kassa on tiukoilla talvella.",
];
const EN_EXAMPLES = [
  "Small bakery; sales grow steadily and cash is strong.",
  "Medium machine shop; customers pay late and cash is running down.",
  "Seasonal hotel; cash gets tight over the winter.",
];

type SizeChoice = "small" | "medium" | "large" | "custom";

function sizeChoiceFor(value: string): SizeChoice {
  if (value === "small" || value === "medium" || value === "large") return value;
  return value ? "custom" : "small";
}

export function GeneratePage() {
  const { lang } = useAuth();
  const navigate = useNavigate();
  const location = useLocation();
  const fromRun = (location.state as { fromRun?: Run } | null)?.fromRun;
  const [text, setText] = useState("");
  const [models, setModels] = useState<OllamaModel[]>([]);
  const [modelsAvailable, setModelsAvailable] = useState(false);
  const [modelsError, setModelsError] = useState<string | null>(null);
  const [recommended, setRecommended] = useState<string[]>([]);
  const [model, setModel] = useState("");
  const [language, setLanguage] = useState<"fi" | "en">(lang);
  const [months, setMonths] = useState(12);
  const [output, setOutput] = useState(DEFAULT_OUTPUT);
  const [industry, setIndustry] = useState("");
  const [sizeChoice, setSizeChoice] = useState<SizeChoice>("small");
  const [customSize, setCustomSize] = useState("");
  const [seedText, setSeedText] = useState("42");
  const [compareModels, setCompareModels] = useState(true);
  const [judgeChoice, setJudgeChoice] = useState<boolean | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [loadingModels, setLoadingModels] = useState(true);

  useEffect(() => {
    setLanguage(lang);
  }, [lang]);

  useEffect(() => {
    if (!fromRun) return;
    const opts = (fromRun.pack_summary?.options || {}) as Record<string, unknown>;
    const params = (fromRun.pack_summary?.parameters || {}) as Record<string, unknown>;
    const desc =
      fromRun.from_text ||
      fromRun.pack_summary?.description?.en ||
      fromRun.pack_summary?.description?.fi ||
      "";
    setText(desc);
    if (fromRun.llm_model) setModel(fromRun.llm_model);
    const langOpt = String(opts.language || fromRun.pack_summary?.language || lang);
    if (langOpt === "fi" || langOpt === "en") setLanguage(langOpt);
    if (typeof opts.months === "number") setMonths(opts.months);
    if (typeof opts.industry === "string") setIndustry(opts.industry);
    const size =
      (typeof opts.company_size === "string" && opts.company_size) ||
      (typeof params.company_size === "string" && params.company_size) ||
      "";
    if (size) {
      const choice = sizeChoiceFor(size);
      setSizeChoice(choice);
      if (choice === "custom") setCustomSize(size);
    }
    if (typeof fromRun.seed === "number") setSeedText(String(startSeed(fromRun.seed)));
  }, [fromRun, lang]);

  useEffect(() => {
    setLoadingModels(true);
    api
      .listLlmModels()
      .then((res) => {
        setModels(res.models);
        setModelsAvailable(res.available);
        setModelsError(res.error);
        setRecommended(res.recommended || []);
        const names = res.models.map((m) => m.name);
        const preferred =
          names.find((n) => n === "qwen2.5:7b" || n.startsWith("qwen2.5:7b")) ||
          names.find((n) => n.includes("qwen2.5:7b")) ||
          names.find((n) => n.includes("qwen2.5:3b")) ||
          names[0] ||
          "";
        setModel(preferred);
      })
      .catch((e) => {
        setModels([]);
        setModelsAvailable(false);
        setModelsError(e instanceof Error ? e.message : "Error");
      })
      .finally(() => setLoadingModels(false));
  }, []);

  const companySize = sizeChoice === "custom" ? customSize.trim() : sizeChoice;

  async function onSubmit(e: FormEvent) {
    e.preventDefault();
    if (!model) {
      setError(
        lang === "fi"
          ? "Valitse paikallinen Ollama-malli. Lataa malli: docker compose --profile ollama …"
          : "Pick a local Ollama model. Pull one with docker compose --profile ollama …",
      );
      return;
    }
    if (!companySize.trim()) {
      setError(t("companySizeMissing", lang));
      return;
    }
    if (!Number.isInteger(months) || months < MONTHS_MIN || months > MONTHS_MAX) {
      setError(t("monthsRange", lang));
      return;
    }
    const seed = parseSeed(seedText);
    if (seed === null) {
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
      const run = await api.generateFromText({
        text: text.trim(),
        llm: "ollama",
        ollama_model: model,
        language,
        industry: industry.trim() || "unspecified",
        company_size: companySize.trim(),
        months,
        seed,
        compare: compareModels,
        judge: compareModels ? judgeChoice : false,
        background: true,
        output: outputRequest(output),
      });
      // Navigate immediately; Run detail polls progress while status is running.
      navigate(`/runs/${run.id}`);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Error");
    } finally {
      setBusy(false);
    }
  }

  const descPlaceholder = language === "en" ? EN_DESC_PLACEHOLDER : FI_DESC_PLACEHOLDER;
  const examples = language === "en" ? EN_EXAMPLES : FI_EXAMPLES;
  const modelReady = !loadingModels && modelsAvailable && models.length > 0;
  const sizeLabel =
    sizeChoice === "custom"
      ? `${customSize.trim() || "—"} ${t("employeeCount", lang).toLowerCase()}`
      : t(sizeChoice === "small" ? "sizeSmall" : sizeChoice === "medium" ? "sizeMedium" : "sizeLarge", lang);

  return (
    <div className="gen-page">
      <div className="section-head">
        <div>
          <p className="eyebrow">{t("generate", lang)}</p>
          <h1>{t("fromText", lang)}</h1>
          <p className="muted">{t("fromTextHint", lang)}</p>
        </div>
      </div>
      {error && <div className="error-banner">{error}</div>}

      <div className="gen-layout">
        <form className="form gen-form" onSubmit={onSubmit}>
          <section className="panel gen-step">
            <header className="gen-step-head">
              <span className="gen-step-no">1</span>
              <h3>{t("genStepDescribe", lang)}</h3>
            </header>
            <label>
              <span className="sr-only">{t("description", lang)}</span>
              <textarea
                value={text}
                onChange={(e) => setText(e.target.value)}
                placeholder={descPlaceholder}
                aria-label={t("description", lang)}
                rows={6}
                required
              />
            </label>
            <div className="gen-desc-foot">
              <span className="field-hint">{t("descriptionHint", lang)}</span>
              <span className="field-hint gen-count">{text.trim().length}</span>
            </div>
            <div className="gen-examples" aria-label={t("genExamples", lang)}>
              <span className="field-hint">{t("genExamples", lang)}:</span>
              {examples.map((example) => (
                <button
                  key={example}
                  type="button"
                  className="chip-button"
                  onClick={() => setText(example)}
                  title={example}
                >
                  {example.length > 48 ? `${example.slice(0, 46)}…` : example}
                </button>
              ))}
            </div>
          </section>

          <section className="panel gen-step">
            <header className="gen-step-head">
              <span className="gen-step-no">2</span>
              <h3>{t("genStepModel", lang)}</h3>
              <span className={`gen-status ${loadingModels ? "is-wait" : modelReady ? "is-ok" : "is-bad"}`}>
                {loadingModels
                  ? t("loading", lang)
                  : modelReady
                    ? t("genModelReady", lang).replace("{count}", String(models.length))
                    : t("ollamaUnavailable", lang)}
              </span>
            </header>
            <label>
              <span className="sr-only">{t("ollamaModel", lang)}</span>
              <select
                value={model}
                onChange={(e) => setModel(e.target.value)}
                aria-label={t("ollamaModel", lang)}
                disabled={loadingModels || models.length === 0}
                required
              >
                {models.length === 0 ? (
                  <option value="">{t("noModels", lang)}</option>
                ) : (
                  models.map((m) => (
                    <option key={m.name} value={m.name}>
                      {m.name}
                      {m.parameter_size ? ` (${m.parameter_size})` : ""}
                    </option>
                  ))
                )}
              </select>
            </label>
            <span className="field-hint">{t("llmHint", lang)}</span>
            {!loadingModels && !modelReady && (
              <div className="gen-model-help">
                {modelsError && <code className="gen-model-error">{modelsError}</code>}
                {recommended.length > 0 && (
                  <p className="field-hint">
                    {t("pullHint", lang)}: <code>{recommended.slice(0, 3).join(", ")}</code>
                  </p>
                )}
              </div>
            )}
          </section>

          <section className="panel gen-step">
            <header className="gen-step-head">
              <span className="gen-step-no">3</span>
              <h3>{t("genStepPack", lang)}</h3>
            </header>
            <p className="field-hint gen-step-lead">{t("packSectionHint", lang)}</p>
            <div className="form-grid gen-fields">
              <label>
                {t("language", lang)}
                <div className="segmented" role="group" aria-label={t("language", lang)}>
                  {(["fi", "en"] as const).map((code) => (
                    <button
                      key={code}
                      type="button"
                      className={language === code ? "is-active" : ""}
                      aria-pressed={language === code}
                      onClick={() => setLanguage(code)}
                    >
                      {code.toUpperCase()}
                    </button>
                  ))}
                </div>
              </label>
              <label>
                {t("industry", lang)}
                <input
                  value={industry}
                  onChange={(e) => setIndustry(e.target.value)}
                  placeholder="e.g. metal workshop, bakery, hotel"
                />
                <span className="field-hint">{t("industryHint", lang)}</span>
              </label>
              <label>
                {t("companySize", lang)}
                <select
                  value={sizeChoice}
                  aria-label={t("companySize", lang)}
                  onChange={(e) => setSizeChoice(e.target.value as SizeChoice)}
                >
                  <option value="small">{t("sizeSmall", lang)}</option>
                  <option value="medium">{t("sizeMedium", lang)}</option>
                  <option value="large">{t("sizeLarge", lang)}</option>
                  <option value="custom">{t("sizeCustom", lang)}</option>
                </select>
                <span className="field-hint">{t("companySizeHint", lang)}</span>
              </label>
              {sizeChoice === "custom" && (
                <label>
                  {t("employeeCount", lang)}
                  <input
                    value={customSize}
                    onChange={(e) => setCustomSize(e.target.value)}
                    inputMode="numeric"
                    aria-label={t("employeeCount", lang)}
                    required
                  />
                </label>
              )}
              <label>
                {t("months", lang)}
                <input
                  type="number"
                  min={MONTHS_MIN}
                  max={MONTHS_MAX}
                  step={1}
                  value={months}
                  onChange={(e) => setMonths(Number(e.target.value))}
                />
                <span className="field-hint">{t("monthsHint", lang)}</span>
              </label>
              <label>
                {t("seed", lang)}
                <span className="gen-input">
                  <input
                    type="number"
                    min={SEED_MIN}
                    max={SEED_MAX}
                    step={1}
                    inputMode="numeric"
                    value={seedText}
                    onChange={(e) => setSeedText(e.target.value)}
                    aria-label={t("seed", lang)}
                  />
                  <button
                    type="button"
                    className="btn btn-ghost btn-small"
                    title={t("genRandomSeed", lang)}
                    aria-label={t("genRandomSeed", lang)}
                    onClick={() => setSeedText(String(randomSeed()))}
                  >
                    🎲
                  </button>
                </span>
                <span className={`field-hint${parseSeed(seedText) === null ? " warn-hint" : ""}`}>
                  {parseSeed(seedText) === null ? t("seedInvalid", lang) : t("seedHint", lang)}
                </span>
              </label>
            </div>
          </section>

          <AdvancedOutput lang={lang} value={output} onChange={setOutput} />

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

          <div className="gen-submit">
            <p className="muted small">
              {[language.toUpperCase(), sizeLabel, `${months} ${t("monthsShort", lang)}`, `${t("seed", lang)} ${seedText || "—"}`].join(" · ")}
            </p>
            <button
              className="btn btn-primary"
              type="submit"
              disabled={busy || !text.trim() || !model || models.length === 0 || !companySize.trim()}
            >
              {busy ? t("startingBackground", lang) : t("runGenerate", lang)}
            </button>
          </div>
        </form>

        <aside className="panel gen-aside" aria-label={t("genHowTitle", lang)}>
          <h3>{t("genHowTitle", lang)}</h3>
          <ol className="gen-how">
            <li>{t("genHow1", lang)}</li>
            <li>{t("genHow2", lang)}</li>
            <li>{t("genHow3", lang)}</li>
            <li>{t("genHow4", lang)}</li>
          </ol>
          <p className="field-hint">{t("genHowPresets", lang)}</p>
        </aside>
      </div>
    </div>
  );
}
