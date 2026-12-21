"""§4 chat demo: code supplies figures; LLM interprets only (stub + Ollama)."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any, Literal

from payloq_schemas.cash_runway import (
    RUNWAY_WINDOW_MONTHS,
    average_monthly_cash_fall,
    months_of_cash_left,
)
from payloq_schemas.models import ScenarioPack

from payloq_llm.adapters import FallbackAdapter, LlmAdapter, get_adapter
from payloq_llm.answer_checker import figures_for_answer, require_displayable_answer
from payloq_llm.answer_model import require_named_model
from payloq_llm.defaults import DEFAULT_OLLAMA_HOST, DEFAULT_OLLAMA_MODEL

DemoPresetId = Literal["cash_drop", "cash_negative"]

DEMO_PRESETS: dict[str, dict[str, str]] = {
    "cash_drop": {
        "fi": "Miksi kassa laski?",
        "en": "Why did cash drop?",
    },
    "cash_negative": {
        "fi": "Milloin kassa menee negatiiviseksi?",
        "en": "When does cash go negative?",
    },
}


def resolve_question(
    *,
    question: str | None = None,
    preset: str | None = None,
    language: str = "fi",
) -> tuple[str, str | None]:
    """Return (question_text, preset_id). Prefers explicit question over preset."""
    if question and question.strip():
        return question.strip(), preset
    if preset:
        if preset not in DEMO_PRESETS:
            raise ValueError(f"Unknown chat preset '{preset}'. Choose: {list(DEMO_PRESETS)}")
        lang = language if language in {"fi", "en"} else "fi"
        return DEMO_PRESETS[preset][lang], preset
    raise ValueError("Provide question=… or preset=cash_drop|cash_negative")


CLIENT_FORMAT_KEY = "client_format"


def client_format_figures(client: Mapping[str, Any]) -> dict[str, Any]:
    """Figures from the client-format files (pilot), so chat answers use the same numbers.

    ``client`` maps file name (e.g. ``accounts_receivable.json``) to its parsed JSON.
    Files the run does not have are left out.
    """
    out: dict[str, Any] = {}
    statement = client.get("financial_statement.json")
    if isinstance(statement, dict):
        out["financial_statement"] = statement
    for file_name, key in (
        ("accounts_receivable.json", "receivables_aging"),
        ("accounts_payable.json", "payables_aging"),
        ("creditor_report.json", "creditor_report"),
        ("slump_warning.json", "slump_warning"),
    ):
        value = client.get(file_name)
        if value is not None:
            out[key] = value
    forecast = client.get("cashflow_forecast.json")
    if isinstance(forecast, list) and forecast:
        rows = [r for r in forecast if isinstance(r, dict) and "balance" in r]
        if rows:
            lowest = min(rows, key=lambda r: r["balance"])
            first_neg = next((r for r in rows if r["balance"] < 0), None)
            out["daily_forecast_days"] = len(rows)
            out["daily_forecast_first_date"] = rows[0]["date"]
            out["daily_forecast_end_date"] = rows[-1]["date"]
            out["daily_forecast_end_balance"] = rows[-1]["balance"]
            out["daily_forecast_lowest"] = {"date": lowest["date"], "balance": lowest["balance"]}
            out["daily_forecast_first_negative"] = (
                {"date": first_neg["date"], "balance": first_neg["balance"]} if first_neg else None
            )
    return out


def build_chat_figures(
    pack: ScenarioPack,
    client_files: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """
    Code-owned figure pack for chat.

    Extends the benchmark pack summary with cash-drop / projection facts so the
    model can interpret without inventing causes. When the run has client-format
    files, their figures are added under ``client_format``.
    """
    figures = _pack_figures(pack)
    if client_files:
        block = client_format_figures(client_files)
        if block:
            figures[CLIENT_FORMAT_KEY] = block
    return figures


def _pack_figures(pack: ScenarioPack) -> dict[str, Any]:
    # Reuse compact summary from benchmark when available; keep llm free of
    # a hard dependency on payloq_benchmark by computing inline.
    months = pack.monthly_reports.months
    last = months[-1]
    prev = months[-2] if len(months) >= 2 else None
    cash = pack.cash_and_invoices
    hist = cash.balance_history

    revenue_last = last.income_statement.revenue
    revenue_prev = prev.income_statement.revenue if prev else None
    mom_revenue_change = None
    if revenue_prev is not None:
        mom_revenue_change = round(revenue_last - revenue_prev, 2)

    cash_end = last.balance_sheet.assets.cash
    cash_prev = prev.balance_sheet.assets.cash if prev else None
    mom_cash_change = None
    if cash_prev is not None:
        mom_cash_change = round(cash_end - cash_prev, 2)

    first_hist = hist[0] if hist else None
    last_hist = hist[-1] if hist else None
    history_change = None
    if first_hist and last_hist:
        history_change = round(last_hist.balance - first_hist.balance, 2)

    # Largest weekly drops in balance history (code-computed)
    weekly_deltas: list[dict[str, Any]] = []
    for i in range(1, len(hist)):
        delta = round(hist[i].balance - hist[i - 1].balance, 2)
        weekly_deltas.append(
            {
                "from_date": hist[i - 1].date,
                "to_date": hist[i].date,
                "delta": delta,
                "balance": hist[i].balance,
            }
        )
    largest_drops = sorted(weekly_deltas, key=lambda d: d["delta"])[:3]

    first_neg = None
    first_neg_date = None
    first_neg_balance = None
    for w in cash.projection_from_open_invoices:
        if w.projected_balance < 0:
            first_neg = w.week
            first_neg_date = w.week_end
            first_neg_balance = w.projected_balance
            break

    # Past history may already be negative (separate from forward projection).
    first_hist_neg_date = None
    first_hist_neg_balance = None
    for point in hist:
        if point.balance < 0:
            first_hist_neg_date = point.date
            first_hist_neg_balance = point.balance
            break

    # Unified keys for "when does cash go negative?" — prefer history if already negative.
    if first_hist_neg_date is not None:
        first_negative_date = first_hist_neg_date
        first_negative_balance = first_hist_neg_balance
        first_negative_source = "balance_history"
    elif first_neg_date is not None:
        first_negative_date = first_neg_date
        first_negative_balance = first_neg_balance
        first_negative_source = "projection"
    else:
        first_negative_date = None
        first_negative_balance = None
        first_negative_source = None

    projection_crossings = [
        {
            "week": w.week,
            "week_end": w.week_end,
            "projected_balance": w.projected_balance,
        }
        for w in cash.projection_from_open_invoices
        if w.projected_balance < 0
    ]

    open_sales = sum(i.amount_incl_vat for i in cash.open_invoices if i.type == "sales")
    open_purch = sum(i.amount_incl_vat for i in cash.open_invoices if i.type == "purchase")
    overdue_sales = sum(
        i.amount_incl_vat
        for i in cash.open_invoices
        if i.type == "sales" and i.status == "overdue"
    )

    params = pack.input.parameters_from_language_model
    month_cash = [m.balance_sheet.assets.cash for m in months]
    one_offs = [m.one_off_outflow_eur or 0.0 for m in months]
    monthly_fall = average_monthly_cash_fall(month_cash, one_off_outflows=one_offs)
    covenant = getattr(params, "covenant_min_cash_eur", None)
    months_to_covenant = None
    if covenant is not None and monthly_fall > 0 and cash_end > covenant:
        months_to_covenant = round((cash_end - float(covenant)) / monthly_fall, 1)
    # Highest and lowest points, worked out by code so a model does not have to
    # scan the tables ("when was cash at its best?").
    hist_high = max(hist, key=lambda p: p.balance) if hist else None
    hist_low = min(hist, key=lambda p: p.balance) if hist else None
    month_high = max(months, key=lambda m: m.balance_sheet.assets.cash)
    month_low = min(months, key=lambda m: m.balance_sheet.assets.cash)
    return {
        "highest_weekly_cash": (
            {"date": hist_high.date, "balance": hist_high.balance} if hist_high else None
        ),
        "lowest_weekly_cash": (
            {"date": hist_low.date, "balance": hist_low.balance} if hist_low else None
        ),
        "highest_month_end_cash": {
            "month": month_high.month,
            "cash": month_high.balance_sheet.assets.cash,
        },
        "lowest_month_end_cash": {
            "month": month_low.month,
            "cash": month_low.balance_sheet.assets.cash,
        },
        "scenario_id": pack.input.options.scenario_id or pack.input.meta.scenario,
        "currency": "EUR",
        "months": len(months),
        "last_month": last.month,
        "prev_month": prev.month if prev else None,
        "revenue_last": revenue_last,
        "revenue_prev": revenue_prev,
        "mom_revenue_change": mom_revenue_change,
        "net_result_last": last.income_statement.net_result,
        "cash_end": cash_end,
        "cash_prev_month": cash_prev,
        "mom_cash_change": mom_cash_change,
        "balance_history_first": first_hist.balance if first_hist else None,
        "balance_history_last": last_hist.balance if last_hist else None,
        "balance_history_change": history_change,
        "balance_history_first_date": first_hist.date if first_hist else None,
        "balance_history_last_date": last_hist.date if last_hist else None,
        "first_negative_in_history_date": first_hist_neg_date,
        "first_negative_in_history_balance": first_hist_neg_balance,
        "largest_weekly_cash_drops": largest_drops,
        "receivables": last.balance_sheet.assets.receivables,
        "payables": last.balance_sheet.equity_and_liabilities.payables,
        "open_sales_sum": round(open_sales, 2),
        "open_purchase_sum": round(open_purch, 2),
        "overdue_sales_sum": round(overdue_sales, 2),
        "overdue_sales_label": "Overdue sales (assumed week-1 inflow)",
        "history_week_table": [
            {"week": point.week, "date": point.date, "balance": point.balance}
            for point in hist
        ],
        "projection_week_table": [
            {"week": week.week, "date": week.week_end, "balance": week.projected_balance}
            for week in cash.projection_from_open_invoices
        ],
        "week_table": [
            {"week": point.week, "date": point.date, "balance": point.balance}
            for point in hist
        ],
        "special_investment_eur": params.special_investment_eur,
        "special_investment_month": getattr(params, "special_investment_month", None),
        "target_cash_at_end_eur": params.target_cash_at_end_eur,
        "target_cash_label": "Target cash (reference only)",
        "covenant_min_cash_eur": covenant,
        "covenant_label": "Bank covenant minimum cash (reference only)",
        "cash_below_covenant_now": (
            None if covenant is None else bool(cash_end < float(covenant))
        ),
        "runway_window_months": min(RUNWAY_WINDOW_MONTHS, max(len(months) - 1, 0)),
        "average_monthly_cash_fall_recent": round(monthly_fall, 2),
        "months_of_cash_left_at_recent_pace": months_of_cash_left(
            month_cash, one_off_outflows=one_offs
        ),
        "months_until_covenant_at_recent_pace": months_to_covenant,
        "first_negative_projection_week": first_neg,
        "first_negative_projection_week_end": first_neg_date,
        "first_negative_projection_balance": first_neg_balance,
        # Preferred citation keys for "when does cash go negative?"
        "first_negative_date": first_negative_date,
        "first_negative_balance": first_negative_balance,
        "first_negative_source": first_negative_source,
        "projection_negative_crossings": projection_crossings,
        "projection_week_1_balance": (
            cash.projection_from_open_invoices[0].projected_balance
            if cash.projection_from_open_invoices
            else None
        ),
        "projection_week_3_balance": next(
            (w.projected_balance for w in cash.projection_from_open_invoices if w.week == 3),
            None,
        ),
        "projection_weeks": [
            {
                "week": w.week,
                "week_end": w.week_end,
                "sales_inflow": w.sales_inflow,
                "purchase_outflow": w.purchase_outflow,
                "projected_balance": w.projected_balance,
            }
            for w in cash.projection_from_open_invoices
        ],
        "allowed_facts": [
            "All figures above are produced by code from parameters.",
            "Projection excludes payroll/tax/recurring costs; overdue sales assumed paid in week 1.",
            "Do not invent external causes (customers leaving, bank freezes, fraud, etc.).",
            "Dates and balances come from week_table only. Do not mix in another week table.",
            "Never write field names. Use plain sentences and figures from this object only.",
            "If cash dropped, cite balance_history_change / mom_cash_change / largest_weekly_cash_drops / special_investment_eur.",
            "If client_format.daily_forecast_first_negative is present, it is the first day the daily "
            "forecast goes below zero: use its date and balance for when cash goes negative.",
            "The special investment is paid out of cash in special_investment_month, so cash fell that month. "
            "Never say it is not shown in cash.",
            "If asked when cash goes negative, cite first_negative_date and first_negative_balance "
            "(or first_negative_projection_week + week_end + balance). If null, say it does not go negative.",
            (
                "Target cash and the bank covenant are reference thresholds, not balances. "
                "For how long cash lasts, or when it reaches the covenant, use the recent-pace "
                "figures (months, not a date); they assume the recent monthly fall continues."
            ),
        ],
    }


@dataclass
class ChatDemoResult:
    question: str
    answer: str
    figures: dict[str, Any]
    preset: str | None
    llm_adapter: str
    llm_model: str
    fallback_note: str | None
    metrics: dict[str, Any] | None
    model_source: str | None = None
    recommended_model: str | None = None
    model_override: bool = False


def run_chat_demo(
    pack: ScenarioPack,
    *,
    question: str | None = None,
    preset: str | None = None,
    language: str = "fi",
    llm: str = "stub",
    adapter: LlmAdapter | None = None,
    ollama_model: str | None = None,
    ollama_host: str | None = None,
    ollama_timeout: float | None = None,
    no_fallback_stub: bool = False,
    client_files: Mapping[str, Any] | None = None,
) -> ChatDemoResult:
    """
    Ask a virtual-accountant question over a generated pack.

    Code builds `figures`; the adapter only interprets them.
    """
    q, preset_id = resolve_question(question=question, preset=preset, language=language)
    figures = figures_for_answer(build_chat_figures(pack, client_files), q)
    used = adapter or get_adapter(
        llm,
        fallback_stub=not no_fallback_stub,
        model=ollama_model or DEFAULT_OLLAMA_MODEL,
        host=ollama_host or DEFAULT_OLLAMA_HOST,
        timeout_s=ollama_timeout,
    )
    answer = used.interpret_figures(q, figures)
    fallback_note = None
    adapter_name = getattr(used, "name", llm)
    model_name = getattr(used, "model", None)
    if isinstance(used, FallbackAdapter):
        if used.used_fallback:
            fallback_note = used.last_fallback_reason
            if getattr(used.fallback, "name", None) == "stub":
                adapter_name = "stub"
                model_name = "stub"
            else:
                adapter_name = f"{used.primary.name}->{getattr(used.fallback, 'name', 'fallback')}"
                model_name = getattr(used.fallback, "model", None) or model_name
        else:
            adapter_name = used.primary.name
            model_name = getattr(used.primary, "model", None) or model_name
    elif adapter_name == "stub" or llm == "stub":
        adapter_name = "stub"
        model_name = model_name or "stub"
    adapter_name, model_name = require_named_model(
        str(adapter_name),
        None if model_name is None else str(model_name),
    )
    # E-12: checker runs before the answer can be returned for display.
    answer = require_displayable_answer(answer, figures)
    return ChatDemoResult(
        question=q,
        answer=answer,
        figures=figures,
        preset=preset_id,
        llm_adapter=adapter_name,
        llm_model=model_name,
        fallback_note=fallback_note,
        metrics=getattr(used, "last_call_metrics", None),
    )


def list_demo_presets(language: str = "fi") -> list[dict[str, str]]:
    lang = language if language in {"fi", "en"} else "fi"
    return [{"id": pid, "question": texts[lang]} for pid, texts in DEMO_PRESETS.items()]


# Follow-up suggestion catalog: figure-gated + bilingual. Seed presets stay first.
_SUGGESTION_CATALOG: list[dict[str, Any]] = [
    {
        "id": "cash_drop",
        "fi": DEMO_PRESETS["cash_drop"]["fi"],
        "en": DEMO_PRESETS["cash_drop"]["en"],
        "themes": ("cash", "drop", "laski", "miksi"),
        "when": lambda f: True,
    },
    {
        "id": "cash_negative",
        "fi": DEMO_PRESETS["cash_negative"]["fi"],
        "en": DEMO_PRESETS["cash_negative"]["en"],
        "themes": ("negative", "negatiiv", "milloin", "when"),
        "when": lambda f: True,
    },
    {
        "id": "largest_weekly_drop",
        "fi": "Mikä oli suurin viikoittainen kassan pudotus?",
        "en": "What was the largest weekly cash drop?",
        "themes": ("weekly", "viikko", "pudotus", "largest", "suurin"),
        "when": lambda f: bool(f.get("largest_weekly_cash_drops")),
    },
    {
        "id": "mom_cash",
        "fi": "Miten kassa muuttui edellisestä kuukaudesta?",
        "en": "How did cash change versus last month?",
        "themes": ("month", "kuukaus", "mom", "edellis"),
        "when": lambda f: f.get("mom_cash_change") is not None,
    },
    {
        "id": "special_investment",
        "fi": "Miten erikoisinvestointi näkyy kassassa?",
        "en": "How does the special investment show in cash?",
        "themes": ("invest", "erikois"),
        "when": lambda f: bool(f.get("special_investment_eur")),
    },
    {
        "id": "overdue_sales",
        "fi": "Kuinka paljon myyntisaamisia on erääntynyt?",
        "en": "How much overdue sales receivables are there?",
        "themes": ("overdue", "eräänt", "receiv", "saamis"),
        "when": lambda f: (f.get("overdue_sales_sum") or 0) > 0,
    },
    {
        "id": "open_purchases",
        "fi": "Kuinka suuret avoimet ostovelat ovat?",
        "en": "How large are the open purchase payables?",
        "themes": ("purchase", "osto", "payable", "velat"),
        "when": lambda f: (f.get("open_purchase_sum") or 0) > 0,
    },
    {
        "id": "open_sales",
        "fi": "Mikä on avointen myyntisaamisten summa?",
        "en": "What is the sum of open sales receivables?",
        "themes": ("open sales", "avoimet myynt", "receiv"),
        "when": lambda f: (f.get("open_sales_sum") or 0) > 0,
    },
    {
        "id": "target_cash",
        "fi": "Miten kassasaldo vertautuu tavoitteeseen?",
        "en": "How does ending cash compare to the target?",
        "themes": ("target", "tavoite"),
        "when": lambda f: f.get("target_cash_at_end_eur") is not None,
    },
    {
        "id": "revenue_mom",
        "fi": "Miten liikevaihto muuttui edellisestä kuukaudesta?",
        "en": "How did revenue change versus last month?",
        "themes": ("revenue", "liikevaihto"),
        "when": lambda f: f.get("mom_revenue_change") is not None,
    },
    {
        "id": "projection_week1",
        "fi": "Mikä on kassan ennuste viikolla 1?",
        "en": "What is the cash projection in week 1?",
        "themes": ("projection", "ennuste", "week 1", "viikolla 1"),
        "when": lambda f: f.get("projection_week_1_balance") is not None,
    },
    {
        "id": "net_result",
        "fi": "Mikä oli viimeisen kuukauden nettotulos?",
        "en": "What was last month's net result?",
        "themes": ("net", "tulos", "result"),
        "when": lambda f: f.get("net_result_last") is not None,
    },
]


def _norm_q(text: str) -> str:
    return " ".join((text or "").lower().split())


def _already_asked(candidate: dict[str, Any], prior_norms: list[str], lang: str) -> bool:
    q_norm = _norm_q(str(candidate[lang]))
    if any(q_norm == p or q_norm in p or p in q_norm for p in prior_norms if p):
        return True
    themes: tuple[str, ...] = candidate.get("themes") or ()
    for prior in prior_norms:
        hits = sum(1 for theme in themes if theme in prior)
        if hits >= 2:
            return True
        if themes and themes[0] in prior and len(themes[0]) >= 5:
            # Strong single theme match (e.g. "invest", "overdue")
            return True
    return False


def suggest_followup_questions(
    figures: dict[str, Any],
    *,
    prior_questions: list[str] | None = None,
    language: str = "fi",
    limit: int = 4,
) -> list[dict[str, str]]:
    """
    Dynamic suggested questions from run figures + prior chat questions.

    Filters out suggestions already covered by prior questions and ones that
    do not apply to the current figure pack. Keeps FI/EN seed presets when
    still unused.
    """
    lang = language if language in {"fi", "en"} else "fi"
    prior_norms = [_norm_q(q) for q in (prior_questions or []) if q and q.strip()]
    out: list[dict[str, str]] = []
    for cand in _SUGGESTION_CATALOG:
        when = cand["when"]
        try:
            applicable = bool(when(figures))
        except Exception:  # noqa: BLE001 — never break the UI on a bad figure
            applicable = False
        if not applicable:
            continue
        if _already_asked(cand, prior_norms, lang):
            continue
        out.append({"id": str(cand["id"]), "question": str(cand[lang])})
        if len(out) >= limit:
            break
    # If everything was filtered (long chat), surface remaining applicable ones
    # ignoring theme match but still skipping exact duplicates.
    if not out:
        asked_exact = set(prior_norms)
        for cand in _SUGGESTION_CATALOG:
            q = str(cand[lang])
            if _norm_q(q) in asked_exact:
                continue
            try:
                if not bool(cand["when"](figures)):
                    continue
            except Exception:  # noqa: BLE001
                continue
            out.append({"id": str(cand["id"]), "question": q})
            if len(out) >= limit:
                break
    return out
