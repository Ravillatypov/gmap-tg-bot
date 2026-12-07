# gmap-tg

A personal, stateless Telegram bot that turns a Google Maps or Apple Maps link into a
location/venue and deep-links to the major navigation apps. Send it a map link and it replies
with the place as a Telegram point plus one-tap buttons to open it in Waze, Uber, or Google Maps.

## What it does / How to use

Send the bot a message containing a Google Maps or Apple Maps link. The bot answers the first
link it finds in the message, whichever provider it is — a message carrying both a Google and an
Apple link gets a reply for whichever one appears earlier in the text, the other is ignored.

### Google Maps (2 formats)

- **Full URL** — any `https://` link on a `*.google.<tld>` host, where either the path starts
  with `/maps` or the host itself starts with `maps.`. This covers both
  `https://maps.google.com/...` (host starts with `maps.`) and
  `https://www.google.com/maps/place/...` (path starts with `/maps`).
- **Short link** — `https://maps.app.goo.gl/...`.

Not supported: legacy `https://goo.gl/maps/...` short links — the bot recognizes them but
replies that the format isn't supported (see error screens below). Only `maps.app.goo.gl` short
links work.

### Apple Maps (3 formats)

- **Format 1 — coordinates in the link.** A `https://maps.apple.com/...` link whose query string
  already carries a coordinate pair (`ll=`, `coordinate=`, or `q=<lat,lng>`) resolves to a point
  with no network call at all.
- **Format 2 — a place reference.** Either the `https://maps.apple/p/<id>` short link that
  iPhone's Share sheet produces, or a full `maps.apple.com` link carrying an id parameter
  (`auid=`/`place-id=`). The bot follows the short link's redirect (one retry if a trailing `.`
  got clipped off the id by message formatting) and/or fetches the Apple-hosted place page to
  read its title and coordinates from the page's metadata.
- **Format 3 — an address or search text, no coordinates or id.** A `maps.apple.com` link whose
  query string only carries `address=` and/or `q=<text>` (optionally `name=`). The bot geocodes
  that text through Google's Places API (New) Text Search, biased by an `sll=` hint on the link
  if present — **this is the one format that needs `GOOGLE_MAPS_API_KEY`**, see
  [Get secrets](#get-secrets) below. Because a geocoded point isn't a direct link/place match, the
  reply's address is prefixed with "Found by address — check the point" as a reminder to
  double-check it before navigating.

Not supported: Apple `/guides`, `/look-around`, and `/imagecollection` links, and links that carry
no coordinates, id, address, or query at all (e.g. plain directions links) — recognized as Apple
Maps links but answered with the unsupported-format error, same as a legacy `goo.gl/maps` link.

Once a link resolves, the bot replies with:

- A **venue** (place has a name) or a **location** (coordinates only, no place name) — whichever
  the link resolves to.
- The same 3 inline buttons under both venue and location replies, one per row:
  1. **Waze**
  2. **Uber**
  3. **Open in Google Maps**

  There is no Bolt button — Bolt was considered during design but dropped from MVP scope by an
  explicit product decision, so it never shipped. There is also no "Open in Apple Maps" button —
  out of scope for this iteration (US-8 candidate).

`/start` and `/help` both show the same short onboarding message, naming both Google Maps and
Apple Maps.

If the message can't be turned into a point, the bot replies with one of four short error
messages instead of a location:

- **Unsupported link format** — the message contains a link the bot recognizes as a Google Maps
  or Apple Maps link, but in a format it doesn't support (e.g. a legacy `goo.gl/maps/...` short
  link, an Apple `/guides` link — or an Apple format-3 link when `GOOGLE_MAPS_API_KEY` isn't
  configured, see below).
- **Couldn't resolve the link** — the message contains a Maps link in a supported format, but
  resolving it failed (the link is broken, expired, the request timed out, or otherwise didn't
  return coordinates).
- **Couldn't find this address** — Apple format 3 only: the geocoding request succeeded, but no
  matching place was found for the address/query text — distinct from the previous error, where
  the link itself (or the request) was the problem.
- **No link found** — the message doesn't contain a link at all, including an unrelated URL
  (e.g. `https://example.com`) that isn't a Google Maps or Apple Maps host.

## Get secrets

### Telegram bot token (required)

Dev and prod each need their **own** bot and their own token — never reuse one token/bot across
both environments.

1. Open a chat with [@BotFather](https://t.me/BotFather) on Telegram.
2. Send `/newbot` and follow the prompts (pick a display name, then a unique `...bot` username).
3. BotFather replies with an HTTP API token — copy it into `TELEGRAM_BOT_TOKEN` in your `.env`
   (see [Dev](#dev) / [Prod](#prod) below).
4. Repeat steps 2-3 a second time to create a **separate** bot for the other environment (e.g.
   `yourname_dev_bot` and `yourname_bot`), so dev and prod never share a token.

### Google Maps API key (required for Apple format 3)

`GOOGLE_MAPS_API_KEY` is **required for Apple Maps format 3** (address/query-only links, see
[What it does](#what-it-does--how-to-use) above) — without it, those links fail with the generic
"unsupported link format" error, after a WARN log line that never includes the key value itself
(`bot/resolver/__init__.py`'s
`logger.warning("Apple geocode strategy chosen but GOOGLE_MAPS_API_KEY is not configured")`).

The same key also enables an optional fallback for Google short links (`maps.app.goo.gl`) whose
destination carries only a place name/address (no coordinates in the URL — typical for `ftid`
place links); leaving the key empty just disables that fallback, Google links otherwise work the
same as always.

Both uses go through the same endpoint: the Places API (New) **Text Search** endpoint
(`places:searchText`, `bot/resolver/resolve_api.py`). This needs:

1. **"Places API (New)"** enabled on the key's project.
2. **Billing enabled** on that project — Places API (New) requires a billing account on the
   project (even within any free monthly usage); a key without billing returns a 401/403 that the
   bot folds into the generic "couldn't resolve the link" error. It's not silent, though: the bot
   logs a WARN line — `Places searchText returned %s - check GOOGLE_MAPS_API_KEY config`
   (`bot/resolver/resolve_api.py`) — on exactly that response, which is the way to notice a
   billing/key problem rather than a genuinely broken link.

To get a key:

1. Open the [Google Cloud Console](https://console.cloud.google.com/) and create (or select) a
   project.
2. Enable **billing** for that project, then enable the **Places API (New)** API.
3. Go to **APIs & Services > Credentials**, create an **API key**, and (recommended) restrict it
   to the Places API (New).
4. Copy the key into `GOOGLE_MAPS_API_KEY` in your `.env`.

## Requirements

- Docker + Docker Compose v2 (`docker compose ...`, not the legacy `docker-compose`).
- A Telegram bot token from [@BotFather](https://t.me/BotFather). Dev and prod **must** use two
  different tokens (two separate bots) — never point both environments at the same token.

## Environment variables

`.env.example` is the **primary source of truth** for all environment variables — copy it to
`.env` and fill it in. If the table below and `.env.example` ever disagree, `.env.example` (and
`bot/config.py`) win; the table exists only as a quick-reference summary. At minimum,
`TELEGRAM_BOT_TOKEN` must be set; everything else has a working default.

| Var | Required | Default | Purpose |
| --- | --- | --- | --- |
| `TELEGRAM_BOT_TOKEN` | yes | — | Bot token from [@BotFather](https://t.me/BotFather); dev and prod use different tokens (different bots). |
| `GOOGLE_MAPS_API_KEY` | no, but **required for Apple format 3** | `None` (empty string is treated as unset) | Places API (New) Text Search key (`places:searchText`). Required for Apple Maps format-3 links (address/query only, needs "Places API (New)" + billing on the project); also enables the Google `ftid`-only short-link fallback. Empty = Apple format 3 answers with the unsupported-format error, Google falls back to follow-redirect only. |
| `LOG_LEVEL` | no | `INFO` (the **dev** overlay, `compose.override.yaml`, forces `DEBUG`; the **prod** overlay, `compose.prod.yaml`, explicitly sets `INFO`) | Logging verbosity. |
| `HTTP_TIMEOUT` | no | `6` (seconds) | Timeout for a single outgoing HTTP request (latency NFR). |
| `RESOLVE_DEADLINE` | no | `8` (seconds) | Overall deadline for one `resolve()` call — every network hop (redirect follow, place-page fetch, geocode request) together must finish within this, or the attempt collapses to the "couldn't resolve the link" error. |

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
dev) — never baked into the image, never committed to the repo, and not the same `.env` used for
local dev.

### Updating prod

To deploy a new version on the VPS, pull the latest code and rebuild/restart with the same `-f`
flags as the first deploy:

```
git pull && docker compose -f compose.yaml -f compose.prod.yaml up -d --build
```

## Same image, different env

Dev and prod run the exact same Docker image built from the same `Dockerfile`; only the
environment values and the dev bind-mount/live-reload differ, via the two overlay files above.
No secret is ever declared in the `Dockerfile` or committed to the repo — only `.env.example` is
tracked; the real `.env` stays untracked and out of the image (see `.dockerignore`/`.gitignore`).

## Observability

There is no health/HTTP endpoint (the bot is a long-polling process, not a server) — reading
`docker compose logs` (or `docker compose -f compose.yaml -f compose.prod.yaml logs -f` in prod)
is the **only** way to observe what the bot is doing.

Every stdout line is exactly **one JSON object**, never free text (`JsonLogFormatter`). Standard
fields present on every line: `ts` (ISO-8601 UTC timestamp), `level`, `logger`, `message`. Event
log lines additionally carry `event` (the event name, matching `message`) so you can filter on
it directly, e.g. `jq 'select(.event == "link_resolved")'`. Two events, emitted from
`bot/handlers/message.py`, add extra fields on top of those standard ones:

- **`link_received`** (`bot/handlers/message.py:55`) — logged right after a message is scanned
  for a link, before resolving it.
  - `format` — the detected link shape: `full_url`, `short_link`, `unsupported_link`, or
    `no_link`.
  - `provider` — `google`, `apple`, or `null` when `format` is `no_link`.
- **`link_resolved`** (`bot/handlers/message.py:80-89`) — logged after the resolve attempt
  finishes.
  - `format`, `provider` — same meaning and values as on `link_received`, for this message.
  - `outcome` — `success`, or one of the resolve-error kinds: `not_a_link`,
    `unsupported_format`, `resolve_failed`, or `place_not_found` (Apple format 3 only: the
    geocoding request succeeded but matched no place).
  - `point_source` — how the point was obtained: `link` (coordinates from the URL, or Google's
    `ftid` fallback via Places),
    `link_weak` (a weaker coordinate hint, e.g. Apple's `sll=`), `place_page` (fetched from
    Apple's place page), `geocoded` (via Places Text Search), or `null` on any error outcome.
  - `kind` — `venue` (place has a name), `location` (coordinates only), or `null` on any error
    outcome.
  - `latency_ms` — time in milliseconds spent inside the resolve call (does not include sending
    the "typing" indicator).

A venue whose `point_source` is `geocoded` or `link_weak` has its address prefixed with
"Found by address — check the point" (`bot/replies/texts.py`'s `CHECK_POINT_MARK`) — those two
sources aren't a direct link/place match, so the reply asks you to double-check the point.

Apple format 3 without a configured `GOOGLE_MAPS_API_KEY` still emits a `link_resolved` event —
with `outcome=unsupported_format`, `provider=apple`, and `point_source=null` — it never reaches
`outcome=place_not_found`, since the geocode request never gets made. That event is accompanied
by an extra WARN log line from `bot.resolver`, see [Get secrets](#get-secrets) above.

**Privacy invariant:** neither event ever includes the raw message text or the (original or
resolved) URL — only the fields listed above, plus the standard `ts`/`level`/`logger`/`message`/
`event` keys (`message` and `event` are both just the event name, e.g. `"link_resolved"`).

Example: filter for resolve failures with `jq` (`kind` is `null`, no URL/text field exists to
show):

```
docker compose logs bot | jq -c 'select(.event == "link_resolved" and .outcome != "success")'
# {"ts":"...","level":"INFO","logger":"bot.handlers.message","message":"link_resolved",
#  "event":"link_resolved","format":"short_link","provider":"google","outcome":"resolve_failed",
#  "point_source":null,"latency_ms":842,"kind":null}
```

## Tests

```
uv run pytest
uv run ruff check .
uv run ruff format --check .
```
