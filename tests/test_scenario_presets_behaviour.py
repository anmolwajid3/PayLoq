"""Ready-made scenarios behave as their descriptions say, and the data looks like a ledger."""

from __future__ import annotations

import itertools
import json
from pathlib import Path
from types import SimpleNamespace

import pytest
from payloq_api.services.chat import benchmark_recommendation
from payloq_generator.engine import generate_pack, load_input
from payloq_schemas.cash_runway import average_monthly_cash_fall, months_of_cash_left
from payloq_schemas.field_map import build_field_summary_rows

SCENARIOS = Path(__file__).resolve().parents[1] / "scenarios"
PRESETS = ("good", "weak", "cash_critical", "cash_turning_critical_later")


@pytest.mark.parametrize("name", PRESETS)
def test_preset_ends_near_its_stated_target(name: str) -> None:
    inp = load_input(SCENARIOS / name / "input.json")
    pack = generate_pack(inp, seed=42)
    ending = pack.monthly_reports.months[-1].balance_sheet.assets.cash
    target = inp.parameters_from_language_model.target_cash_at_end_eur
    assert abs(ending - target) <= 0.05 * target, (ending, target)


def test_good_stays_above_its_bank_minimum() -> None:
    inp = load_input(SCENARIOS / "good" / "input.json")
    pack = generate_pack(inp, seed=42)
    floor = inp.parameters_from_language_model.covenant_min_cash_eur
    assert all(m.balance_sheet.assets.cash >= floor for m in pack.monthly_reports.months)


def test_cash_critical_is_tight_now_and_negative_within_four_weeks() -> None:
    inp = load_input(SCENARIOS / "cash_critical" / "input.json")
    pack = generate_pack(inp, seed=42)
    months = pack.monthly_reports.months
    assert sum(m.income_statement.net_result for m in months) > 0
    assert months[-1].balance_sheet.assets.cash < months[0].balance_sheet.assets.cash
    negative = [
        w.week
        for w in pack.cash_and_invoices.projection_from_open_invoices
        if w.projected_balance < 0
    ]
    assert negative and negative[0] <= 4


def test_rising_dso_ties_up_cash_in_receivables() -> None:
    inp = load_input(SCENARIOS / "cash_turning_critical_later" / "input.json")
    params = inp.parameters_from_language_model
    assert params.days_sales_outstanding_end > params.days_sales_outstanding
    months = generate_pack(inp, seed=42).monthly_reports.months
    days = [
        m.balance_sheet.assets.receivables / (m.income_statement.revenue * 1.255) * 30
        for m in months
    ]
    assert days[0] == pytest.approx(params.days_sales_outstanding, abs=0.5)
    assert days[-1] == pytest.approx(params.days_sales_outstanding_end, abs=0.5)
    assert all(b > a for a, b in itertools.pairwise(days))


def test_flat_dso_is_unchanged_when_no_end_value_is_given() -> None:
    inp = load_input(SCENARIOS / "good" / "input.json")
    assert inp.parameters_from_language_model.days_sales_outstanding_end is None
    months = generate_pack(inp, seed=42).monthly_reports.months
    days = {
        round(m.balance_sheet.assets.receivables / (m.income_statement.revenue * 1.255) * 30, 1)
        for m in months
    }
    assert days == {inp.parameters_from_language_model.days_sales_outstanding}


def test_presets_do_not_share_one_invoice_ledger() -> None:
    ledgers = {}
    for name in PRESETS:
        pack = generate_pack(load_input(SCENARIOS / name / "input.json"), seed=42)
        invoices = pack.cash_and_invoices.open_invoices
        ledgers[name] = (
            len(invoices),
            tuple(i.counterparty for i in invoices if i.type == "sales")[:3],
        )
        sales = sorted(i.amount_incl_vat for i in invoices if i.type == "sales")
        steps = {round(b - a, 0) for a, b in itertools.pairwise(sales)}
        assert len(steps) > 2, f"{name}: sales amounts rise in even steps {steps}"
        assert 15 <= len(invoices) <= 25
    assert len(set(ledgers.values())) == len(ledgers), ledgers


def test_slow_payers_leave_more_invoices_overdue() -> None:
    def overdue(name: str) -> int:
        pack = generate_pack(load_input(SCENARIOS / name / "input.json"), seed=42)
        return sum(1 for i in pack.cash_and_invoices.open_invoices if i.status == "overdue")

    assert overdue("cash_turning_critical_later") > overdue("good")


def test_same_seed_same_pack() -> None:
    inp = load_input(SCENARIOS / "weak" / "input.json")
    a = generate_pack(inp, seed=7).cash_and_invoices.model_dump()
    b = generate_pack(inp, seed=7).cash_and_invoices.model_dump()
    assert a == b


def test_months_of_cash_left() -> None:
    assert average_monthly_cash_fall([120, 110, 100, 90]) == pytest.approx(10)
    assert months_of_cash_left([120, 110, 100, 90]) == 9.0
    assert months_of_cash_left([90, 100, 110]) is None  # growing
    assert months_of_cash_left([50, 20, -10]) is None  # already below zero
    assert months_of_cash_left([100]) is None
    # A one-off purchase in the window is not a monthly trend.
    assert months_of_cash_left([200, 190, 100, 95], one_off_outflows=[0, 0, 80, 0]) == 11.4
    assert months_of_cash_left([200, 210, 120, 125], one_off_outflows=[0, 0, 100, 0]) is None


def test_field_summary_reads_values_the_way_the_generator_does() -> None:
    params = json.loads((SCENARIOS / "weak" / "input.json").read_text())[
        "parameters_from_language_model"
    ]
    rows = {r["input_name"]: r for r in build_field_summary_rows(params=params, lang="fi")}
    assert rows["growth_per_month_percent"]["display_en"] == "-1.2%"
    assert rows["one_off_events"]["display_en"] == "70 000.00 € · month 2 · outflow"
    assert rows["one_off_events"]["display_fi"] == "70 000.00 € · kuukausi 2 · maksu ulos"
    assert rows["dso_days"]["display_en"] == "47 days"
    assert rows["dso_days"]["display_fi"] == "47 pv"


def test_chat_recommendation_falls_back_to_the_scorecard_leader(
    tmp_path: Path, monkeypatch
) -> None:
    run = SimpleNamespace(artifact_dir=None, pack_summary={"scenario": "good"})
    assert benchmark_recommendation(run, tmp_path) is None
    board = tmp_path / "scorecards" / "board.json"
    board.parent.mkdir(parents=True)
    board.write_text(json.dumps({"rows": [{"model": "leader-model"}]}), encoding="utf-8")
    monkeypatch.setattr(
        "payloq_benchmark.ranking.select_top_ranked", lambda rows, **_: [{"model": "leader-model"}]
    )
    assert benchmark_recommendation(run, tmp_path) == "leader-model"


def test_chat_uses_the_benchmark_best_before_the_run_winner(tmp_path: Path, monkeypatch) -> None:
    run_dir = tmp_path / "run_1"
    run_dir.mkdir()
    (run_dir / "comparison.json").write_text(
        json.dumps({"recommended_model": "run-winner"}), encoding="utf-8"
    )
    run = SimpleNamespace(artifact_dir=str(run_dir), pack_summary={"scenario": "good"})
    # No benchmark yet: the run's own comparison decides.
    assert benchmark_recommendation(run, tmp_path) == "run-winner"
    board = tmp_path / "scorecards" / "board.json"
    board.parent.mkdir(parents=True)
    board.write_text(json.dumps({"rows": [{"model": "leader-model"}]}), encoding="utf-8")
    monkeypatch.setattr(
        "payloq_benchmark.ranking.select_top_ranked", lambda rows, **_: [{"model": "leader-model"}]
    )
    assert benchmark_recommendation(run, tmp_path) == "leader-model"


@pytest.mark.parametrize("name", PRESETS)
@pytest.mark.parametrize("seed", [1, 42, 99])
def test_presets_have_no_warnings(name: str, seed: int) -> None:
    from payloq_validate.checks import validate_pack

    result = validate_pack(generate_pack(load_input(SCENARIOS / name / "input.json"), seed=seed))
    assert [i.code for i in result.issues if i.severity == "warning"] == []


def test_profitable_but_negative_cash_is_a_note_not_a_warning() -> None:
    from payloq_validate.checks import validate_pack

    pack = generate_pack(load_input(SCENARIOS / "cash_critical" / "input.json"), seed=42)
    notes = [i for i in validate_pack(pack).issues if i.code == "profitable_with_negative_cash"]
    assert notes and all(i.severity == "info" for i in notes)
