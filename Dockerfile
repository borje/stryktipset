# syntax=docker/dockerfile:1

# ---- bygg: installera beroenden + projektet i en venv med uv ----
FROM python:3.12-alpine AS build
COPY --from=ghcr.io/astral-sh/uv:0.11.29 /uv /bin/uv
ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PYTHON_PREFERENCE=only-system \
    UV_PYTHON_DOWNLOADS=never
WORKDIR /app
# Beroenden i eget lager så att kodändringar inte bygger om dem
COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-dev --no-install-project
COPY README.md ./
COPY src ./src
RUN uv sync --frozen --no-dev --no-editable

# ---- körning: bara Python + venv, ingen uv, ingen källkod ----
FROM python:3.12-alpine
RUN adduser -D -H -u 10001 app
COPY --from=build /app/.venv /app/.venv
ENV PATH=/app/.venv/bin:$PATH \
    PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1
USER app
EXPOSE 8000
CMD ["stryktipset", "--host", "0.0.0.0", "--port", "8000"]
