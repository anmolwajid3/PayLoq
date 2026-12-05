import { useMemo, useState } from "react";
import * as api from "../api";
import type { CostSettings, ScorecardBoard } from "../api";
import { t, type MsgKey } from "../i18n";

type NumberKey = Exclude<keyof CostSettings, "licence_eur_per_year">;

const FIELDS: { key: NumberKey; label: MsgKey; unit: MsgKey | null; symbol?: string }[] = [
  { key: "hardware_price_eur", label: "costHardwarePrice", unit: null, symbol: "€" },
  { key: "hardware_years", label: "costHardwareYears", unit: "costUnitYears" },
  { key: "power_watts", label: "costPower", unit: null, symbol: "W" },
  { key: "electricity_eur_per_kwh", label: "costElectricity", unit: null, symbol: "€/kWh" },
  { key: "upkeep_hours_per_year", label: "costUpkeepHours", unit: "costUnitHoursYear" },
  { key: "upkeep_eur_per_hour", label: "costUpkeepRate", unit: null, symbol: "€/h" },
  { key: "runs_per_year", label: "costRunsPerYear", unit: "costUnitRunsYear" },
];

function asText(value: number | undefined): string {
  return value == null ? "" : String(value);
}

function toNumber(text: string): number | null {
  const cleaned = text.trim().replace(/\s/g, "").replace(",", ".");
  if (cleaned === "") return null;
  const number = Number(cleaned);
  return Number.isFinite(number) && number >= 0 ? number : null;
}

/**
 * Cost inputs for cost-effectiveness, including licence fees for paid local models.
 * Give it a ``key`` that changes with ``settings`` so it starts again from saved values.
 */
export function CostPanel({
  lang,
  settings,
  models,
  onSaved,
}: {
  lang: "fi" | "en";
  settings: CostSettings | undefined;
  models: string[];
  onSaved: (board: ScorecardBoard) => void;
}) {
  const [values, setValues] = useState<Record<string, string>>(() => {
    const next: Record<string, string> = {};
    for (const field of FIELDS) next[field.key] = asText(settings?.[field.key]);
    return next;
  });
  const [licences, setLicences] = useState<Record<string, string>>(() => {
    const fees: Record<string, string> = {};
    for (const [model, fee] of Object.entries(settings?.licence_eur_per_year ?? {})) {
      fees[model] = asText(fee);
    }
    return fees;
  });
  const [newModel, setNewModel] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [saved, setSaved] = useState(false);

  const licenceModels = useMemo(() => {
    const names = new Set<string>(models);
    for (const name of Object.keys(licences)) names.add(name);
    return [...names].sort();
  }, [models, licences]);

  const bad = FIELDS.filter((field) => toNumber(values[field.key] ?? "") === null).map((f) => f.key);
  const badLicence = Object.entries(licences).some(
    ([, fee]) => fee.trim() !== "" && toNumber(fee) === null,
  );

  async function onSave() {
    setBusy(true);
    setError(null);
    setSaved(false);
    try {
      const body: Partial<CostSettings> = {};
      for (const field of FIELDS) {
        const number = toNumber(values[field.key] ?? "");
        if (number !== null) body[field.key] = number;
      }
      const fees: Record<string, number> = {};
      for (const [model, fee] of Object.entries(licences)) {
        const number = toNumber(fee);
        if (number !== null && number > 0) fees[model] = number;
      }
      body.licence_eur_per_year = fees;
      onSaved(await api.saveCostSettings(body));
      setSaved(true);
    } catch (err: unknown) {
      setError(err instanceof Error ? err.message : "Error");
    } finally {
      setBusy(false);
    }
  }

  function addModel() {
    const name = newModel.trim();
    if (!name) return;
    setLicences((current) => ({ ...current, [name]: current[name] ?? "" }));
    setNewModel("");
  }

  return (
    <details className="cost-panel">
      <summary>{t("costPanelTitle", lang)}</summary>
      <p className="muted">{t("costPanelHint", lang)}</p>
      {error && <div className="error-banner">{error}</div>}
      <div className="cost-grid">
        {FIELDS.map((field) => (
          <label key={field.key} className={bad.includes(field.key) ? "is-bad" : undefined}>
            <span className="gen-label">{t(field.label, lang)}</span>
            <span className="gen-input">
              <input
                inputMode="decimal"
                value={values[field.key] ?? ""}
                aria-label={t(field.label, lang)}
                onChange={(e) => setValues((v) => ({ ...v, [field.key]: e.target.value }))}
              />
              <span className="gen-unit">
                {field.unit ? t(field.unit, lang) : field.symbol}
              </span>
            </span>
          </label>
        ))}
      </div>
      <h3>{t("costLicenceTitle", lang)}</h3>
      <p className="muted">{t("costLicenceHint", lang)}</p>
      <div className="cost-grid">
        {licenceModels.map((model) => (
          <label key={model}>
            <span className="gen-label model-tag">{model}</span>
            <span className="gen-input">
              <input
                inputMode="decimal"
                placeholder="0"
                value={licences[model] ?? ""}
                aria-label={`${t("costLicenceTitle", lang)}: ${model}`}
                onChange={(e) => setLicences((v) => ({ ...v, [model]: e.target.value }))}
              />
              <span className="gen-unit">{t("costUnitEurYear", lang)}</span>
            </span>
          </label>
        ))}
      </div>
      <div className="row-actions">
        <input
          value={newModel}
          placeholder={t("costAddModelPlaceholder", lang)}
          aria-label={t("costAddModelPlaceholder", lang)}
          onChange={(e) => setNewModel(e.target.value)}
          onKeyDown={(e) => {
            if (e.key === "Enter") {
              e.preventDefault();
              addModel();
            }
          }}
        />
        <button type="button" className="btn btn-ghost btn-small" onClick={addModel}>
          {t("costAddModel", lang)}
        </button>
      </div>
      <div className="row-actions">
        <button
          type="button"
          className="btn btn-small btn-primary"
          disabled={busy || bad.length > 0 || badLicence}
          onClick={() => {
            void onSave();
          }}
        >
          {t("costSave", lang)}
        </button>
        {saved && <span className="muted">{t("costSaved", lang)}</span>}
      </div>
    </details>
  );
}
