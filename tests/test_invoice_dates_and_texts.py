"""Open invoices exist on the data date, and each supplier keeps its own description."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from payloq_generator.engine import generate_pack
from payloq_generator.text_fi import PURCHASE_COUNTERPARTIES_FI, PURCHASE_DESCRIPTIONS_FI
from payloq_schemas.models import GeneratorInput
from payloq_validate.checks import validate_pack

ROOT = Path(__file__).resolve().parents[1]
PRESETS = sorted(p.parent.name for p in (ROOT / "scenarios").glob("*/input.json"))
SEEDS = (1, 2, 3, 42, 99)


def _pack(slug: str, seed: int):
    data = json.loads((ROOT / "scenarios" / slug / "input.json").read_text(encoding="utf-8"))
    return generate_pack(GeneratorInput.model_validate(data), seed=seed)


@pytest.mark.parametrize("slug", PRESETS)
@pytest.mark.parametrize("seed", SEEDS)
def test_no_open_invoice_is_issued_after_the_data_date(slug: str, seed: int):
    cash = _pack(slug, seed).cash_and_invoices
    late = [
        (inv.id, inv.issue_date)
        for inv in cash.open_invoices
        if inv.issue_date > cash.meta.as_of
    ]
    assert late == [], f"{slug} seed {seed}: issued after {cash.meta.as_of}: {late}"
    assert all(inv.issue_date <= inv.due_date for inv in cash.open_invoices)


@pytest.mark.parametrize("slug", PRESETS)
@pytest.mark.parametrize("seed", SEEDS)
def test_each_supplier_keeps_its_own_description(slug: str, seed: int):
    pack = _pack(slug, seed)
    texts = pack.input.invoice_texts
    names = list(texts.purchase_counterparties or PURCHASE_COUNTERPARTIES_FI)
    descriptions = list(texts.purchase_descriptions or PURCHASE_DESCRIPTIONS_FI)
    expected = {name: descriptions[i % len(descriptions)] for i, name in enumerate(names)}
    for inv in pack.cash_and_invoices.open_invoices:
        if inv.type == "purchase" and inv.counterparty in expected:
            assert inv.description == expected[inv.counterparty], inv


def test_validator_reports_an_invoice_issued_after_the_data_date():
    pack = _pack("good", 42)
    cash = pack.cash_and_invoices
    cash.open_invoices[0].issue_date = "2099-01-01"
    cash.open_invoices[0].due_date = "2099-02-01"
    codes = [(i.code, i.severity) for i in validate_pack(pack).issues]
    assert ("issued_after_as_of", "error") in codes
