"""Client format, stage 4: chat figures include the client-format numbers."""

from __future__ import annotations

from pathlib import Path

from payloq_generator.client_format import build_client_files
from payloq_generator.engine import generate_pack, load_input
from payloq_llm.answer_checker import check_answer, number_in_figures
from payloq_llm.chat_demo import (
    CLIENT_FORMAT_KEY,
    build_chat_figures,
    client_format_figures,
    run_chat_demo,
)

ROOT = Path(__file__).resolve().parents[1]


def _pack():
    return generate_pack(load_input(ROOT / "scenarios" / "good" / "input.json"), seed=42)


def test_no_client_files_leaves_figures_unchanged() -> None:
    pack = _pack()
    assert CLIENT_FORMAT_KEY not in build_chat_figures(pack)
    assert CLIENT_FORMAT_KEY not in build_chat_figures(pack, {})


def test_client_figures_match_client_json() -> None:
    pack = _pack()
    client = build_client_files(pack)
    figures = build_chat_figures(pack, client)
    block = figures[CLIENT_FORMAT_KEY]
    ar = client["accounts_receivable.json"]
    assert block["receivables_aging"]["totalOpenAmount"] == ar["totalOpenAmount"]
    forecast = client["cashflow_forecast.json"]
    assert block["daily_forecast_days"] == len(forecast)
    assert block["daily_forecast_end_balance"] == forecast[-1]["balance"]
    lowest = min(r["balance"] for r in forecast)
    assert block["daily_forecast_lowest"]["balance"] == lowest


def test_client_figures_are_groundable_by_checker() -> None:
    pack = _pack()
    client = build_client_files(pack)
    block = client_format_figures(client)
    figures = build_chat_figures(pack, client)
    total = block["receivables_aging"]["totalOpenAmount"]
    assert number_in_figures(total, figures)


def test_stub_chat_answers_with_client_figures_and_passes_checker() -> None:
    pack = _pack()
    client = build_client_files(pack)
    result = run_chat_demo(
        pack,
        question="Mikä on lyhyen aikavälin ennuste?",
        language="fi",
        llm="stub",
        client_files=client,
    )
    assert CLIENT_FORMAT_KEY in result.figures
    assert check_answer(result.answer, result.figures) == []
