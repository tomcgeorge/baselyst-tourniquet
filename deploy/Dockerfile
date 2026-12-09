FROM python:3.12-slim

COPY --from=ghcr.io/astral-sh/uv:latest /uv /usr/local/bin/uv
WORKDIR /app

COPY pyproject.toml uv.lock README.md LICENSE NOTICE ./
COPY src ./src
COPY runbooks ./runbooks
COPY policies ./policies
COPY bench/scenarios ./bench/scenarios

RUN uv sync --frozen --no-dev --extra server --extra claude --extra slack \
 && useradd --create-home tourniquet && chown -R tourniquet /app
USER tourniquet

ENV PATH="/app/.venv/bin:$PATH"
EXPOSE 8080
CMD ["tourniquet", "serve", "--host", "0.0.0.0", "--port", "8080"]
