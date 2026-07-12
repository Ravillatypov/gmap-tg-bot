# Single image for both dev and prod (spec sec 5.12) - only env values / bind-mount differ
# between compose.override.yaml (dev) and compose.prod.yaml, never the image itself.
#
# No secret is ever declared as ARG/ENV here - all app secrets are runtime-only, supplied
# via `env_file: .env` / VPS env at `docker run`/`compose up` time. See config.py for which
# settings that covers.
FROM python:3.12-slim

# uv: fast, lockfile-aware installer, matches uv.lock exactly (reproducible deps).
COPY --from=ghcr.io/astral-sh/uv:latest /uv /uvx /usr/local/bin/

ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    PATH="/app/.venv/bin:${PATH}"

WORKDIR /app

# Dependency layer: only the dependency manifests enter the build context here, so this
# (slow) layer is cache-hit and skipped on every rebuild that does not touch dependencies -
# in particular, editing bot/ (dev live-reload, or a normal rebuild) never re-triggers it.
COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-install-project --no-dev

# Application code layer: safe to change often, never busts the dependency layer above.
COPY bot/ ./bot/
RUN uv sync --frozen --no-dev

CMD ["uv", "run", "--no-sync", "python", "-m", "bot.main"]
