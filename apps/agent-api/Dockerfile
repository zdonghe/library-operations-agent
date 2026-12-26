# syntax=docker/dockerfile:1.7
# Build context is the repository root (uv workspace + synthetic policy corpus).
FROM ghcr.io/astral-sh/uv:python3.13-bookworm-slim AS build
WORKDIR /src
ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PYTHON_DOWNLOADS=never

COPY pyproject.toml uv.lock ./
COPY libs/library-ops-common/pyproject.toml ./libs/library-ops-common/
COPY apps/policy-mcp/pyproject.toml ./apps/policy-mcp/
COPY apps/agent-api/pyproject.toml ./apps/agent-api/
COPY libs/library-ops-common/src ./libs/library-ops-common/src
COPY apps/policy-mcp/src ./apps/policy-mcp/src
COPY apps/agent-api/src ./apps/agent-api/src
RUN uv sync --frozen --no-dev --no-editable --package library-agent-api

FROM python:3.13-slim AS final
WORKDIR /app
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PATH="/app/.venv/bin:$PATH" \
    LIBRARY_OPS_MODE=offline \
    AGENT_API_HOST=0.0.0.0 \
    AGENT_API_PORT=8080 \
    POLICY_CORPUS_DIR=/app/data/policies \
    CHECKPOINT_DIR=/app/state/checkpoints
RUN useradd --create-home --uid 10001 appuser \
    && mkdir -p /app/state/checkpoints \
    && chown -R appuser:appuser /app/state \
    && python -m pip install --no-cache-dir --upgrade \
        "setuptools>=78.1.1" "urllib3>=2.8.1" "msgpack>=1.2.3" \
    && python -m pip uninstall -y pip \
    && rm -rf /usr/local/lib/python3.13/site-packages/pip /usr/local/lib/python3.13/site-packages/pip-*.dist-info /usr/local/bin/pip*
COPY --from=build /src/.venv /app/.venv
COPY data/policies /app/data/policies
USER appuser
EXPOSE 8080
CMD ["python", "-m", "agent_api"]
