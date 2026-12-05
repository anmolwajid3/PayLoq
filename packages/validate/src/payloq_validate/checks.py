"""Automated consistency checks (code calculates). SRS VR-01..13, VR-20..22."""

from __future__ import annotations

import itertools
import json
import math
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path
from typing import Any

from payloq_schemas.behaviour_expectations import expectation_lines
from payloq_schemas.cash_runway import months_of_cash_left
from payloq_schemas.constants import (
    BROKEN_ON_PURPOSE_IDS,
    FORBIDDEN_TEXT_WORDS,
    HISTORY_LATE_NEG_WEEK,
    INVOICE_COUNT_DRAW,
    LATER_CRITICAL_RUNWAY_MONTHS,
    MONEY_TOLERANCE_EUR,
    PROJECTION_EARLY_NEG_WEEK,
    PROJECTION_HISTORY_SCALE_RATIO,
    VAT_RATE_FI,
)
from payloq_schemas.models import (
    CashAndInvoices,
    GeneratorInput,
    MonthlyReports,
    OutputOptions,
    ScenarioPack,
)
from payloq_schemas.text_rules import descriptive_text_has_numbers

from payloq_validate.checklist import build_checklist


@dataclass
class ValidationIssue:
    code: str
    message: str
    severity: str = "error"
    rule_id: str | None = None
    numbers: dict[str, Any] = field(default_factory=dict)

    def as_dict(self) -> dict[str, Any]:
        return {
            "code": self.code,
            "rule_id": self.rule_id or self.code,
            "message": self.message,
            "severity": self.severity,
            "numbers": self.numbers,
        }


@dataclass
class ValidationResult:
    ok: bool
    issues: list[ValidationIssue] = field(default_factory=list)
    # Checks that did not apply to this run (e.g. accounting entries switched off).
    skipped: set[str] = field(default_factory=set)

    def add(
        self,
        code: str,
        message: str,
        *,
        severity: str = "error",
        rule_id: str | None = None,
        numbers: dict[str, Any] | None = None,
    ) -> None:
        self.issues.append(
            ValidationIssue(
                code=code,
                message=message,
                severity=severity,
                rule_id=rule_id or code,
                numbers=numbers or {},
            )
        )
        if severity == "error":
            self.ok = False

    def failing_rule_ids(self) -> list[str]:
        return [
            (i.rule_id or i.code)
            for i in self.issues
            if i.severity == "error"
        ]

    def as_dict(self) -> dict[str, Any]:
        return {
            "ok": self.ok,
            "validation_result": "all checks PASS" if self.ok else "FAIL",
            "failing_rules": self.failing_rule_ids(),
            "issues": [i.as_dict() for i in self.issues],
            "checklist": build_checklist(self.issues, self.skipped),
        }


def validate_pack(
    pack: ScenarioPack,
    *,
    answer_key: dict[str, Any] | None = None,
    check_fidelity: bool = True,
) -> ValidationResult:
    result = ValidationResult(ok=True)
    # F.1 Consistency (blocking)
    _check_monthly(pack.monthly_reports, result)
    _check_cash(
        pack.cash_and_invoices, pack.monthly_reports, result, output=pack.input.options.output
    )
    _check_invoices(pack.cash_and_invoices, result)
    _check_texts(pack, result)
    _check_behaviour(pack, result)
    _check_covenant(pack, result)
    if pack.input.options.output.accounting_entries:
        _check_accounting(pack, result)
    else:
        result.skipped.add("ACC-01")
    if answer_key is not None:
        _check_answer_key(pack, answer_key, result)
    else:
        result.skipped.add("VR-11")
    _check_error_log(pack, result)
    params = pack.input.parameters_from_language_model
    if params.covenant_min_cash_eur is None:
        result.skipped.add("COV-01")
    if float(params.special_investment_eur or 0.0) <= 0.0:
        result.skipped.add("E-02")
    if not check_fidelity:
        result.skipped.add("FIDELITY")
    # F.2 Fidelity (blocking): stated values must match output params
    if check_fidelity:
        try:
            from payloq_validate.fidelity import check_fidelity as _fidelity

            fid = _fidelity(pack)
            for issue in fid.issues:
                result.add(
                    "fidelity",
                    issue.message,
                    severity="error",
                    rule_id="FIDELITY",
                    numbers={
                        "field": issue.field,
                        "expected": issue.expected,
                        "actual": issue.actual,
                    },
                )
        except Exception as exc:  # noqa: BLE001
            result.add(
                "fidelity",
                f"fidelity check failed to run: {exc}",
                severity="error",
                rule_id="FIDELITY",
            )
    return result


def validate_pack_dir(path: Path, *, answer_key_path: Path | None = None) -> ValidationResult:
    path = Path(path)
    inp = GeneratorInput.model_validate(json.loads((path / "input.json").read_text(encoding="utf-8")))
    monthly = MonthlyReports.model_validate(
        json.loads((path / "monthly_reports.json").read_text(encoding="utf-8"))
    )
    cash = CashAndInvoices.model_validate(
        json.loads((path / "cash_and_invoices.json").read_text(encoding="utf-8"))
    )
    answer_key = None
    key_file = answer_key_path or (path / "answer_key.json")
    if key_file.exists():
        answer_key = json.loads(key_file.read_text(encoding="utf-8"))
    return validate_pack(
        ScenarioPack(input=inp, monthly_reports=monthly, cash_and_invoices=cash),
        answer_key=answer_key,
    )


def _near(a: float, b: float, tol: float = MONEY_TOLERANCE_EUR) -> bool:
    return abs(a - b) <= tol


def _add_one_month(yyyy_mm: str) -> str:
    y, m = map(int, yyyy_mm.split("-"))
    m += 1
    if m > 12:
        y += 1
        m = 1
    return f"{y:04d}-{m:02d}"


def _check_accounting(pack: ScenarioPack, result: ValidationResult) -> None:
    """Accounting entries balance and tie to the income statement and balance sheet."""
    from payloq_schemas.accounting import build_journal, journal_problems

    months = pack.monthly_reports.months
    problems = journal_problems(build_journal(months), months)
    if problems:
        shown = "; ".join(problems[:3])
        more = f" (and {len(problems) - 3} more)" if len(problems) > 3 else ""
        result.add(
            "accounting_entries",
            f"{shown}{more}",
            rule_id="ACC-01",
            numbers={"problems": len(problems)},
        )


def _check_error_log(pack: ScenarioPack, result: ValidationResult) -> None:
    """E-01 and E-02. Failures name the problem in a sentence."""
    from payloq_validate.error_items import special_investment_problems, weekly_history_problems

    for message in weekly_history_problems(pack):
        result.add(
            "weekly_history_from_month_end",
            message,
            rule_id="E-01",
        )
    for message in special_investment_problems(pack):
        result.add(
            "special_investment_outflow",
            message,
            rule_id="E-02",
        )


def _check_monthly(monthly: MonthlyReports, result: ValidationResult) -> None:
    if not monthly.months:
        result.add("months_empty", "monthly_reports.months is empty", rule_id="VR-01")
        return

    # VR-01: consecutive months
    for i in range(1, len(monthly.months)):
        prev = monthly.months[i - 1].month
        cur = monthly.months[i].month
        expected = _add_one_month(prev)
        if cur != expected:
            result.add(
                "months_sequence",
                f"Month gap/repeat: {prev} followed by {cur} (expected {expected})",
                rule_id="VR-01",
                numbers={"previous": prev, "current": cur, "expected": expected},
            )

    prev_equity: float | None = None
    for m in monthly.months:
        is_ = m.income_statement
        bs = m.balance_sheet
        a = bs.assets
        e = bs.equity_and_liabilities

        # VR-02: P&L arithmetic (map cost_of_sales ≈ materials_and_services;
        # operating_costs ≈ personnel + other + depreciation + interest for PBT path)
        expected_op = (
            is_.revenue
            - is_.materials_and_services
            - is_.personnel_costs
            - is_.other_operating_costs
            - is_.depreciation
        )
        if not _near(is_.operating_profit, expected_op):
            result.add(
                "pnl_operating_profit",
                f"{m.month}: operating_profit {is_.operating_profit} != {expected_op}",
                rule_id="VR-02",
                numbers={"month": m.month, "got": is_.operating_profit, "expected": expected_op},
            )
        expected_pbt = is_.operating_profit - is_.interest_expense
        if not _near(is_.profit_before_tax, expected_pbt):
            result.add(
                "pnl_pbt",
                f"{m.month}: profit_before_tax inconsistent",
                rule_id="VR-02",
                numbers={"month": m.month, "got": is_.profit_before_tax, "expected": expected_pbt},
            )
        if not _near(is_.net_result, is_.profit_before_tax - is_.income_tax):
            result.add(
                "pnl_net",
                f"{m.month}: net_result inconsistent",
                rule_id="VR-02",
                numbers={"month": m.month},
            )

        # VR-04: Balance sheet balances
        assets_sum = a.fixed_assets + a.inventory + a.receivables + a.cash
        if not _near(a.total_assets, assets_sum):
            result.add(
                "bs_assets_sum",
                f"{m.month}: total_assets != sum of asset lines",
                rule_id="VR-04",
                numbers={"month": m.month, "total": a.total_assets, "sum": assets_sum},
            )
        el_sum = e.equity + e.loans + e.payables + e.other_current_liabilities
        if not _near(e.total_equity_and_liabilities, el_sum):
            result.add(
                "bs_el_sum",
                f"{m.month}: total_equity_and_liabilities != sum of lines",
                rule_id="VR-04",
                numbers={"month": m.month},
            )
        if not _near(a.total_assets, e.total_equity_and_liabilities):
            result.add(
                "bs_balance",
                f"{m.month}: assets {a.total_assets} != equity+liabilities "
                f"{e.total_equity_and_liabilities}",
                rule_id="VR-04",
                numbers={
                    "month": m.month,
                    "assets": a.total_assets,
                    "equity_liabilities": e.total_equity_and_liabilities,
                },
            )

        # VR-04 equity roll-forward (blocking): equity_t = equity_{t-1} + net_result_t
        # (− dividends/drawings when modeled). Soft warning previously hid cash_* breaks.
        if prev_equity is not None:
            expected_eq = prev_equity + is_.net_result
            if not _near(e.equity, expected_eq, tol=2.0):
                result.add(
                    "equity_continuity",
                    f"{m.month}: equity {e.equity} != prev+net {expected_eq}",
                    rule_id="VR-04",
                    numbers={
                        "month": m.month,
                        "equity": e.equity,
                        "expected": expected_eq,
                        "prev_equity": prev_equity,
                        "net_result": is_.net_result,
                    },
                )
        prev_equity = e.equity


def _check_cash(
    cash: CashAndInvoices,
    monthly: MonthlyReports,
    result: ValidationResult,
    *,
    output: OutputOptions | None = None,
) -> None:
    output = output or OutputOptions()
    if len(cash.balance_history) != output.history_weeks:
        result.add(
            "history_len",
            f"balance_history length {len(cash.balance_history)} != {output.history_weeks}",
            severity="warning",
            rule_id="VR-07",
        )

    # Work order D: weekly dates must be regular (7-day spacing) — blocking.
    if len(cash.balance_history) >= 2:
        for i in range(1, len(cash.balance_history)):
            try:
                prev_d = date.fromisoformat(cash.balance_history[i - 1].date)
                cur_d = date.fromisoformat(cash.balance_history[i].date)
            except ValueError:
                result.add(
                    "history_date_invalid",
                    f"balance_history[{i}] has invalid date",
                    rule_id="VR-07",
                )
                continue
            delta = (cur_d - prev_d).days
            # Final point may snap to as_of (≤7 days from prior week grid).
            if i == len(cash.balance_history) - 1:
                if delta < 0 or delta > 7:
                    result.add(
                        "history_week_spacing",
                        f"final history date gap {delta} days (expected 0..7 to as_of)",
                        rule_id="VR-07",
                        numbers={"index": i, "delta_days": delta},
                    )
            elif delta != 7:
                result.add(
                    "history_week_spacing",
                    f"balance_history week spacing {delta} days at index {i} (expected 7)",
                    rule_id="VR-07",
                    numbers={"index": i, "delta_days": delta},
                )

    # VR-07 / blocking consistency: last history == latest cash == last monthly cash.
    # "Latest cash" is the as-of cash position (last monthly BS cash / projection opening).
    last_monthly_cash = monthly.months[-1].balance_sheet.assets.cash
    latest_cash = last_monthly_cash
    hist_last = cash.balance_history[-1].balance
    if not (_near(hist_last, latest_cash) and _near(latest_cash, last_monthly_cash)):
        result.add(
            "cash_vs_history",
            (
                f"cash consistency failed: last history {hist_last} != "
                f"latest cash {latest_cash} != last monthly cash {last_monthly_cash}"
            ),
            rule_id="VR-07",
            numbers={
                "history_last": hist_last,
                "latest_cash": latest_cash,
                "last_month_cash": last_monthly_cash,
            },
        )
    last_cash = last_monthly_cash

    receivables = monthly.months[-1].balance_sheet.assets.receivables
    payables = monthly.months[-1].balance_sheet.equity_and_liabilities.payables
    sales = sum(i.amount_incl_vat for i in cash.open_invoices if i.type == "sales")
    purch = sum(i.amount_incl_vat for i in cash.open_invoices if i.type == "purchase")
    if not _near(sales, receivables):
        result.add(
            "ar_vs_sales",
            f"Σ open sales {sales} != receivables {receivables}",
            rule_id="VR-05",
            numbers={"sales_sum": sales, "receivables": receivables},
        )
    if not _near(purch, payables):
        result.add(
            "ap_vs_purchases",
            f"Σ open purchases {purch} != payables {payables}",
            rule_id="VR-06",
            numbers={"purchases_sum": purch, "payables": payables},
        )

    n_inv = len(cash.open_invoices)
    low, high = (
        (output.invoice_count, output.invoice_count)
        if output.invoice_count
        else INVOICE_COUNT_DRAW
    )
    if n_inv < low or n_inv > high:
        result.add(
            "invoice_count",
            f"open invoice count {n_inv} not in {low}..{high}",
            rule_id="FR-A-23",
            numbers={"count": n_inv, "low": low, "high": high},
        )

    if len(cash.projection_from_open_invoices) != output.projection_weeks:
        result.add(
            "projection_len",
            f"projection length {len(cash.projection_from_open_invoices)} != "
            f"{output.projection_weeks}",
            severity="warning",
            rule_id="VR-08",
        )

    # VR-08: projection arithmetic from open invoices only (week deltas)
    if cash.meta.as_of and cash.projection_from_open_invoices:
        as_of = date.fromisoformat(cash.meta.as_of)
        bal = last_cash
        for week in cash.projection_from_open_invoices:
            expected = round(bal + week.sales_inflow - week.purchase_outflow, 2)
            if not _near(week.projected_balance, expected):
                result.add(
                    "projection_math",
                    f"week {week.week}: projected_balance {week.projected_balance} != {expected}",
                    rule_id="VR-08",
                    numbers={
                        "week": week.week,
                        "got": week.projected_balance,
                        "expected": expected,
                    },
                )
            bal = week.projected_balance

        # Re-bucket invoices and compare week inflows/outflows
        horizon = len(cash.projection_from_open_invoices)
        sales_b = [0.0] * horizon
        purch_b = [0.0] * horizon
        for inv in cash.open_invoices:
            due = date.fromisoformat(inv.due_date)
            if inv.type == "sales":
                if inv.status == "overdue" or due <= as_of:
                    sales_b[0] += inv.amount_incl_vat
                else:
                    delta = (due - as_of).days
                    w = int(math.ceil(delta / 7.0))
                    if 1 <= w <= horizon:
                        sales_b[w - 1] += inv.amount_incl_vat
            else:
                if due <= as_of:
                    purch_b[0] += inv.amount_incl_vat
                else:
                    delta = (due - as_of).days
                    w = int(math.ceil(delta / 7.0))
                    if 1 <= w <= horizon:
                        purch_b[w - 1] += inv.amount_incl_vat
        for i, week in enumerate(cash.projection_from_open_invoices):
            if not _near(week.sales_inflow, round(sales_b[i], 2), tol=1.0):
                result.add(
                    "projection_sales_bucket",
                    f"week {week.week}: sales_inflow not explained by open invoices alone",
                    rule_id="VR-08",
                    numbers={
                        "week": week.week,
                        "got": week.sales_inflow,
                        "from_invoices": round(sales_b[i], 2),
                    },
                )
            if not _near(week.purchase_outflow, round(purch_b[i], 2), tol=1.0):
                result.add(
                    "projection_purch_bucket",
                    f"week {week.week}: purchase_outflow not explained by open invoices alone",
                    rule_id="VR-08",
                    numbers={
                        "week": week.week,
                        "got": week.purchase_outflow,
                        "from_invoices": round(purch_b[i], 2),
                    },
                )

    # VR-08 related: log when projection week moves diverge from history scale.
    # Work order D: projection_history_scale is a WARNING (non-blocking); ratio is logged.
    if len(cash.balance_history) >= 2 and cash.projection_from_open_invoices:
        # Like with like: how much the balance moves in one forecast week, against how
        # much cash moved in the history. The weekly history is drawn between month-end
        # cash (E-01), so its own weekly steps are a twelfth-of-a-year average; the
        # month-to-month change is the history's real step size.
        hist_deltas = [
            abs(cash.balance_history[i].balance - cash.balance_history[i - 1].balance)
            for i in range(1, len(cash.balance_history))
        ]
        month_cash = [m.balance_sheet.assets.cash for m in monthly.months]
        month_deltas = [abs(b - a) for a, b in itertools.pairwise(month_cash)]
        balances = [last_cash] + [w.projected_balance for w in cash.projection_from_open_invoices]
        proj_deltas = [abs(b - a) for a, b in itertools.pairwise(balances)]
        max_hist = max(hist_deltas + month_deltas) if (hist_deltas or month_deltas) else 0.0
        max_proj = max(proj_deltas) if proj_deltas else 0.0
        if max_hist > 1.0 and max_proj > PROJECTION_HISTORY_SCALE_RATIO * max_hist:
            ratio = max_proj / max_hist
            result.add(
                "projection_history_scale",
                (
                    f"In one forecast week cash moves by up to {max_proj:,.0f} EUR. "
                    f"That is {ratio:.0f} times the largest change in the cash history "
                    f"({max_hist:,.0f} EUR in a month). The forecast and the history are not "
                    "on the same scale."
                ),
                severity="warning",
                rule_id="VR-08",
                numbers={
                    "max_projection_week_move_eur": max_proj,
                    "max_history_week_move_eur": max_hist,
                    "ratio": round(ratio, 2),
                    "threshold": PROJECTION_HISTORY_SCALE_RATIO,
                },
            )

        # Timing: late history crisis (e.g. week ~20) must not coexist with an early
        # open-invoice projection crash (week <=4) — contradictory cash stories.
        neg_hist_weeks = [p.week for p in cash.balance_history if p.balance < 0]
        neg_proj_weeks = [
            w.week for w in cash.projection_from_open_invoices if w.projected_balance < 0
        ]
        if neg_hist_weeks and neg_proj_weeks:
            first_hist = min(neg_hist_weeks)
            first_proj = min(neg_proj_weeks)
            if (
                first_hist >= HISTORY_LATE_NEG_WEEK
                and first_proj <= PROJECTION_EARLY_NEG_WEEK
            ):
                result.add(
                    "projection_history_timing",
                    (
                        f"Cash in the forecast goes below zero in week {first_proj}, "
                        f"while the cash history first goes below zero in week {first_hist}. "
                        "Those two stories do not match."
                    ),
                    severity="error",
                    rule_id="VR-08",
                    numbers={
                        "first_negative_projection_week": first_proj,
                        "first_negative_history_week": first_hist,
                    },
                )


def _check_invoices(cash: CashAndInvoices, result: ValidationResult) -> None:
    try:
        as_of = date.fromisoformat(cash.meta.as_of) if cash.meta.as_of else None
    except ValueError:
        as_of = None
    for inv in cash.open_invoices:
        # VR-12
        if not (inv.counterparty or "").strip():
            result.add(
                "empty_counterparty",
                f"Invoice {inv.id} has empty counterparty",
                rule_id="VR-12",
                numbers={"invoice_id": inv.id},
            )
        # VR-09
        try:
            issue = date.fromisoformat(inv.issue_date)
            due = date.fromisoformat(inv.due_date)
        except ValueError:
            result.add(
                "bad_invoice_date",
                f"Invoice {inv.id} has non-ISO date",
                rule_id="VR-09",
            )
            continue
        if as_of is not None and issue > as_of:
            result.add(
                "issued_after_as_of",
                (
                    f"Invoice {inv.id} is issued on {inv.issue_date}, after the data date "
                    f"{cash.meta.as_of}. An open invoice must already exist on that date."
                ),
                rule_id="VR-09",
                numbers={"invoice_id": inv.id, "issue": inv.issue_date, "as_of": cash.meta.as_of},
            )
        if due < issue:
            result.add(
                "due_before_issue",
                f"Invoice {inv.id}: due_date {inv.due_date} before issue_date {inv.issue_date}",
                rule_id="VR-09",
                numbers={"invoice_id": inv.id, "issue": inv.issue_date, "due": inv.due_date},
            )
        # VR-03 VAT
        net = inv.amount_net_eur
        vat = inv.vat_eur
        gross = inv.amount_incl_vat
        if net is None or vat is None:
            # Derive expected from gross
            expected_net = round(gross / (1.0 + VAT_RATE_FI), 2)
            expected_vat = round(gross - expected_net, 2)
            # If fields missing, treat as soft unless we require them
            result.add(
                "vat_fields_missing",
                f"Invoice {inv.id}: amount_net_eur/vat_eur missing "
                f"(expected net≈{expected_net}, vat≈{expected_vat})",
                severity="warning",
                rule_id="VR-03",
            )
        else:
            expected_gross = round(net * (1.0 + VAT_RATE_FI), 2)
            # Prefer cent check: gross ≈ net + vat and gross ≈ net * 1.255
            if not _near(gross, round(net + vat, 2)):
                result.add(
                    "vat_sum",
                    f"Invoice {inv.id}: net+vat {net + vat} != gross {gross}",
                    rule_id="VR-03",
                    numbers={"invoice_id": inv.id, "net": net, "vat": vat, "gross": gross},
                )
            if not _near(gross, expected_gross, tol=0.05):
                result.add(
                    "vat_rate",
                    f"Invoice {inv.id}: gross {gross} != net×1.255 {expected_gross}",
                    rule_id="VR-03",
                    numbers={
                        "invoice_id": inv.id,
                        "net": net,
                        "gross": gross,
                        "expected_gross": expected_gross,
                    },
                )


def _check_texts(pack: ScenarioPack, result: ValidationResult) -> None:
    for inv in pack.cash_and_invoices.open_invoices:
        for field_name, text in (
            ("counterparty", inv.counterparty),
            ("description", inv.description),
        ):
            # VR-13: no digits in descriptive texts (invoice id exempt)
            if descriptive_text_has_numbers(text):
                result.add(
                    "text_has_numbers",
                    f"Invoice {inv.id} {field_name} contains numbers: {text!r}",
                    rule_id="VR-13",
                    numbers={"invoice_id": inv.id, "field": field_name},
                )
            low = (text or "").lower()
            for word in FORBIDDEN_TEXT_WORDS:
                if word in low:
                    result.add(
                        "forbidden_word",
                        f"Invoice {inv.id} {field_name} contains forbidden word '{word}'",
                        rule_id="FR-A-33",
                        numbers={"invoice_id": inv.id, "word": word},
                    )


# Caller-chosen pack ids. A model scenario_shape that merely maps onto one of
# these is not itself a stated input.
_PRESET_BEHAVIOUR = frozenset(
    {
        "good",
        "weak",
        "cash_critical",
        "cash_turning_critical_later",
        "invoices_out_of_balance",
        "test_only_broken",
    }
)

# Wording that states a shape. Bare "critical", "covenant", or "bank" do not:
# those words also appear on ordinary minimum-cash lines and in unrelated quotes.
_LATER_PHRASES = (
    "five months",
    "5 months",
    "viiden kuukauden",
    "in about five months",
    "critical later",
    "muuttuu kriittiseksi",
    "will be critical",
)
_NEAR_CASH_PHRASES = (
    "cash is tight",
    "cash tight",
    "tight cash",
    "tiukka kassa",
    "kassa tiuk",
    "tiukalla",
    "cash critical",
    "kassakriisi",
    "critical in three weeks",
    "critical within weeks",
    "within weeks",
    "three weeks",
    "kolmen viikon",
    "runs out of cash",
    "kassa loppuu",
    "negatiiv",
    "ohut kassa",
    "thin cash",
    "winter cash",
    "talvikassa",
    "thin winter",
    "cash cliff",
    "kassa romaht",
    "kriittinen",
)
_WEAK_PHRASES = (
    "falling revenue",
    "revenue is falling",
    "weak cash",
    "a weak cash",
    "cash is shrinking",
    "kassa hupenee",
    "tappioll",
    "liikevaihto laskee",
    "heikko",
)
_GOOD_PHRASES = (
    "healthy cash",
    "hyvä kassa",
    "hyvä kassatilanne",
    "terve kassa",
)


def _description_text(pack: ScenarioPack) -> str:
    desc = pack.input.scenario_description
    return f"{desc.fi or ''} {desc.en or ''}".lower()


def _shape_from_description(text: str) -> str | None:
    """Shape the description states. Unrelated wording returns None."""
    later = any(phrase in text for phrase in _LATER_PHRASES)
    near = any(phrase in text for phrase in _NEAR_CASH_PHRASES)
    # "critical in about five months" is a later crisis. A three-week line is not.
    if later and not any(
        phrase in text for phrase in ("three weeks", "kolmen viikon", "within weeks", "tiukalla nyt")
    ):
        return "cash_turning_critical_later"
    if near or later:
        return "cash_critical"
    if any(phrase in text for phrase in _WEAK_PHRASES):
        return "weak"
    if any(phrase in text for phrase in _GOOD_PHRASES):
        return "good"
    return None


def _shape_from_stated_inputs(pack: ScenarioPack) -> str | None:
    """Shape implied by values the description stated, not by assumed draws."""
    params = pack.input.parameters_from_language_model
    sources = dict(params.field_sources or {})
    growth_stated = sources.get("growth_per_month_percent") == "stated" or sources.get(
        "monthly_revenue_growth"
    ) in {"stated", "derived"}
    if growth_stated and float(params.monthly_revenue_growth or 0.0) < -0.005:
        return "weak"
    return None


def _stamped_profile(pack: ScenarioPack) -> str:
    shape = (
        getattr(pack.input.parameters_from_language_model, "scenario_shape", None) or ""
    ).strip().lower()
    if not shape:
        return ""
    try:
        from payloq_schemas.scenario_shape_ranges import profile_for_shape
    except ImportError:  # pragma: no cover
        return ""
    return profile_for_shape(shape)


def _behaviour_sid(pack: ScenarioPack) -> str:
    """Shape VR-20 may require.

    A preset id the caller set (and that the model shape did not merely stamp)
    is a stated input. A shape label, a behavior_profile note, a low assumed
    cash figure, or an unrelated word does not impose the shape.
    """
    sid = (pack.input.options.scenario_id or "").strip().lower()
    stamped = _stamped_profile(pack)
    implied = _shape_from_description(_description_text(pack)) or _shape_from_stated_inputs(pack)
    explicit = sid if sid in _PRESET_BEHAVIOUR else ""
    if explicit and explicit != stamped:
        return explicit
    if explicit and explicit == stamped:
        if implied == explicit:
            return explicit
        if implied:
            return implied
        return "custom"
    if implied:
        return implied
    return "custom"


def _check_covenant(pack: ScenarioPack, result: ValidationResult) -> None:
    """Warning (non-blocking): month-end cash below the stated/assumed bank minimum."""
    floor = getattr(pack.input.parameters_from_language_model, "covenant_min_cash_eur", None)
    if floor is None:
        return
    below = [
        (m.month, m.balance_sheet.assets.cash)
        for m in pack.monthly_reports.months
        if m.balance_sheet.assets.cash < float(floor)
    ]
    if below:
        first_month, first_cash = below[0]
        result.add(
            "cash_below_covenant",
            (
                f"Month-end cash is below the bank minimum of {float(floor):,.0f} EUR "
                f"in {len(below)} month(s). The first time is {first_month}, "
                f"when cash is {first_cash:,.0f} EUR."
            ),
            severity="warning",
            rule_id="COV-01",
            numbers={"covenant_min_cash_eur": float(floor), "months_below": len(below)},
        )


def _check_behaviour(pack: ScenarioPack, result: ValidationResult) -> None:
    """Scenario-level rules VR-20..22."""
    sid = _behaviour_sid(pack)
    months = pack.monthly_reports.months
    nets = [m.income_statement.net_result for m in months]
    cash_end = months[-1].balance_sheet.assets.cash
    proj = pack.cash_and_invoices.projection_from_open_invoices
    hist = pack.cash_and_invoices.balance_history

    # VR-21: at least one month with ≥5% revenue change
    big_move = False
    for i in range(1, len(months)):
        prev = months[i - 1].income_statement.revenue
        cur = months[i].income_statement.revenue
        if prev and abs(cur - prev) / abs(prev) >= 0.05:
            big_move = True
            break
    if not big_move and sid not in BROKEN_ON_PURPOSE_IDS:
        result.add(
            "revenue_volatility",
            (
                "Revenue does not change by 5 percent or more between any two months. "
                "The forecast is unusually flat."
            ),
            rule_id="VR-21",
            severity="error" if sid in {"good", "weak", "cash_critical", "cash_turning_critical_later"} else "warning",
        )

    if sid == "good":
        # VR-22 / Run #9: never apply good-profit to cash-stressed packs.
        # _behaviour_sid already prefers cash_critical when NL/params say so;
        # keep an extra guard if sid is the ready-made "good" preset only.
        good = expectation_lines("good", "en")
        if sum(nets) <= 0:
            result.add(
                "behaviour_good_profit",
                good[0] + ", and it does not.",
                rule_id="VR-20",
            )
        if any(w.projected_balance < 0 for w in proj) or any(p.balance < 0 for p in hist):
            result.add(
                "behaviour_good_cash",
                good[1] + ", and cash goes below zero.",
                rule_id="VR-20",
            )
    elif sid == "weak":
        weak = expectation_lines("weak", "en")
        if sum(nets) >= 0:
            result.add(
                "behaviour_weak_loss",
                weak[0] + ", and the result is not a loss.",
                rule_id="VR-20",
            )
        if cash_end > months[0].balance_sheet.assets.cash:
            result.add(
                "behaviour_weak_cash",
                weak[1] + ", and cash grew.",
                rule_id="VR-20",
            )
    elif sid == "cash_critical":
        # VR-20 MUST: negative cash somewhere (projection and/or history).
        crit = expectation_lines("cash_critical", "en")
        neg_proj = [w.week for w in proj if w.projected_balance < 0]
        neg_hist = [p.week for p in hist if p.balance < 0]
        if not neg_proj and not neg_hist:
            result.add(
                "behaviour_cash_critical",
                crit[0] + ", and it does not.",
                rule_id="VR-20",
            )
        elif neg_proj and min(neg_proj) > 4:
            result.add(
                "behaviour_cash_critical_timing",
                (
                    f"Cash in the forecast first goes below zero in week {min(neg_proj)}. "
                    + crit[1]
                ),
                rule_id="VR-20",
                numbers={"first_negative_week": min(neg_proj)},
                severity="warning",
            )
        # VR-22: profitable + negative cash is allowed / expected — do NOT hard-fail
        # on unprofitable cash_critical. Demote former behaviour_cash_critical_pnl.
        if sum(nets) <= 0:
            result.add(
                "behaviour_cash_critical_pnl",
                (
                    "This tight-cash case shows an overall loss. A cash shortfall can also "
                    "happen when the business is profitable, so the loss is allowed, but it is worth a look."
                ),
                severity="warning",
                rule_id="VR-22",
            )
        if sum(nets) > 0 and (neg_proj or neg_hist):
            result.add(
                "profitable_with_negative_cash",
                (
                    "The business is profitable overall, and cash still goes below zero. "
                    "That can happen when supplier bills are paid before customers pay."
                ),
                severity="info",
                rule_id="VR-22",
            )
    elif sid == "cash_turning_critical_later":
        later = expectation_lines("cash_turning_critical_later", "en")
        neg_hist = [p.week for p in hist if p.balance < 0]
        if neg_hist or cash_end <= 0:
            first = min(neg_hist) if neg_hist else len(hist)
            result.add(
                "behaviour_later_critical_now",
                later[0] + f", and it is already below zero in history week {first}.",
                rule_id="VR-20",
                numbers={"first_negative_week": first},
            )
        month_cash = [m.balance_sheet.assets.cash for m in months]
        runway = months_of_cash_left(
            month_cash, one_off_outflows=[m.one_off_outflow_eur or 0.0 for m in months]
        )
        if runway is None and cash_end > 0:
            result.add(
                "behaviour_later_critical_not_falling",
                later[1] + ", and cash is not falling.",
                rule_id="VR-20",
            )
        elif runway is not None and not (
            LATER_CRITICAL_RUNWAY_MONTHS[0] <= runway <= LATER_CRITICAL_RUNWAY_MONTHS[1]
        ):
            result.add(
                "behaviour_later_critical_timing",
                later[1] + f". At the recent pace it lasts {runway:.1f} months.",
                rule_id="VR-20",
                numbers={"months_of_cash_left": runway},
            )
        early_neg_proj = [w.week for w in proj if w.projected_balance < 0 and w.week <= 4]
        if early_neg_proj:
            result.add(
                "behaviour_later_critical_early_proj",
                (
                    f"Cash in the near-term forecast goes below zero in week {min(early_neg_proj)}. "
                    + later[2]
                ),
                rule_id="VR-20",
                numbers={"first_negative_projection_week": min(early_neg_proj)},
            )


def _check_answer_key(
    pack: ScenarioPack,
    answer_key: dict[str, Any],
    result: ValidationResult,
) -> None:
    """VR-11: every number in the answer key must appear in the generated data."""
    findings = answer_key.get("key_findings") or []
    months = pack.monthly_reports.months
    proj = {w.week: w.projected_balance for w in pack.cash_and_invoices.projection_from_open_invoices}
    hist = {p.week: p.balance for p in pack.cash_and_invoices.balance_history}

    for finding in findings:
        fid = finding.get("id")
        val = finding.get("value")
        week = finding.get("week")
        if fid == "cash_end" and months and val is not None:
            if not _near(float(val), months[-1].balance_sheet.assets.cash):
                result.add(
                    "answer_key_cash_end",
                    f"answer_key cash_end {val} != data {months[-1].balance_sheet.assets.cash}",
                    rule_id="VR-11",
                    numbers={"key": val, "data": months[-1].balance_sheet.assets.cash},
                )
        if fid == "first_negative_projection_week" and val is not None:
            if int(val) not in proj or proj[int(val)] >= 0:
                result.add(
                    "answer_key_neg_week",
                    f"answer_key says negative in projection week {val} but data disagrees",
                    rule_id="VR-11",
                    numbers={"week": val, "balance": proj.get(int(val))},
                )
        if fid == "first_negative_history_week" and val is not None:
            if int(val) not in hist or hist[int(val)] >= 0:
                result.add(
                    "answer_key_neg_hist",
                    f"answer_key says negative in history week {val} but data disagrees",
                    rule_id="VR-11",
                    numbers={"week": val, "balance": hist.get(int(val))},
                )
        if week is not None and fid == "lowest_projection_balance" and val is not None:
            if int(week) in proj and not _near(float(val), proj[int(week)]):
                result.add(
                    "answer_key_lowest_proj",
                    f"answer_key lowest projection {val} != week {week} data {proj[int(week)]}",
                    rule_id="VR-11",
                )
