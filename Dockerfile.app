# The web app with the agent. The same image runs the executor: python -m server.executor
FROM node:22-slim AS page
WORKDIR /web
COPY web/package.json web/package-lock.json ./
RUN npm ci
COPY web/ ./
RUN npm run build

FROM python:3.11-slim-trixie
# git computes the change that undoes a deploy. It needs 2.40, so not Debian bookworm.
RUN apt-get update && apt-get install -y --no-install-recommends git && rm -rf /var/lib/apt/lists/*
COPY --from=ghcr.io/astral-sh/uv:0.11 /uv /bin/uv
WORKDIR /app
COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-dev --compile-bytecode --no-cache
# Only what runs. The eval answers and the shop's fault switches stay out.
COPY agent agent
COPY mcp_servers mcp_servers
COPY server server
COPY recordings recordings
COPY --from=page /web/dist web/dist
RUN python -m compileall -q agent mcp_servers server \
    && useradd --create-home app && mkdir var && chown app var
USER app
ENV PATH="/app/.venv/bin:$PATH" PYTHONUNBUFFERED=1 HOST=0.0.0.0 LIVE_SHOP=false SET_UP_DATABASE=false
ARG VERSION=unknown
ENV VERSION=$VERSION
CMD ["python", "-m", "server"]
