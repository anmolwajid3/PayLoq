"""A failed or restarted comparison keeps the models that already finished."""

import json

from payloq_api.services import race
from payloq_api.services.scorecards import board_path


def test_failed_run_keeps_finished_models(tmp_path):
    race._write_job(tmp_path, {"status": "running"})
    race._write_partial(tmp_path, [{"model": "qwen2.5:0.5b"}], [])
    race._finish(tmp_path, status="failed", error="boom")
    board = json.loads(board_path(tmp_path).read_text(encoding="utf-8"))
    assert [row["model"] for row in board["rows"]] == ["qwen2.5:0.5b"]
    assert not race.partial_board_path(tmp_path).exists()


def test_restart_keeps_finished_models(tmp_path):
    race._write_job(tmp_path, {"status": "running"})
    race._write_partial(tmp_path, [{"model": "llama3.2:1b"}], [])
    race.reconcile_stale_race(tmp_path)
    board = json.loads(board_path(tmp_path).read_text(encoding="utf-8"))
    assert [row["model"] for row in board["rows"]] == ["llama3.2:1b"]
    assert race._read_job(tmp_path)["status"] == "failed"


def test_empty_partial_does_not_wipe_saved_board(tmp_path):
    path = board_path(tmp_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"rows": [{"model": "mistral:7b"}], "by_scenario": []}), encoding="utf-8")
    race._write_job(tmp_path, {"status": "running"})
    race._write_partial(tmp_path, [], [])
    race._finish(tmp_path, status="failed", error="boom")
    board = json.loads(path.read_text(encoding="utf-8"))
    assert [row["model"] for row in board["rows"]] == ["mistral:7b"]
