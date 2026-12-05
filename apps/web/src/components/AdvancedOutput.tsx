import { t } from "../i18n";
import { OUTPUT_LIMITS, outputRequest, outputValid, type OutputChoice } from "../lib/outputOptions";

export function AdvancedOutput({
  lang,
  value,
  onChange,
}: {
  lang: "fi" | "en";
  value: OutputChoice;
  onChange: (next: OutputChoice) => void;
}) {
  const set = <K extends keyof OutputChoice>(key: K, v: OutputChoice[K]) =>
    onChange({ ...value, [key]: v });
  const changed = outputRequest(value) !== undefined;
  const range = (limits: readonly [number, number]) =>
    t("advRange", lang).replace("{min}", String(limits[0])).replace("{max}", String(limits[1]));
  return (
    <details className="gen-advanced">
      <summary>
        {t("advTitle", lang)}
        {changed ? ` · ${t("advChanged", lang)}` : ""}
      </summary>
      <p className="field-hint">{t("advHelp", lang)}</p>
      <div className="gen-grid">
        <label>
          {t("advInvoices", lang)}
          <input
            type="number"
            min={OUTPUT_LIMITS.invoices[0]}
            max={OUTPUT_LIMITS.invoices[1]}
            step={1}
            placeholder={t("advInvoicesAuto", lang)}
            value={value.invoice_count ?? ""}
            onChange={(e) =>
              set("invoice_count", e.target.value === "" ? null : Number(e.target.value))
            }
          />
          <span className="field-hint">
            {t("advInvoicesHint", lang)} {range(OUTPUT_LIMITS.invoices)}
          </span>
        </label>
        <label>
          {t("advHistory", lang)}
          <input
            type="number"
            min={OUTPUT_LIMITS.history[0]}
            max={OUTPUT_LIMITS.history[1]}
            step={1}
            value={value.history_weeks}
            onChange={(e) => set("history_weeks", Number(e.target.value))}
          />
          <span className="field-hint">{range(OUTPUT_LIMITS.history)}</span>
        </label>
        <label>
          {t("advProjection", lang)}
          <input
            type="number"
            min={OUTPUT_LIMITS.projection[0]}
            max={OUTPUT_LIMITS.projection[1]}
            step={1}
            value={value.projection_weeks}
            onChange={(e) => set("projection_weeks", Number(e.target.value))}
          />
          <span className="field-hint">
            {t("advProjectionHint", lang)} {range(OUTPUT_LIMITS.projection)}
          </span>
        </label>
        <label>
          {t("advNumberStyle", lang)}
          <select
            value={value.number_style}
            onChange={(e) => set("number_style", e.target.value as OutputChoice["number_style"])}
          >
            <option value="fi">{t("advNumberFi", lang)}</option>
            <option value="en">{t("advNumberEn", lang)}</option>
          </select>
          <span className="field-hint">{t("advNumberHint", lang)}</span>
        </label>
        <label>
          {t("advDateStyle", lang)}
          <select
            value={value.date_style}
            onChange={(e) => set("date_style", e.target.value as OutputChoice["date_style"])}
          >
            <option value="iso">2026-11-21</option>
            <option value="fi">21.11.2026</option>
            <option value="en">21/11/2026</option>
          </select>
          <span className="field-hint">{t("advDateHint", lang)}</span>
        </label>
      </div>
      <fieldset className="review-choice">
        <legend>{t("advFiles", lang)}</legend>
        <label className="check-row">
          <input type="checkbox" checked disabled />
          {t("advJson", lang)}
        </label>
        <label className="check-row">
          <input
            type="checkbox"
            checked={value.excel}
            onChange={(e) => set("excel", e.target.checked)}
          />
          Excel
        </label>
        <label className="check-row">
          <input type="checkbox" checked={value.csv} onChange={(e) => set("csv", e.target.checked)} />
          CSV
        </label>
        <label className="check-row">
          <input
            type="checkbox"
            checked={value.accounting_entries}
            onChange={(e) => set("accounting_entries", e.target.checked)}
          />
          {t("advJournal", lang)}
        </label>
      </fieldset>
      {!outputValid(value) && <p className="warn-hint">{t("advInvalid", lang)}</p>}
    </details>
  );
}
