"""The in-app race must find the Task B matrix inside the API image.

``execute_model`` passes ``repo_root`` through as ``scenarios_root``.
When the cloud judge is on, ``run_benchmark`` calls ``estimate_full_scorecard``
on that root before any model call. ``find_repo_root`` raises
``benchmarks/matrix.task_b.json not found`` unless that file is under the
API image root (``PAYLOQ_REPO_ROOT=/app``).
"""

from __future__ import annotations

import json
import shutil
from pathlib import Path

import pytest
from payloq_benchmark import cloud_cost
from payloq_benchmark.cloud_cost import estimate_full_scorecard, find_repo_root

REPO = Path(__file__).resolve().parents[1]
DOCKERFILE = REPO / "apps" / "api" / "Dockerfile"
MATRIX_REL = Path("benchmarks") / "matrix.task_b.json"
RACE_SOURCE = REPO / "apps" / "api" / "src" / "payloq_api" / "services" / "race.py"
RUNNER_SOURCE = REPO / "packages" / "benchmark" / "src" / "payloq_benchmark" / "runner.py"


def test_race_matrix_is_packaged_in_the_api_image(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    dockerfile = DOCKERFILE.read_text(encoding="utf-8")
    assert "WORKDIR /app\n" in dockerfile
    assert "ENV PAYLOQ_REPO_ROOT=/app\n" in dockerfile
    race = RACE_SOURCE.read_text(encoding="utf-8")
    runner = RUNNER_SOURCE.read_text(encoding="utf-8")
    assert "run_benchmark(config, scenarios_root=Path(repo_root))" in race
    assert "estimate_full_scorecard(root)" in runner

    image = tmp_path / "app"
    for parent in image.parents:
        assert not (parent / MATRIX_REL).is_file()
    _apply_dockerfile_copies(image, dockerfile)
    _isolate_lookup(monkeypatch, image)

    root = find_repo_root(image)
    matrix = root / MATRIX_REL
    assert root.resolve() == image.resolve()
    assert matrix.is_file()
    assert matrix.read_bytes() == (REPO / MATRIX_REL).read_bytes()
    payload = json.loads(matrix.read_text(encoding="utf-8"))
    assert isinstance(payload.get("models"), list) and payload["models"]
    assert isinstance(payload.get("scenarios"), list) and payload["scenarios"]

    estimate = estimate_full_scorecard(image)
    assert estimate["live_call"] is False
    assert estimate["matrix"] == MATRIX_REL.as_posix()

    matrix.unlink()
    with pytest.raises(FileNotFoundError, match=r"benchmarks/matrix\.task_b\.json not found"):
        find_repo_root(image)


def _apply_dockerfile_copies(image: Path, dockerfile: str) -> None:
    image.mkdir(parents=True)
    for sources, dest in _copy_instructions(dockerfile):
        destination = _image_dest(image, dest)
        if len(sources) > 1 or dest in {".", "./"}:
            destination.mkdir(parents=True, exist_ok=True)
            for src in sources:
                source = REPO / src
                _place(source, destination / source.name)
            continue
        source = REPO / sources[0]
        if source.is_dir():
            destination.mkdir(parents=True, exist_ok=True)
            for child in source.iterdir():
                _place(child, destination / child.name)
        else:
            destination.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(source, destination)


def _copy_instructions(dockerfile: str) -> list[tuple[list[str], str]]:
    instructions: list[tuple[list[str], str]] = []
    for raw in _logical_lines(dockerfile):
        line = raw.split("#", 1)[0].strip()
        if not line.startswith("COPY "):
            continue
        parts = line.split()
        if parts[1].startswith("--"):
            raise AssertionError(f"unsupported COPY flag: {line}")
        *sources, dest = parts[1:]
        if not sources:
            raise AssertionError(f"COPY needs a source: {line}")
        instructions.append((sources, dest))
    if not instructions:
        raise AssertionError("API Dockerfile has no COPY instructions")
    return instructions


def _logical_lines(dockerfile: str) -> list[str]:
    lines: list[str] = []
    buffer = ""
    for raw in dockerfile.splitlines():
        piece = raw.strip()
        if piece.endswith("\\"):
            buffer += piece[:-1].rstrip() + " "
            continue
        buffer += piece
        if buffer.strip():
            lines.append(buffer.strip())
        buffer = ""
    if buffer.strip():
        lines.append(buffer.strip())
    return lines


def _image_dest(image: Path, dest: str) -> Path:
    relative = dest.removeprefix("./")
    if relative in {"", "."}:
        return image
    return image / relative


def _place(source: Path, target: Path) -> None:
    if not source.exists():
        raise FileNotFoundError(source)
    if source.is_dir():
        shutil.copytree(source, target, dirs_exist_ok=True)
    else:
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source, target)


def _isolate_lookup(monkeypatch: pytest.MonkeyPatch, image: Path) -> None:
    """Keep the matrix lookup inside the image layout, not the host checkout."""
    package = image / "packages" / "benchmark" / "src" / "payloq_benchmark"
    package.mkdir(parents=True, exist_ok=True)
    module = package / "cloud_cost.py"
    if not module.is_file():
        module.write_text("", encoding="utf-8")
    monkeypatch.chdir(image)
    monkeypatch.setattr(cloud_cost, "__file__", str(module.resolve()))
