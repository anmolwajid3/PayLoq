"""Accounting entries (double-entry journal) built from the monthly reports.

Work order, "if time allows": accounting entries as an additional dataset. Code
calculates them from figures already in the pack, so nothing here is invented:

* every income statement line becomes an entry against the account it belongs to;
* every change in a balance sheet line between months becomes a settlement entry
  (customer payments, supplier payments, investments, loan changes, ...);
* sales and purchases of materials and services carry Finnish VAT.

Account numbers follow a simplified Finnish chart of accounts. Each entry balances
(debits equal credits), each month's income statement accounts add up to the
income statement, and each closing balance equals the balance sheet line.
``journal_problems`` checks all three.

The opening balances are worked out from the first month: its closing balance
sheet with that month's result taken out of equity and cash, so the first month's
entries lead to its closing balance sheet like every other month.
"""

from __future__ import annotations

from collections.abc import Iterable
from typing import Any

from payloq_schemas.constants import MONEY_TOLERANCE_EUR, VAT_RATE_FI

# Account number -> (Finnish name, English name, kind). Kind is "balance" or "result".
ACCOUNTS: dict[str, tuple[str, str, str]] = {
    "1100": ("Koneet ja kalusto", "Machinery and equipment", "balance"),
    "1500": ("Vaihto-omaisuus", "Inventory", "balance"),
    "1700": ("Myyntisaamiset", "Trade receivables", "balance"),
    "1910": ("Pankkitili", "Bank account", "balance"),
    "2000": ("Oma pääoma", "Equity", "balance"),
    "2600": ("Lainat rahoituslaitoksilta", "Loans from financial institutions", "balance"),
    "2870": ("Ostovelat", "Trade payables", "balance"),
    "2939": (
        "Muut lyhytaikaiset velat (ALV, verot)",
        "Other current liabilities (VAT, tax)",
        "balance",
    ),
    "3000": ("Liikevaihto", "Revenue", "result"),
    "4000": ("Aineet ja palvelut", "Materials and services", "result"),
    "5000": ("Henkilöstökulut", "Personnel costs", "result"),
    "6800": ("Poistot", "Depreciation", "result"),
    "7000": ("Liiketoiminnan muut kulut", "Other operating costs", "result"),
    "9400": ("Korkokulut", "Interest expense", "result"),
    "9900": ("Tuloverot", "Income tax", "result"),
}

# Balance sheet line -> account; natural sign +1 for assets (debit), -1 for the rest.
_BALANCE_ACCOUNTS: tuple[tuple[str, str, str, int], ...] = (
    ("assets", "fixed_assets", "1100", 1),
    ("assets", "inventory", "1500", 1),
    ("assets", "receivables", "1700", 1),
    ("assets", "cash", "1910", 1),
    ("equity_and_liabilities", "equity", "2000", -1),
    ("equity_and_liabilities", "loans", "2600", -1),
    ("equity_and_liabilities", "payables", "2870", -1),
    ("equity_and_liabilities", "other_current_liabilities", "2939", -1),
)

# Income statement line -> account; +1 for costs (debit), -1 for revenue (credit).
_RESULT_ACCOUNTS: tuple[tuple[str, str, int], ...] = (
    ("revenue", "3000", -1),
    ("materials_and_services", "4000", 1),
    ("personnel_costs", "5000", 1),
    ("other_operating_costs", "7000", 1),
    ("depreciation", "6800", 1),
    ("interest_expense", "9400", 1),
    ("income_tax", "9900", 1),
)

# Entry descriptions (Finnish, English).
_TEXT: dict[str, tuple[str, str]] = {
    "opening": ("Avaavat saldot", "Opening balances"),
    "sales": ("Myynti asiakkaille (sis. ALV)", "Sales to customers (incl. VAT)"),
    "purchases": (
        "Aine- ja palveluostot (sis. ALV)",
        "Purchases of materials and services (incl. VAT)",
    ),
    "personnel": ("Palkat ja henkilösivukulut", "Wages and staff costs"),
    "other_costs": ("Liiketoiminnan muut kulut", "Other operating costs"),
    "depreciation": ("Poistot", "Depreciation"),
    "interest": ("Korkokulut", "Interest"),
    "income_tax": ("Kauden tulovero", "Income tax for the month"),
    "customer_payments": ("Asiakkaiden maksut", "Payments from customers"),
    "supplier_payments": ("Maksut toimittajille", "Payments to suppliers"),
    "inventory": ("Varaston muutos", "Change in inventory"),
    "investments": ("Investoinnit", "Investments"),
    "loans": ("Lainojen muutos", "Change in loans"),
    "tax_payments": ("ALV- ja veromaksut", "VAT and tax payments"),
    "equity": ("Oman pääoman muutos", "Change in equity"),
}


def _value(obj: Any, *path: str) -> float:
    for key in path:
        obj = obj.get(key) if isinstance(obj, dict) else getattr(obj, key, None)
    try:
        return float(obj or 0.0)
    except (TypeError, ValueError):
        return 0.0


def _month_dict(month: Any) -> dict[str, Any]:
    if isinstance(month, dict):
        return month
    return month.model_dump() if hasattr(month, "model_dump") else dict(month)


def _cents(value: float) -> float:
    return round(value + 0.0, 2)


def _entry(
    number: int, month: str, kind: str, moves: Iterable[tuple[str, float]]
) -> dict[str, Any] | None:
    """One balanced entry. A positive move debits the account, a negative one credits it."""
    rounded = [(account, _cents(amount)) for account, amount in moves]
    # Rounding to cents must not unbalance the entry: the bank account (or else the
    # largest line) takes the leftover cent.
    leftover = _cents(sum(amount for _account, amount in rounded))
    if leftover and rounded:
        accounts = [account for account, _amount in rounded]
        at = (
            accounts.index("1910")
            if "1910" in accounts
            else max(range(len(rounded)), key=lambda i: abs(rounded[i][1]))
        )
        rounded[at] = (rounded[at][0], _cents(rounded[at][1] - leftover))
    lines = []
    for account, amount in rounded:
        if abs(amount) < 0.005:
            continue
        lines.append(
            {
                "account": account,
                "account_name_fi": ACCOUNTS[account][0],
                "account_name_en": ACCOUNTS[account][1],
                "debit": amount if amount > 0 else 0.0,
                "credit": -amount if amount < 0 else 0.0,
            }
        )
    if not lines:
        return None
    fi, en = _TEXT[kind]
    return {
        "id": f"JE-{month}-{number:02d}",
        "month": month,
        "kind": kind,
        "description_fi": fi,
        "description_en": en,
        "lines": lines,
    }


def _closing(month: dict[str, Any]) -> dict[str, float]:
    """Closing balance per balance account, debit positive."""
    bs = month.get("balance_sheet") or {}
    return {
        account: sign * _value(bs, side, line) for side, line, account, sign in _BALANCE_ACCOUNTS
    }


def build_journal(months: Iterable[Any], *, vat_rate: float = VAT_RATE_FI) -> dict[str, Any]:
    """Accounting entries for every month, plus opening and closing balances."""
    rows = [_month_dict(m) for m in months]
    entries: list[dict[str, Any]] = []
    if not rows:
        return {
            "vat_rate": vat_rate,
            "accounts": _account_list(),
            "opening_balances": {},
            "entries": [],
        }

    first = rows[0]
    first_inc = first.get("income_statement") or {}
    first_result = sum(-sign * _value(first_inc, line) for line, _account, sign in _RESULT_ACCOUNTS)
    opening = _closing(first)
    # Take the first month's result back out of equity (credit side) and cash.
    opening["2000"] += first_result
    opening["1910"] -= first_result
    opening = {account: _cents(amount) for account, amount in opening.items()}
    opening_entry = _entry(0, first["month"], "opening", opening.items())
    if opening_entry is not None:
        entries.append(opening_entry)

    balance = dict(opening)
    result_to_date = 0.0
    for row in rows:
        month = str(row.get("month") or "")
        inc = row.get("income_statement") or {}
        revenue = _cents(_value(inc, "revenue"))
        materials = _cents(_value(inc, "materials_and_services"))
        sales_vat = _cents(revenue * vat_rate)
        purchase_vat = _cents(materials * vat_rate)
        month_entries = [
            ("sales", [("1700", revenue + sales_vat), ("3000", -revenue), ("2939", -sales_vat)]),
            (
                "purchases",
                [
                    ("4000", materials),
                    ("2939", purchase_vat),
                    ("2870", -(materials + purchase_vat)),
                ],
            ),
            (
                "personnel",
                [
                    ("5000", _value(inc, "personnel_costs")),
                    ("1910", -_value(inc, "personnel_costs")),
                ],
            ),
            (
                "other_costs",
                [
                    ("7000", _value(inc, "other_operating_costs")),
                    ("1910", -_value(inc, "other_operating_costs")),
                ],
            ),
            (
                "depreciation",
                [("6800", _value(inc, "depreciation")), ("1100", -_value(inc, "depreciation"))],
            ),
            (
                "interest",
                [
                    ("9400", _value(inc, "interest_expense")),
                    ("1910", -_value(inc, "interest_expense")),
                ],
            ),
            (
                "income_tax",
                [("9900", _value(inc, "income_tax")), ("2939", -_value(inc, "income_tax"))],
            ),
        ]
        moved: dict[str, float] = {}
        built: list[dict[str, Any]] = []
        for kind, moves in month_entries:
            entry = _entry(len(built) + 1, month, kind, moves)
            if entry is None:
                continue
            built.append(entry)
            for line in entry["lines"]:
                moved[line["account"]] = (
                    moved.get(line["account"], 0.0) + line["debit"] - line["credit"]
                )

        # Settle every balance account to the month's closing balance sheet.
        closing = _closing(row)
        # The result as booked on the result accounts (in cents), so rounding in the
        # reported net result cannot leave cash a cent off.
        result_to_date -= sum(
            line["debit"] - line["credit"]
            for entry in built
            for line in entry["lines"]
            if ACCOUNTS[line["account"]][2] == "result"
        )
        gap = {
            account: closing[account] - balance.get(account, 0.0) - moved.get(account, 0.0)
            for account in closing
            if account != "1910"
        }
        # Result accounts stay open, so equity on the books is the balance sheet equity
        # less the result so far; only changes beyond the result are settled here.
        gap["2000"] = closing["2000"] - balance.get("2000", 0.0) + result_to_date
        settlements = (
            ("customer_payments", "1700"),
            ("supplier_payments", "2870"),
            ("inventory", "1500"),
            ("investments", "1100"),
            ("loans", "2600"),
            ("tax_payments", "2939"),
            ("equity", "2000"),
        )
        for kind, account in settlements:
            amount = gap.get(account, 0.0)
            entry = _entry(len(built) + 1, month, kind, [(account, amount), ("1910", -amount)])
            if entry is not None:
                built.append(entry)
        entries.extend(built)
        for entry in built:
            for line in entry["lines"]:
                account = line["account"]
                if ACCOUNTS[account][2] == "balance":
                    balance[account] = balance.get(account, 0.0) + line["debit"] - line["credit"]
        balance = {account: _cents(amount) for account, amount in balance.items()}

    return {
        "vat_rate": vat_rate,
        "note_fi": (
            "Kirjaukset on laskettu kuukausiraporteista. Avaavat saldot on johdettu "
            "ensimmäisen kuukauden taseesta."
        ),
        "note_en": (
            "Entries are calculated from the monthly reports. Opening balances are worked "
            "out from the first month's balance sheet."
        ),
        "accounts": _account_list(),
        "opening_balances": opening,
        "entries": entries,
    }


def _account_list() -> list[dict[str, str]]:
    return [
        {"account": number, "name_fi": fi, "name_en": en, "kind": kind}
        for number, (fi, en, kind) in ACCOUNTS.items()
    ]


def monthly_account_totals(journal: dict[str, Any]) -> dict[str, dict[str, float]]:
    """Per month: movement per income statement account and closing balance per balance account.

    Result accounts are not closed into equity during the period, so equity (2000) is
    reported with the result so far added, the way the balance sheet shows it.
    """
    balance: dict[str, float] = {}
    result_debits = 0.0
    out: dict[str, dict[str, float]] = {}
    for entry in journal.get("entries") or []:
        month = str(entry.get("month") or "")
        totals = out.setdefault(month, {})
        for line in entry.get("lines") or []:
            account = str(line.get("account"))
            amount = float(line.get("debit") or 0.0) - float(line.get("credit") or 0.0)
            if ACCOUNTS.get(account, ("", "", "result"))[2] == "balance":
                balance[account] = balance.get(account, 0.0) + amount
            else:
                totals[account] = totals.get(account, 0.0) + amount
                result_debits += amount
        for account, amount in balance.items():
            totals[account] = amount + (result_debits if account == "2000" else 0.0)
    return out


def journal_problems(
    journal: dict[str, Any], months: Iterable[Any], *, tolerance: float = MONEY_TOLERANCE_EUR
) -> list[str]:
    """Plain sentences for every way the journal fails to tie to the monthly reports."""
    problems: list[str] = []
    for entry in journal.get("entries") or []:
        debit = sum(float(line.get("debit") or 0.0) for line in entry.get("lines") or [])
        credit = sum(float(line.get("credit") or 0.0) for line in entry.get("lines") or [])
        if abs(debit - credit) >= 0.005:
            problems.append(
                f"Entry {entry.get('id')} does not balance: debits {debit:.2f}, credits {credit:.2f}."
            )
    totals = monthly_account_totals(journal)
    for row in (_month_dict(m) for m in months):
        month = str(row.get("month") or "")
        got = totals.get(month, {})
        inc = row.get("income_statement") or {}
        for line, account, sign in _RESULT_ACCOUNTS:
            expected = _value(inc, line)
            actual = sign * got.get(account, 0.0)
            if abs(actual - expected) > tolerance:
                problems.append(
                    f"{month}: account {account} ({ACCOUNTS[account][1]}) totals {actual:.2f}, "
                    f"but the income statement shows {expected:.2f}."
                )
        for side, line, account, sign in _BALANCE_ACCOUNTS:
            expected = _value(row, "balance_sheet", side, line)
            actual = sign * got.get(account, 0.0)
            if abs(actual - expected) > tolerance:
                problems.append(
                    f"{month}: account {account} ({ACCOUNTS[account][1]}) closes at {actual:.2f}, "
                    f"but the balance sheet shows {expected:.2f}."
                )
    return problems
