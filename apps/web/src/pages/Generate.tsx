import { useEffect, useState, type FormEvent } from "react";
import { useLocation, useNavigate } from "react-router-dom";
import * as api from "../api";
import type { OllamaModel, Run } from "../api";
import { useAuth } from "../auth";
import { t } from "../i18n";

const FI_DESC_PLACEHOLDER =
  "Pieni konepaja, kassa on kriittinen kolmen viikon päästä.";
const EN_DESC_PLACEHOLDER =
  "Small machine shop; cash is critical within three weeks.";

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
  const [industry, setIndustry] = useState("");
  const [sizeChoice, setSizeChoice] = useState<SizeChoice>("small");
  const [customSize, setCustomSize] = useState("");
  const [seedText, setSeedText] = useState("42");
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
    if (typeof fromRun.seed === "number") setSeedText(String(fromRun.seed));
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
    if (!Number.isInteger(months) || months < 1 || months > 60) {
      setError(t("monthsRange", lang));
      return;
    }
    const seed = Number(seedText.trim());
    if (!seedText.trim() || !Number.isInteger(seed)) {
      setError(t("seedInvalid", lang));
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
        compare: false,
        background: true,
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

  return (
    <div>
      <div className="section-head">
        <div>
          <h1>{t("fromText", lang)}</h1>
          <p className="muted">{t("fromTextHint", lang)}</p>
        </div>
      </div>
      {error && <div className="error-banner">{error}</div>}
      <form className="form" onSubmit={onSubmit}>
        <label>
          {t("description", lang)}
          <textarea
            value={text}
            onChange={(e) => setText(e.target.value)}
            placeholder={descPlaceholder}
            required
          />
          <span className="field-hint">{t("descriptionHint", lang)}</span>
        </label>
        <label>
          {t("ollamaModel", lang)}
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
          <span className="field-hint">{t("llmHint", lang)}</span>
          {!loadingModels && (!modelsAvailable || models.length === 0) && (
            <span className="field-hint warn-hint">
              {modelsError
                ? `${t("ollamaUnavailable", lang)}: ${modelsError}`
                : t("ollamaUnavailable", lang)}
              {recommended.length > 0 && (
                <>
                  {" "}
                  {t("pullHint", lang)}:{" "}
                  <code>{recommended.slice(0, 3).join(", ")}</code>
                </>
              )}
            </span>
          )}
        </label>
        <p className="field-hint">{t("packSectionHint", lang)}</p>
        <div className="form-grid">
        <label>
          {t("language", lang)}
          <select value={language} onChange={(e) => setLanguage(e.target.value as "fi" | "en")}>
            <option value="fi">FI</option>
            <option value="en">EN</option>
          </select>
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
            min={1}
            max={60}
            step={1}
            value={months}
            onChange={(e) => setMonths(Number(e.target.value))}
          />
          <span className="field-hint">{t("monthsHint", lang)}</span>
        </label>
        <label>
          {t("seed", lang)}
          <input
            type="text"
            inputMode="numeric"
            value={seedText}
            onChange={(e) => setSeedText(e.target.value)}
            aria-label={t("seed", lang)}
          />
          <span className="field-hint">{t("seedHint", lang)}</span>
        </label>
        </div>
        <button
          className="btn btn-primary"
          type="submit"
          disabled={busy || !text.trim() || !model || models.length === 0 || !companySize.trim()}
        >
          {busy ? t("startingBackground", lang) : t("runGenerate", lang)}
        </button>
      </form>
    </div>
  );
}
