# gmap-tg

A personal, stateless Telegram bot that turns a Google Maps link into a location/venue and
deep-links to the major navigation apps. This repository currently ships the project skeleton:
an aiogram 3.x bot with `/start`/`/help` onboarding and a non-crashing catch-all reply — the
actual Maps-link resolving and deep-link building land in later tasks (see
`.company/GTG-001/spec.md`).

## Requirements

- Docker + Docker Compose v2 (`docker compose ...`, not the legacy `docker-compose`).
- A Telegram bot token from [@BotFather](https://t.me/BotFather). Dev and prod **must** use two
  different tokens (two separate bots) — never point both environments at the same token.

## Environment variables

`.env.example` is the single source of truth for all environment variables and their meaning —
copy it to `.env` and fill it in, do not duplicate the variable list here (it can drift out of
sync with the code). At minimum, `TELEGRAM_BOT_TOKEN` must be set; everything else has a working
default.

## Dev

```
cp .env.example .env
# edit .env and fill in TELEGRAM_BOT_TOKEN (a dev-only bot token)
docker compose up
```

Plain `docker compose up` (no `-f` flags) auto-merges `compose.override.yaml` on top of
`compose.yaml`, which gives the dev profile:

- `./bot` bind-mounted into the container at `/app/bot`.
- `LOG_LEVEL=DEBUG`.
- `restart: "no"` — a crash fails loudly instead of looping silently.

**Live-reload:** the dev profile's `command:` runs the bot under `watchfiles`
(`python -m watchfiles "python -m bot.main" /app/bot`, see `compose.override.yaml`), which
watches the bind-mounted `/app/bot` directory and restarts `python -m bot.main` inside the
running container whenever a file under `bot/` changes. Editing `./bot/*` on the host is picked
up without a manual `docker compose build`/`up --build`. This repo does not use Compose's native
`develop: { watch: ... }` — the reload mechanism is `watchfiles`, wired into the image itself
(`watchfiles` is a runtime dependency in `pyproject.toml`, not dev-only), so dev and prod share
the exact same image.

## Prod

```
docker compose -f compose.yaml -f compose.prod.yaml up -d --build
```

Explicitly passing both `-f` flags opts out of the automatic `compose.override.yaml` merge and
applies `compose.prod.yaml` instead, which gives the prod profile:

- No bind-mount — the image is self-contained; deploying a new version means rebuilding/pulling
  a new image, not just restarting the container.
- `LOG_LEVEL=INFO`.
- `restart: unless-stopped` — the bot survives a VPS reboot or crash without an external
  supervisor.

Prod secrets are still supplied at runtime only, via the same `env_file: .env` mechanism
inherited from `compose.yaml` (a separate, prod-only `.env` with a **different** bot token than
dev) — never baked into the image.

## Same image, different env

Dev and prod run the exact same Docker image built from the same `Dockerfile`; only the
environment values and the dev bind-mount/live-reload differ, via the two overlay files above.
No secret is ever declared in the `Dockerfile` or committed to the repo — only `.env.example` is
tracked; the real `.env` stays untracked and out of the image (see `.dockerignore`/`.gitignore`).

## Tests

```
uv run pytest
uv run ruff check .
uv run ruff format --check .
```
