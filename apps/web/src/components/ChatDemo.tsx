import { useCallback, useEffect, useRef, useState } from "react";
import * as api from "../api";
import type { ChatLogEntry, ChatPreset } from "../api";
import type { Lang } from "../i18n";
import { t } from "../i18n";
import { fmtEur } from "../lib/format";
import { formatLlmLabel } from "../lib/llmLabel";
import { Markdown } from "./Markdown";

type Props = {
  runId: number;
  lang: Lang;
  /** Benchmark recommendation (pack comparison, scenario pin or scorecard leader). */
  recommendedModel?: string | null;
  /** Configured model, offered as a visible override when there is no recommendation. */
  defaultModel?: string | null;
  /** Wide sidebar (the run page gives the conversation more room). */
  wide?: boolean;
  onToggleWide?: () => void;
};


const PRESET_META: Record<string, { icon: string; sparkKeys: string[] }> = {
  cash_drop: {
    icon: "↓",
    sparkKeys: [
      "balance_history_change",
      "mom_cash_change",
      "special_investment_eur",
      "largest_weekly_cash_drops",
    ],
  },
  cash_negative: {
    icon: "⚠",
    sparkKeys: [
      "first_negative_date",
      "first_negative_balance",
      "first_negative_projection_week",
      "first_negative_projection_balance",
    ],
  },
  largest_weekly_drop: {
    icon: "↓",
    sparkKeys: ["largest_weekly_cash_drops", "balance_history_change"],
  },
  mom_cash: {
    icon: "↔",
    sparkKeys: ["mom_cash_change", "cash_end", "cash_prev_month"],
  },
  special_investment: {
    icon: "€",
    sparkKeys: ["special_investment_eur", "balance_history_change", "cash_end"],
  },
  overdue_sales: {
    icon: "!",
    sparkKeys: ["overdue_sales_sum", "open_sales_sum", "receivables"],
  },
  open_purchases: {
    icon: "↑",
    sparkKeys: ["open_purchase_sum", "payables"],
  },
  open_sales: {
    icon: "↗",
    sparkKeys: ["open_sales_sum", "receivables", "overdue_sales_sum"],
  },
  target_cash: {
    icon: "◎",
    sparkKeys: ["cash_end", "target_cash_at_end_eur"],
  },
  revenue_mom: {
    icon: "%",
    sparkKeys: ["mom_revenue_change", "revenue_last", "revenue_prev"],
  },
  projection_week1: {
    icon: "→",
    sparkKeys: ["projection_week_1_balance", "first_negative_date"],
  },
  net_result: {
    icon: "=",
    sparkKeys: ["net_result_last", "revenue_last", "cash_end"],
  },
};

const PLAIN_FIGURE_LABELS: Record<string, { en: string; fi: string }> = {
  balance_history_change: { en: "Cash change", fi: "Kassan muutos" },
  mom_cash_change: { en: "Change from last month", fi: "Muutos edellisestä kuukaudesta" },
  special_investment_eur: { en: "Special investment", fi: "Erikoisinvestointi" },
  cash_end: { en: "Cash at period end", fi: "Kauden lopun kassa" },
  cash_prev_month: { en: "Previous month cash", fi: "Edellisen kuukauden kassa" },
  first_negative_date: { en: "Date", fi: "Päivä" },
  first_negative_balance: { en: "Balance", fi: "Saldo" },
  first_negative_projection_week: { en: "Week", fi: "Viikko" },
  first_negative_projection_balance: { en: "Balance", fi: "Saldo" },
  overdue_sales_sum: { en: "Overdue sales", fi: "Erääntyneet myynnit" },
  open_sales_sum: { en: "Open sales", fi: "Avoimet myynnit" },
  open_purchase_sum: { en: "Open purchases", fi: "Avoimet ostot" },
  receivables: { en: "Receivables", fi: "Myyntisaamiset" },
  payables: { en: "Payables", fi: "Ostovelat" },
  target_cash_at_end_eur: { en: "Target cash", fi: "Kassatavoite" },
  mom_revenue_change: { en: "Revenue change", fi: "Liikevaihdon muutos" },
  revenue_last: { en: "Latest revenue", fi: "Viimeisin liikevaihto" },
  revenue_prev: { en: "Previous revenue", fi: "Edellinen liikevaihto" },
  projection_week_1_balance: { en: "Week 1 balance", fi: "Viikon 1 saldo" },
  net_result_last: { en: "Net result", fi: "Nettotulos" },
};

function plainFigureLabel(key: string, lang: Lang): string {
  return PLAIN_FIGURE_LABELS[key]?.[lang] ?? (lang === "fi" ? "Luku" : "Figure");
}

function sparkValues(
  figures: Record<string, unknown>,
  keys: string[],
  lang: Lang,
): { label: string; value: string }[] {
  const out: { label: string; value: string }[] = [];
  for (const key of keys) {
    const v = figures[key];
    if (v == null) continue;
    if (typeof v === "number") {
      const isMoney =
        key.includes("cash") ||
        key.includes("balance") ||
        key.includes("investment") ||
        key.includes("eur") ||
        key.includes("sales") ||
        key.includes("purchase") ||
        key.includes("receiv") ||
        key.includes("payab") ||
        key.includes("result") ||
        key.includes("revenue");
      out.push({
        label: plainFigureLabel(key, lang),
        value: isMoney ? fmtEur(v, lang) : String(v),
      });
    } else if (typeof v === "string") {
      out.push({ label: plainFigureLabel(key, lang), value: String(v) });
    } else if (Array.isArray(v) && v.length > 0 && key === "largest_weekly_cash_drops") {
      const top = v[0] as { delta?: number; to_date?: string };
      if (typeof top?.delta === "number") {
        out.push({
          label: lang === "fi" ? "suurin viikkomuutos" : "largest weekly drop",
          value: `${fmtEur(top.delta, lang)}${top.to_date ? ` → ${top.to_date}` : ""}`,
        });
      }
    }
    if (out.length >= 3) break;
  }
  return out;
}

function fmtTime(iso: string, lang: Lang): string {
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return "";
  return d.toLocaleString(lang === "fi" ? "fi-FI" : "en-GB", {
    day: "numeric",
    month: "numeric",
    hour: "2-digit",
    minute: "2-digit",
  });
}

function statusLabel(status: ChatLogEntry["status"], lang: Lang): string {
  if (status === "answered") return t("chatStatusAnswered", lang);
  if (status === "withheld") return t("chatStatusWithheld", lang);
  return t("chatStatusFailed", lang);
}

function ChatTurn({
  entry,
  index,
  lang,
  expanded,
  onToggleFigures,
}: {
  entry: ChatLogEntry;
  index: number;
  lang: Lang;
  expanded: boolean;
  onToggleFigures: () => void;
}) {
  const figures = entry.figures ?? {};
  const meta = entry.preset ? PRESET_META[entry.preset] : null;
  const sparks = sparkValues(
    figures,
    meta ? meta.sparkKeys : ["special_investment_eur", "cash_end", "balance_history_change"],
    lang,
  );
  const model = formatLlmLabel(entry.llm_adapter ?? "ollama", entry.llm_model ?? null);
  return (
    <article className={`chat-turn chat-turn-${entry.status}`}>
      <div className="chat-bubble chat-bubble-user">
        <div className="chat-turn-meta">
          <span className="chat-turn-number">Q{index + 1}</span>
          {entry.preset ? (
            <span className="chat-chip chat-chip-preset">
              <span className="chat-chip-icon" aria-hidden>
                {meta?.icon || "?"}
              </span>
              {t("presetUsed", lang)}
            </span>
          ) : (
            <span className="chat-chip chat-chip-custom">
              <span className="chat-chip-icon" aria-hidden>
                ✎
              </span>
              {t("customUsed", lang)}
            </span>
          )}
          <time dateTime={entry.at}>{fmtTime(entry.at, lang)}</time>
        </div>
        <p className="chat-question">{entry.question}</p>
      </div>
      <div className="chat-bubble chat-bubble-assistant">
        <div className="chat-turn-meta">
          <span className={`chat-status chat-status-${entry.status}`}>
            {statusLabel(entry.status, lang)}
          </span>
          {model && (
            <span className="chat-model-tag">
              {t("chatAnsweredBy", lang)}: <strong>{model}</strong>
              {entry.model_override ? ` · ${t("chatOverrideActive", lang)}` : ""}
            </span>
          )}
        </div>
        {entry.status === "answered" && entry.answer ? (
          <Markdown className="chat-answer" text={entry.answer} />
        ) : (
          <p className="chat-reason">{entry.reason || "—"}</p>
        )}
        {entry.status === "withheld" && entry.withheld_draft && (
          <details className="chat-draft">
            <summary>{t("chatWithheldDraft", lang)}</summary>
            <p className="chat-draft-note">{t("chatWithheldDraftNote", lang)}</p>
            <p className="chat-draft-text">{entry.withheld_draft}</p>
          </details>
        )}
        {entry.fallback_note && <p className="muted chat-fallback">{entry.fallback_note}</p>}
        {sparks.length > 0 && (
          <div className="chat-sparks" aria-label={t("figureSparks", lang)}>
            {sparks.map((s) => (
              <span key={s.label} className="chat-spark">
                <span className="chat-spark-dot" aria-hidden />
                <span className="chat-spark-label">{s.label}</span>
                <strong>{s.value}</strong>
              </span>
            ))}
          </div>
        )}
        {Object.keys(figures).length > 0 && (
          <>
            <button className="btn btn-ghost btn-small" type="button" onClick={onToggleFigures}>
              {expanded ? t("hideFigures", lang) : t("showFigures", lang)}
            </button>
            {expanded && <pre className="json-view">{JSON.stringify(figures, null, 2)}</pre>}
          </>
        )}
      </div>
    </article>
  );
}

/**
 * Virtual Accountant sidebar. It answers with the benchmark recommendation. Without
 * one, the configured model is pre-filled as a visible override the user can change
 * (E-14: no silent fallback, and the model in use is always shown).
 *
 * Every question asked on the run (answered, withheld or failed) is stored by the
 * API next to the run's files, so it is the same in every tab and in the run PDF.
 */
export function ChatDemo({
  runId,
  lang,
  recommendedModel,
  defaultModel,
  wide = false,
  onToggleWide,
}: Props) {
  const [suggestions, setSuggestions] = useState<ChatPreset[]>([]);
  const [custom, setCustom] = useState("");
  const [overrideModel, setOverrideModel] = useState(() =>
    recommendedModel ? "" : (defaultModel ?? ""),
  );
  const [installed, setInstalled] = useState<string[]>([]);
  const [pending, setPending] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [log, setLog] = useState<{ runId: number; items: ChatLogEntry[] } | null>(null);
  const [expandedFigures, setExpandedFigures] = useState<string | null>(null);
  const [suggestionsBusy, setSuggestionsBusy] = useState(false);
  const threadRef = useRef<HTMLDivElement | null>(null);

  const history = log?.runId === runId ? log.items : [];
  const busy = pending !== null;

  const refresh = useCallback(async () => {
    try {
      const items = await api.getChatHistory(runId);
      setLog({ runId, items });
    } catch {
      setError(t("chatHistoryLoadFailed", lang));
    }
  }, [runId, lang]);

  useEffect(() => {
    let cancelled = false;
    api
      .getChatHistory(runId)
      .then((items) => {
        if (!cancelled) setLog({ runId, items });
      })
      .catch(() => {
        if (!cancelled) setError(t("chatHistoryLoadFailed", lang));
      });
    return () => {
      cancelled = true;
    };
  }, [runId, lang]);

  useEffect(() => {
    let cancelled = false;
    api
      .listLlmModels()
      .then((res) => {
        if (!cancelled) setInstalled(res.models.map((m) => m.name).filter(Boolean));
      })
      .catch(() => {
        if (!cancelled) setInstalled([]);
      });
    return () => {
      cancelled = true;
    };
  }, []);

  const askedCount = history.length;
  useEffect(() => {
    let cancelled = false;
    const prior = history.map((h) => h.question);
    Promise.resolve()
      .then(() => {
        if (!cancelled) setSuggestionsBusy(true);
        return api.listChatSuggestions(runId, { language: lang, prior_questions: prior, limit: 4 });
      })
      .then((rows) => {
        if (!cancelled) setSuggestions(rows);
      })
      .catch(() => {
        if (!cancelled) {
          // Fallback to static seed presets if suggestions endpoint fails.
          void api.listChatPresets(lang).then((rows) => {
            if (!cancelled) setSuggestions(rows);
          });
        }
      })
      .finally(() => {
        if (!cancelled) setSuggestionsBusy(false);
      });
    return () => {
      cancelled = true;
    };
    // Re-suggest when the number of questions changes, not on every reload of the list.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [runId, lang, askedCount]);

  useEffect(() => {
    const el = threadRef.current;
    if (el) el.scrollTop = el.scrollHeight;
  }, [askedCount, pending]);

  async function ask(opts?: { suggestion?: ChatPreset | null; freeText?: boolean }) {
    setError(null);
    const body: Parameters<typeof api.chatOnRun>[1] = { language: lang };
    const override = overrideModel.trim();
    if (override) {
      body.llm = "ollama";
      body.ollama_model = override;
    } else if (!recommendedModel) {
      setError(t("chatNoRecommendation", lang));
      return;
    }
    const suggestion = opts?.suggestion;
    const customQ = custom.trim();
    let shown: string;
    if (opts?.freeText || (!suggestion && customQ)) {
      if (!customQ) return;
      body.question = customQ;
      shown = customQ;
    } else if (suggestion) {
      if (suggestion.id === "cash_drop" || suggestion.id === "cash_negative") {
        body.preset = suggestion.id;
      } else {
        body.question = suggestion.question;
      }
      shown = suggestion.question;
    } else {
      return;
    }

    setPending(shown);
    try {
      await api.chatOnRun(runId, body);
      if (body.question) setCustom("");
    } catch (e) {
      // The API keeps the failed question too; the reason shows in the thread.
      setError(e instanceof Error ? e.message : "Error");
    } finally {
      await refresh();
      setPending(null);
    }
  }

  async function clearHistory() {
    if (!window.confirm(t("chatClearConfirm", lang))) return;
    try {
      await api.clearChatHistory(runId);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Error");
    }
    await refresh();
  }

  const override = overrideModel.trim();
  const answeringLabel = override
    ? formatLlmLabel("ollama", override)
    : recommendedModel
      ? formatLlmLabel("ollama", recommendedModel)
      : "—";
  const canAsk = Boolean(override || recommendedModel);

  return (
    <aside
      className={`run-chat-sidebar${wide ? " run-chat-sidebar-wide" : ""}`}
      aria-label={t("chatTitle", lang)}
    >
      <div className="run-chat-head">
        <div>
          <h3>
            {t("chatTitle", lang)}
            <span className="chat-count" aria-live="polite">
              {askedCount} {t(askedCount === 1 ? "chatQuestionOne" : "chatQuestionsCount", lang)}
            </span>
          </h3>
          <p className="run-chat-model">
            {override ? t("chatOverrideActive", lang) : t("chatUsesModel", lang)}:{" "}
            <strong>{answeringLabel}</strong>
          </p>
        </div>
        {onToggleWide && (
          <button
            className="btn btn-ghost btn-small chat-widen"
            type="button"
            onClick={onToggleWide}
            aria-pressed={wide}
          >
            {wide ? t("chatNarrow", lang) : t("chatWiden", lang)}
          </button>
        )}
      </div>

      <div className="chat-thread" role="log" aria-live="polite" ref={threadRef}>
        {history.length === 0 && !pending && (
          <p className="chat-empty">{t("chatEmpty", lang)}</p>
        )}
        {history.map((entry, i) => (
          <ChatTurn
            key={entry.id}
            entry={entry}
            index={i}
            lang={lang}
            expanded={expandedFigures === entry.id}
            onToggleFigures={() =>
              setExpandedFigures((cur) => (cur === entry.id ? null : entry.id))
            }
          />
        ))}
        {pending && (
          <article className="chat-turn chat-turn-pending">
            <div className="chat-bubble chat-bubble-user">
              <div className="chat-turn-meta">
                <span className="chat-turn-number">Q{history.length + 1}</span>
              </div>
              <p className="chat-question">{pending}</p>
            </div>
            <div className="chat-bubble chat-bubble-assistant">
              <p className="chat-thinking">{t("chatThinking", lang)}</p>
            </div>
          </article>
        )}
      </div>

      <div className="chat-composer">
        {error && <div className="error-banner chat-error">{error}</div>}
        <div className="preset-row" role="group" aria-label={t("suggestedQuestions", lang)}>
          <p className="muted chat-suggest-label">
            {t("suggestedQuestions", lang)}
            {suggestionsBusy ? ` · ${t("loading", lang)}` : ""}
          </p>
          {suggestions.map((p) => {
            const meta = PRESET_META[p.id];
            return (
              <button
                key={`${p.id}-${p.question}`}
                type="button"
                className="btn btn-ghost preset-chip"
                onClick={() => void ask({ suggestion: p })}
                disabled={busy || !canAsk}
                title={p.question}
              >
                <span className="chat-chip-icon" aria-hidden>
                  {meta?.icon || "?"}
                </span>
                {p.question}
              </button>
            );
          })}
        </div>

        <div className="chat-input-row">
          <input
            type="text"
            value={custom}
            onChange={(e) => setCustom(e.target.value)}
            aria-label={t("customQuestion", lang)}
            placeholder={lang === "fi" ? "Esim. Miksi kassa laski?" : "e.g. Why did cash drop?"}
            onKeyDown={(e) => {
              if (e.key === "Enter" && !busy && custom.trim() && canAsk) {
                e.preventDefault();
                void ask({ freeText: true });
              }
            }}
          />
          <button
            className="btn btn-primary"
            type="button"
            onClick={() => void ask({ freeText: true })}
            disabled={busy || !custom.trim() || !canAsk}
          >
            {busy ? t("loading", lang) : t("ask", lang)}
          </button>
        </div>

        <details className="chat-settings" open={!canAsk}>
          <summary>
            {t("chatModelSettings", lang)} · {t("chatRecommendation", lang)}:{" "}
            {recommendedModel || "—"}
          </summary>
          <p className="muted chat-sidebar-hint">{t("chatHint", lang)}</p>
          {!recommendedModel && (
            <p className="muted chat-sidebar-hint">
              {override ? t("chatNoRecommendationPick", lang) : t("chatNoRecommendation", lang)}
            </p>
          )}
          <label className="chat-custom-label">
            {recommendedModel ? t("chatOverride", lang) : t("chatPickModel", lang)}
            <div className="chat-input-row">
              <input
                type="text"
                list={`chat-models-${runId}`}
                value={overrideModel}
                onChange={(e) => setOverrideModel(e.target.value)}
                placeholder={recommendedModel || (lang === "fi" ? "mallin nimi" : "model name")}
              />
              {recommendedModel && override && (
                <button
                  className="btn btn-ghost btn-small"
                  type="button"
                  onClick={() => setOverrideModel("")}
                >
                  {t("chatUseRecommendation", lang)}
                </button>
              )}
            </div>
            <datalist id={`chat-models-${runId}`}>
              {installed.map((name) => (
                <option key={name} value={name} />
              ))}
            </datalist>
          </label>
          {history.length > 0 && (
            <button className="btn btn-ghost btn-small" type="button" onClick={clearHistory}>
              {t("clearChat", lang)}
            </button>
          )}
        </details>
      </div>
    </aside>
  );
}
