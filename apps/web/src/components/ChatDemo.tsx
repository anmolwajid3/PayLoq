import { useEffect, useRef, useState } from "react";
import * as api from "../api";
import type { ChatPreset, ChatResponse } from "../api";
import type { Lang } from "../i18n";
import { t } from "../i18n";
import { fmtEur } from "../lib/format";
import { formatLlmLabel } from "../lib/llmLabel";

type Props = {
  runId: number;
  lang: Lang;
  /** Benchmark recommendation (pack comparison, scenario pin or scorecard leader). */
  recommendedModel?: string | null;
  /** Configured model, offered as a visible override when there is no recommendation. */
  defaultModel?: string | null;
};

type HistoryItem = {
  id: string;
  at: string;
  kind: "preset" | "custom";
  presetId: string | null;
  question: string;
  answer: string;
  figures: Record<string, unknown>;
  llm_adapter: string;
  llm_model: string | null;
  model_source: string | null;
  model_override: boolean;
  fallback_note: string | null;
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

function historyKey(runId: number) {
  return `payloq_chat_history_${runId}`;
}

function loadHistory(runId: number): HistoryItem[] {
  try {
    const raw = sessionStorage.getItem(historyKey(runId));
    if (!raw) return [];
    const parsed = JSON.parse(raw) as HistoryItem[];
    return Array.isArray(parsed) ? parsed : [];
  } catch {
    return [];
  }
}

function saveHistory(runId: number, items: HistoryItem[]) {
  sessionStorage.setItem(historyKey(runId), JSON.stringify(items));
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

function toHistoryItem(
  res: ChatResponse,
  kind: "preset" | "custom",
  suggestionId: string | null,
): HistoryItem {
  return {
    id: `${Date.now()}-${Math.random().toString(36).slice(2, 8)}`,
    at: new Date().toISOString(),
    kind,
    presetId: res.preset || suggestionId,
    question: res.question,
    answer: res.answer,
    figures: res.figures,
    llm_adapter: res.llm_adapter,
    llm_model: res.llm_model,
    model_source: res.model_source ?? null,
    model_override: Boolean(res.model_override),
    fallback_note: res.fallback_note,
  };
}

/**
 * Virtual Accountant sidebar. It answers with the benchmark recommendation. Without
 * one, the configured model is pre-filled as a visible override the user can change
 * (E-14: no silent fallback, and the model in use is always shown).
 */
export function ChatDemo({ runId, lang, recommendedModel, defaultModel }: Props) {
  const [suggestions, setSuggestions] = useState<ChatPreset[]>([]);
  const [custom, setCustom] = useState("");
  const [overrideModel, setOverrideModel] = useState(() =>
    recommendedModel ? "" : (defaultModel ?? ""),
  );
  const [installed, setInstalled] = useState<string[]>([]);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [history, setHistory] = useState<HistoryItem[]>(() => loadHistory(runId));
  const [expandedFigures, setExpandedFigures] = useState<string | null>(null);
  const [suggestionsBusy, setSuggestionsBusy] = useState(false);
  const bottomRef = useRef<HTMLDivElement | null>(null);
  const threadRef = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    setHistory(loadHistory(runId));
  }, [runId]);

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

  useEffect(() => {
    let cancelled = false;
    setSuggestionsBusy(true);
    const prior = history.map((h) => h.question);
    api
      .listChatSuggestions(runId, { language: lang, prior_questions: prior, limit: 4 })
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
  }, [runId, lang, history]);

  useEffect(() => {
    const el = threadRef.current;
    if (el) {
      el.scrollTop = el.scrollHeight;
    } else {
      bottomRef.current?.scrollIntoView({ behavior: "smooth", block: "end" });
    }
  }, [history, busy]);

  async function ask(opts?: { suggestion?: ChatPreset | null; freeText?: boolean }) {
    setBusy(true);
    setError(null);
    try {
      const body: Parameters<typeof api.chatOnRun>[1] = { language: lang };
      const override = overrideModel.trim();
      if (override) {
        body.llm = "ollama";
        body.ollama_model = override;
      } else if (!recommendedModel) {
        throw new Error(t("chatNoRecommendation", lang));
      }
      let kind: "preset" | "custom" = "custom";
      let suggestionId: string | null = null;
      const suggestion = opts?.suggestion;
      const customQ = custom.trim();

      if (opts?.freeText || (!suggestion && customQ)) {
        if (!customQ) {
          throw new Error(
            lang === "fi" ? "Valitse ehdotus tai kirjoita oma kysymys." : "Pick a suggestion or type a question.",
          );
        }
        body.question = customQ;
        kind = "custom";
      } else if (suggestion) {
        suggestionId = suggestion.id;
        if (suggestion.id === "cash_drop" || suggestion.id === "cash_negative") {
          body.preset = suggestion.id;
          kind = "preset";
        } else {
          body.question = suggestion.question;
          kind = "custom";
        }
      } else {
        throw new Error(
          lang === "fi" ? "Valitse ehdotus tai kirjoita oma kysymys." : "Pick a suggestion or type a question.",
        );
      }

      const res = await api.chatOnRun(runId, body);
      const item = toHistoryItem(res, kind, suggestionId);
      setHistory((prev) => {
        const next = [...prev, item];
        saveHistory(runId, next);
        return next;
      });
      if (kind === "custom" || opts?.freeText) setCustom("");
    } catch (e) {
      setError(e instanceof Error ? e.message : "Error");
    } finally {
      setBusy(false);
    }
  }

  function clearHistory() {
    setHistory([]);
    sessionStorage.removeItem(historyKey(runId));
  }

  const override = overrideModel.trim();
  const answeringLabel = override
    ? formatLlmLabel("ollama", override)
    : recommendedModel
      ? formatLlmLabel("ollama", recommendedModel)
      : "—";
  const canAsk = Boolean(override || recommendedModel);

  return (
    <aside className="run-chat-sidebar" aria-label={t("chatTitle", lang)}>
      <div className="run-chat-head">
        <div>
          <h3>{t("chatTitle", lang)}</h3>
          <p className="muted run-chat-model">
            {t("chatRecommendation", lang)}:{" "}
            <strong>{recommendedModel || "—"}</strong>
          </p>
          <p className="muted run-chat-model">
            {override ? t("chatOverrideActive", lang) : t("chatUsesModel", lang)}:{" "}
            <strong>{answeringLabel}</strong>
          </p>
        </div>
      </div>

      <p className="muted chat-sidebar-hint">{t("chatHint", lang)}</p>

      <div className="chat-thread" role="log" aria-live="polite" ref={threadRef}>
        {history.length === 0 && <p className="muted chat-empty">{t("chatEmpty", lang)}</p>}
        {history.map((item) => {
          const meta = item.presetId ? PRESET_META[item.presetId] : null;
          const sparks = meta
            ? sparkValues(item.figures, meta.sparkKeys, lang)
            : sparkValues(
                item.figures,
                ["special_investment_eur", "cash_end", "balance_history_change"],
                lang,
              );
          return (
            <div key={item.id} className="chat-turn">
              <div className="chat-bubble chat-bubble-user">
                <div className="chat-chip-row">
                  {item.kind === "preset" && item.presetId ? (
                    <span className="chat-chip chat-chip-preset">
                      <span className="chat-chip-icon" aria-hidden>
                        {PRESET_META[item.presetId]?.icon || "?"}
                      </span>
                      {t("presetUsed", lang)}: {item.presetId}
                    </span>
                  ) : (
                    <span className="chat-chip chat-chip-custom">
                      <span className="chat-chip-icon" aria-hidden>
                        ✎
                      </span>
                      {t("customUsed", lang)}
                    </span>
                  )}
                </div>
                <p>{item.question}</p>
              </div>
              <div className="chat-bubble chat-bubble-assistant">
                <p className="muted run-chat-model">
                  {t("chatAnsweredBy", lang)}:{" "}
                  <strong>
                    {formatLlmLabel(item.llm_adapter, item.llm_model) || "—"}
                  </strong>
                  {item.model_override ? ` · ${t("chatOverrideActive", lang)}` : ""}
                </p>
                <pre className="chat-answer">{item.answer}</pre>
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
                <button
                  className="btn btn-ghost"
                  type="button"
                  onClick={() => setExpandedFigures((cur) => (cur === item.id ? null : item.id))}
                >
                  {expandedFigures === item.id ? t("hideFigures", lang) : t("showFigures", lang)}
                </button>
                {expandedFigures === item.id && (
                  <pre className="json-view">{JSON.stringify(item.figures, null, 2)}</pre>
                )}
              </div>
            </div>
          );
        })}
        <div ref={bottomRef} />
      </div>

      <div className="chat-composer">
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

        {!recommendedModel && (
          <p className="muted">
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
              aria-label={recommendedModel ? t("chatOverride", lang) : t("chatPickModel", lang)}
            />
            {recommendedModel && override && (
              <button className="btn btn-ghost btn-small" type="button" onClick={() => setOverrideModel("")}>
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
        <label className="chat-custom-label">
          {t("customQuestion", lang)}
          <div className="chat-input-row">
            <input
              type="text"
              value={custom}
              onChange={(e) => setCustom(e.target.value)}
              placeholder={lang === "fi" ? "Esim. Miksi kassa laski?" : "e.g. Why did cash drop?"}
              onKeyDown={(e) => {
                if (e.key === "Enter" && !busy && custom.trim()) {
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
        </label>

        {history.length > 0 && (
          <button className="btn btn-ghost" type="button" onClick={clearHistory}>
            {t("clearChat", lang)}
          </button>
        )}

        {error && <div className="error-banner">{error}</div>}
      </div>
    </aside>
  );
}
