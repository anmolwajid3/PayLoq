"""C3 decision note: Generate cost fields are approved; the form is not built yet."""

from __future__ import annotations

from pathlib import Path

from payloq_llm.nl_cash_intent import repair_params_from_nl
from payloq_llm.params_coerce import coerce_parameters_dict

ROOT = Path(__file__).resolve().parents[1]
NOTE = ROOT / "docs" / "decisions" / "C3-cost-inputs.md"

CASH_CRITICAL = (
    "A small machine shop. Cash is critical within three weeks because "
    "purchase invoices fall due before sales invoices are paid."
)


def test_c3_decision_note_records_cost_field_approval() -> None:
    text = NOTE.read_text(encoding="utf-8")
    assert "Approved by Anmol" in text
    assert "approve the Generate cost fields" in text
    assert "The form is not in this change" in text
    assert "small-revenue options stay unapproved" in text
    assert "partly_fixed_costs" in text
    assert "0.9" in text


def test_c3_repair_and_coerce_do_not_force_partly_fixed_costs() -> None:
    repaired, changes = repair_params_from_nl(
        CASH_CRITICAL,
        {"monthly_revenue_start_eur": 120_000, "monthly_revenue_growth": 0.01},
    )
    assert not repaired.get("partly_fixed_costs")
    assert not any(change.get("field") == "partly_fixed_costs" for change in changes)

    coerced, _ = coerce_parameters_dict({}, CASH_CRITICAL)
    assert coerced["partly_fixed_costs"] is False
