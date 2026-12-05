FROM python:3.12-slim

WORKDIR /app

RUN apt-get update && apt-get install -y --no-install-recommends curl \
  && rm -rf /var/lib/apt/lists/* \
  && curl -LsSf https://astral.sh/uv/install.sh | sh
ENV PATH="/root/.local/bin:${PATH}"

COPY pyproject.toml uv.lock README.md ./
COPY packages ./packages
COPY apps/cli ./apps/cli
COPY apps/api ./apps/api
COPY scenarios ./scenarios
# The in-app race resolves benchmarks/matrix.task_b.json from PAYLOQ_REPO_ROOT.
COPY benchmarks ./benchmarks

RUN uv sync --package payloq-api --no-dev
# Start from the environment built above. Without --no-sync, `uv run` would try to
# download the development tools (ruff, pytest) every time the container starts.

ENV PAYLOQ_ARTIFACT_DIR=/data/artifacts
ENV PAYLOQ_REPO_ROOT=/app
EXPOSE 8000

CMD ["uv", "run", "--no-dev", "--no-sync", "uvicorn", "payloq_api.main:app", "--host", "0.0.0.0", "--port", "8000"]
