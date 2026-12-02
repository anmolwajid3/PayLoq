import { useEffect, useState } from "react";
import * as api from "../api";
import { t } from "../i18n";

type CatalogItem = { name: string; label: string; wire_model: string };

export function JudgePanel({
  lang,
  catalog,
  wireModel,
  label,
  prompt,
  promptCustom,
  includePreferences,
  preferences,
  onSaved,
}: {
  lang: "fi" | "en";
  catalog: CatalogItem[];
  wireModel: string;
  label?: string | null;
  prompt: string;
  promptCustom: boolean;
  includePreferences: boolean;
  preferences: { text: string }[];
  onSaved: (saved: api.JudgeConfig) => void;
}) {
  const [wire, setWire] = useState(wireModel);
  const [text, setText] = useState(prompt);
  const [include, setInclude] = useState(includePreferences);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const options = catalog.length
    ? catalog
    : wireModel
      ? [{ name: wireModel, label: label || wireModel, wire_model: wireModel }]
      : [];

  useEffect(() => {
    setWire(wireModel);
    setText(prompt);
    setInclude(includePreferences);
  }, [wireModel, prompt, includePreferences]);

  async function save(body: Parameters<typeof api.saveJudgeConfig>[0]) {
    setBusy(true);
    setError(null);
    try {
      const saved = await api.saveJudgeConfig(body);
      onSaved(saved);
      setWire(saved.wire_model);
      setText(saved.prompt);
      setInclude(saved.include_preferences);
    } catch (err: unknown) {
      setError(err instanceof Error ? err.message : "Error");
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="judge-panel">
      <label>
        {t("judgeModel", lang)}
        <select
          aria-label={t("judgeModel", lang)}
          value={wire}
          disabled={busy || options.length === 0}
          onChange={(event) => {
            const next = event.target.value;
            setWire(next);
            void save({ wire_model: next });
          }}
        >
          {options.map((item) => (
            <option key={item.wire_model} value={item.wire_model}>
              {item.label}
            </option>
          ))}
        </select>
      </label>
      <details className="judge-prompt">
        <summary>{t("judgePromptTitle", lang)}</summary>
        <p className="field-hint">{t("judgePromptHint", lang)}</p>
        <textarea
          aria-label={t("judgePromptTitle", lang)}
          value={text}
          onChange={(event) => setText(event.target.value)}
          rows={8}
        />
        <div className="row-actions">
          <button
            type="button"
            className="btn btn-small"
            disabled={busy}
            onClick={() => void save({ prompt: text })}
          >
            {t("savePrompt", lang)}
          </button>
          <button
            type="button"
            className="btn btn-ghost btn-small"
            disabled={busy || !promptCustom}
            onClick={() => void save({ reset_prompt: true })}
          >
            {t("resetPrompt", lang)}
          </button>
        </div>
      </details>
      <h3>{t("findingsTitle", lang)}</h3>
      {preferences.length === 0 ? (
        <p className="muted">{t("findingsEmpty", lang)}</p>
      ) : (
        <ul className="finding-list">
          {preferences.map((item) => (
            <li key={item.text}>{item.text}</li>
          ))}
        </ul>
      )}
      <label className="check-row">
        <input
          type="checkbox"
          checked={include}
          disabled={busy}
          onChange={(event) => {
            const next = event.target.checked;
            setInclude(next);
            void save({ include_preferences: next });
          }}
        />
        {t("includeFindings", lang)}
      </label>
      {error && <div className="error-banner">{error}</div>}
    </div>
  );
}
