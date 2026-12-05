import { useEffect, useState } from "react";
import * as api from "../api";
import { t } from "../i18n";

export type Depth = "quick" | "full";
export type Languages = "scenario" | "both";

type Props = {
  lang: "fi" | "en";
  disabled?: boolean;
  selected: string[];
  onSelected: (models: string[]) => void;
  depth: Depth;
  onDepth: (depth: Depth) => void;
  languages?: Languages;
  onLanguages?: (languages: Languages) => void;
  reference?: boolean;
  onReference?: (reference: boolean) => void;
};

/** Installed models grouped by size and purpose, plus a quick / full choice. */
export function ModelPicker({
  lang,
  disabled,
  selected,
  onSelected,
  depth,
  onDepth,
  languages = "scenario",
  onLanguages,
  reference = false,
  onReference,
}: Props) {
  const [data, setData] = useState<api.InstalledModels | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let cancelled = false;
    Promise.all([api.getInstalledModels(), api.getLineup().catch(() => null)])
      .then(([installed, lineup]) => {
        if (cancelled) return;
        setData(installed);
        if (selected.length === 0) {
          const names = new Set(installed.models.map((m) => m.model));
          const picked = (lineup?.lineup ?? [])
            .map((item) => item.model)
            .filter((name) => names.has(name));
          if (picked.length) onSelected(picked);
        }
      })
      .catch((err: unknown) => {
        if (!cancelled) setError(err instanceof Error ? err.message : "Error");
      });
    return () => {
      cancelled = true;
    };
    // Load once; the parent keeps the choice.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  function toggle(model: string, on: boolean) {
    onSelected(on ? [...selected, model] : selected.filter((name) => name !== model));
  }

  if (error) return <p className="error-banner">{error}</p>;
  if (!data) return <p className="muted">{t("loading", lang)}</p>;
  if (!data.server_reachable) return <p className="muted">{t("modelServerDown", lang)}</p>;

  return (
    <fieldset className="model-picker" disabled={disabled}>
      <legend>{t("pickModelsTitle", lang)}</legend>
      <p className="muted">{t("pickModelsHelp", lang)}</p>
      {data.groups.map((group) => {
        const models = data.models.filter((m) => m.group === group.group);
        if (!models.length) return null;
        return (
          <div key={group.group} className="model-group">
            <strong>{lang === "fi" ? group.label_fi : group.label_en}</strong>
            {models.map((m) => (
              <label key={m.model} className="check-row">
                <input
                  type="checkbox"
                  checked={selected.includes(m.model)}
                  onChange={(event) => toggle(m.model, event.target.checked)}
                />
                {m.model}
                {m.disk_gb != null && (
                  <span className="muted">
                    {" "}
                    · {m.disk_gb.toLocaleString(lang === "fi" ? "fi-FI" : "en-GB")} GB
                  </span>
                )}
              </label>
            ))}
          </div>
        );
      })}
      <div className="model-group">
        <strong>{t("depthTitle", lang)}</strong>
        <label className="check-row">
          <input
            type="radio"
            name="depth"
            checked={depth === "quick"}
            onChange={() => onDepth("quick")}
          />
          {t("depthQuick", lang)}
        </label>
        <label className="check-row">
          <input
            type="radio"
            name="depth"
            checked={depth === "full"}
            onChange={() => onDepth("full")}
          />
          {t("depthFull", lang)}
        </label>
      </div>
      {onLanguages && (
        <div className="model-group">
          <strong>{t("languagesTitle", lang)}</strong>
          <label className="check-row">
            <input
              type="radio"
              name="languages"
              checked={languages === "scenario"}
              onChange={() => onLanguages("scenario")}
            />
            {t("languagesScenario", lang)}
          </label>
          <label className="check-row">
            <input
              type="radio"
              name="languages"
              checked={languages === "both"}
              onChange={() => onLanguages("both")}
            />
            {t("languagesBoth", lang)}
          </label>
        </div>
      )}
      {onReference && (
        <div className="model-group">
          <strong>{t("referenceTitle", lang)}</strong>
          <label className="check-row">
            <input
              type="checkbox"
              checked={reference}
              onChange={(e) => onReference(e.target.checked)}
            />
            {t("referenceToggle", lang)}
          </label>
          <span className="field-hint">{t("referenceHint", lang)}</span>
        </div>
      )}
    </fieldset>
  );
}
