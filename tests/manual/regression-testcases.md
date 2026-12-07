# Manual regression test-case pack (~50 real links) — US-1 / US-2 / US-3

This is a **human-run, doc-only** deliverable (no automated test in `tests/`). The author
(single owner of this personal tool) collects ~50 real Google Maps links they actually
received in chats over time, pastes them into this file in place of the placeholders below,
sends each one to the bot, and records the verdict. This is the "concierge measurement" of
resolving-risk A3 described in `mvp.md` and the fit-criterion gate for shipping the MVP.

Sources: `definition/mvp.md` (fit-criterion), `definition/analytics-spec.md` (events/metrics),
`definition/prd.md` (US-1/US-2/US-3, metrics 1-4), `definition/ux/screens.md` (S-1/S-2/S-4 texts).

## Scope note — Bolt is NOT in this build

`GTG-007.md`'s acceptance text mentions a "Waze/Uber/Bolt/Open-in-GMaps" keyboard — that phrasing
is **stale**. The actual S-1 keyboard shipped in this branch (`bot/replies/keyboards.py::build_s1_keyboard`,
decision GTG-004 spec.md §4.1 variant B) has exactly **three** buttons:

```
row 1: Waze
row 2: Uber
row 3: Open in Google Maps
```

Bolt was dropped from MVP scope by an explicit owner decision. Every "check the buttons" step
below refers to these 3 buttons only — do not expect a Bolt button, and do not treat its absence
as a bug.

---

## 1. Positive cases — ~50 links, 2 formats (25 full URL + 25 `maps.app.goo.gl`)

Each row is one test case (`seq_id`). Replace the `<paste ... here>` placeholder with a real
link the author actually received, fill in the expected place (name/address you know to be
correct from having opened the link yourself beforehand), then run the steps in §2 and record
the verdict in the last column.

- `format` is fixed per block (`full_url` for `FU-*`, `short_link` for `SL-*`) — this is the
  same value the bot logs as `link_received.format` / `link_resolved.format`, so cases stay
  keyed to the automatic log data (§4).
- **verdict** column = the `manual_verification.verdict` value for that `seq_id`
  (`correct` | `wrong`) — this is the manual event from `analytics-spec.md`, recorded here
  rather than in a separate file since there is only one test run to track.

### 1a. Full URL with coordinates (`format = full_url`)

| seq_id | link | expected place | format | verdict (correct\|wrong) |
|---|---|---|---|---|
| FU-01 | `<paste real full Google Maps URL #1 here>` | _(fill in)_ | full_url | |
| FU-02 | `<paste real full Google Maps URL #2 here>` | _(fill in)_ | full_url | |
| FU-03 | `<paste real full Google Maps URL #3 here>` | _(fill in)_ | full_url | |
| FU-04 | `<paste real full Google Maps URL #4 here>` | _(fill in)_ | full_url | |
| FU-05 | `<paste real full Google Maps URL #5 here>` | _(fill in)_ | full_url | |
| FU-06 | `<paste real full Google Maps URL #6 here>` | _(fill in)_ | full_url | |
| FU-07 | `<paste real full Google Maps URL #7 here>` | _(fill in)_ | full_url | |
| FU-08 | `<paste real full Google Maps URL #8 here>` | _(fill in)_ | full_url | |
| FU-09 | `<paste real full Google Maps URL #9 here>` | _(fill in)_ | full_url | |
| FU-10 | `<paste real full Google Maps URL #10 here>` | _(fill in)_ | full_url | |
| FU-11 | `<paste real full Google Maps URL #11 here>` | _(fill in)_ | full_url | |
| FU-12 | `<paste real full Google Maps URL #12 here>` | _(fill in)_ | full_url | |
| FU-13 | `<paste real full Google Maps URL #13 here>` | _(fill in)_ | full_url | |
| FU-14 | `<paste real full Google Maps URL #14 here>` | _(fill in)_ | full_url | |
| FU-15 | `<paste real full Google Maps URL #15 here>` | _(fill in)_ | full_url | |
| FU-16 | `<paste real full Google Maps URL #16 here>` | _(fill in)_ | full_url | |
| FU-17 | `<paste real full Google Maps URL #17 here>` | _(fill in)_ | full_url | |
| FU-18 | `<paste real full Google Maps URL #18 here>` | _(fill in)_ | full_url | |
| FU-19 | `<paste real full Google Maps URL #19 here>` | _(fill in)_ | full_url | |
| FU-20 | `<paste real full Google Maps URL #20 here>` | _(fill in)_ | full_url | |
| FU-21 | `<paste real full Google Maps URL #21 here>` | _(fill in)_ | full_url | |
| FU-22 | `<paste real full Google Maps URL #22 here>` | _(fill in)_ | full_url | |
| FU-23 | `<paste real full Google Maps URL #23 here>` | _(fill in)_ | full_url | |
| FU-24 | `<paste real full Google Maps URL #24 here>` | _(fill in)_ | full_url | |
| FU-25 | `<paste real full Google Maps URL #25 here>` | _(fill in)_ | full_url | |

### 1b. Short link (`format = short_link`, resolved via `ResolveMapsUrls`)

| seq_id | link | expected place | format | verdict (correct\|wrong) |
|---|---|---|---|---|
| SL-01 | `<paste real maps.app.goo.gl short link #1 here>` | _(fill in)_ | short_link | |
| SL-02 | `<paste real maps.app.goo.gl short link #2 here>` | _(fill in)_ | short_link | |
| SL-03 | `<paste real maps.app.goo.gl short link #3 here>` | _(fill in)_ | short_link | |
| SL-04 | `<paste real maps.app.goo.gl short link #4 here>` | _(fill in)_ | short_link | |
| SL-05 | `<paste real maps.app.goo.gl short link #5 here>` | _(fill in)_ | short_link | |
| SL-06 | `<paste real maps.app.goo.gl short link #6 here>` | _(fill in)_ | short_link | |
| SL-07 | `<paste real maps.app.goo.gl short link #7 here>` | _(fill in)_ | short_link | |
| SL-08 | `<paste real maps.app.goo.gl short link #8 here>` | _(fill in)_ | short_link | |
| SL-09 | `<paste real maps.app.goo.gl short link #9 here>` | _(fill in)_ | short_link | |
| SL-10 | `<paste real maps.app.goo.gl short link #10 here>` | _(fill in)_ | short_link | |
| SL-11 | `<paste real maps.app.goo.gl short link #11 here>` | _(fill in)_ | short_link | |
| SL-12 | `<paste real maps.app.goo.gl short link #12 here>` | _(fill in)_ | short_link | |
| SL-13 | `<paste real maps.app.goo.gl short link #13 here>` | _(fill in)_ | short_link | |
| SL-14 | `<paste real maps.app.goo.gl short link #14 here>` | _(fill in)_ | short_link | |
| SL-15 | `<paste real maps.app.goo.gl short link #15 here>` | _(fill in)_ | short_link | |
| SL-16 | `<paste real maps.app.goo.gl short link #16 here>` | _(fill in)_ | short_link | |
| SL-17 | `<paste real maps.app.goo.gl short link #17 here>` | _(fill in)_ | short_link | |
| SL-18 | `<paste real maps.app.goo.gl short link #18 here>` | _(fill in)_ | short_link | |
| SL-19 | `<paste real maps.app.goo.gl short link #19 here>` | _(fill in)_ | short_link | |
| SL-20 | `<paste real maps.app.goo.gl short link #20 here>` | _(fill in)_ | short_link | |
| SL-21 | `<paste real maps.app.goo.gl short link #21 here>` | _(fill in)_ | short_link | |
| SL-22 | `<paste real maps.app.goo.gl short link #22 here>` | _(fill in)_ | short_link | |
| SL-23 | `<paste real maps.app.goo.gl short link #23 here>` | _(fill in)_ | short_link | |
| SL-24 | `<paste real maps.app.goo.gl short link #24 here>` | _(fill in)_ | short_link | |
| SL-25 | `<paste real maps.app.goo.gl short link #25 here>` | _(fill in)_ | short_link | |

(25 + 25 = 50 cases. If real links on hand are fewer/more, keep the split roughly balanced —
the fit-criterion in §4 is measured per format too, per PRD metric 2.)

---

## 2. Steps to run per case (US-1 / US-2 / US-3)

For every row above (`FU-*` and `SL-*`):

1. **Send** the link (paste, exactly as received — do not clean it up) to the bot in Telegram.
2. Bot shows `typing…`, then replies with either:
   - a **venue** (📍 title + address, if the link carried a place name), or
   - a **location** (📍 pin only, no caption).
   Both are S-1 (`ux/screens.md` §S-1, variant A / B).
3. **Verify the point (US-1 / US-2):** compare the venue title/address or the pin's map preview
   against the expected place you noted before sending. Coordinates in the reply must match the
   place the original link pointed to (US-2 AC: "coordinates match the resolved point, no
   geocoder-by-name drift").
   - Matches → mark **correct** in the verdict column.
   - Does not match (wrong place, wrong pin, empty/garbled venue) → mark **wrong**.
4. **Verify the buttons (US-3):** under the reply there are exactly 3 buttons — `Waze`, `Uber`,
   `Open in Google Maps` (see scope note above — no Bolt). Tap each one **on the device** and
   confirm:
   - `Waze` opens the Waze app with the destination already set to this point.
   - `Uber` opens the Uber app/web with the dropoff pre-filled to this point.
   - `Open in Google Maps` opens the same point in Google Maps, for a visual cross-check.
   A button that fails to open the correct app/point is itself a `wrong` verdict for that case
   (US-3 AC), even if the venue/location text in step 3 was correct — note this in a comment.
5. Record the verdict (`correct` / `wrong`) in the table. This is exactly the manual
   `manual_verification {seq_id, format, verdict}` event from `analytics-spec.md` — no separate
   file, this table row is the record.

---

## 3. Negative cases (US-1 AC-3 — "clear error, never silent, never crashes")

These are not in the ~50-link count above; they exercise the 3 error screens. Expected texts are
copied **verbatim** from `bot/replies/texts.py` (source of truth — check against this exactly,
character for character, when verifying).

| # | Input | Expected screen | Expected bot reply (verbatim) |
|---|---|---|---|
| NEG-01 | A **broken or expired** Google Maps link (full URL or short link that no longer resolves — e.g. a `maps.app.goo.gl` link you know has expired, or a mangled full URL) | S-2/B (`resolve_failed`) | `Couldn't read that map link.`<br>`It may be broken or expired — send it`<br>`again, or send a different one.` |
| NEG-02 | A Maps-hostname link the bot recognizes but doesn't support (e.g. a legacy `https://goo.gl/maps/...` short link, or an Apple `/guides`, `/look-around`, `/imagecollection` link) | S-2/A (`unsupported_format`) | `Can't open this link yet.`<br>`Supported: Google Maps links,`<br>`maps.app.goo.gl short links, and Apple Maps links.`<br>`Send one of those.` |
| NEG-03 | **Plain text with no link at all** (e.g. "let's meet at the usual place") | S-4 (`not_a_link`) | `No Google Maps or Apple Maps link found.`<br>`Paste a link (full or maps.app.goo.gl)`<br>`and I'll turn it into a point.` |
| NEG-04 | An **unrelated URL** that isn't a Google Maps or Apple Maps host at all (e.g. `https://example.com`) — `detect()` never classifies it as a Maps link, so it's treated the same as no link | S-4 (`not_a_link`) | `No Google Maps or Apple Maps link found.`<br>`Paste a link (full or maps.app.goo.gl)`<br>`and I'll turn it into a point.` |

Steps for each: send the input → bot must reply within a few seconds with the exact text above
(no stack trace, no silence, no crash) → mark pass/fail. A pass requires **exact** text match;
any deviation is a doc/code drift bug (file it, don't just note "close enough").

---

## 4. Fit-criterion (MVP pass/fail gate — `mvp.md` / PRD metric 1)

**Threshold:** build further if **≥ 90%** of the ~50 real links above resolve to the **correct**
point without manual intervention. **Fail if < 80%** (core does not solve the problem — resolver
approach needs rethinking, do not expand functionality until fixed). 80–90% (or a systematic miss
on one of the 2 formats) = iterate the core (change the resolving source for the failing format)
and re-run this pack.

**How to compute the percentage** (per `analytics-spec.md` — metric 1 is *not* derivable from
bot logs alone):

```
correct_count = number of rows in §1 with verdict = correct
total_count   = number of rows in §1 that were actually run (filled in and sent)

fit_ratio = correct_count / total_count
```

- The automatic `link_resolved.outcome` log field only gives a **lower bound** on failures:
  `outcome ≠ success` (i.e. `resolve_failed` / `unsupported_format` / `not_a_link`) is
  automatically "wrong" and does not need manual verification — cross-check it against §3 rather
  than re-marking it in §1.
- `outcome = success` on its own is **not enough** — the bot cannot tell whether the resolved
  coordinates are the *correct* place (no feedback from Waze/Uber). Only the manual verdict in
  §1/§2 step 3 decides `correct` vs `wrong` for `outcome = success` rows.
- Also check **per-format** coverage (PRD metric 2): compute `fit_ratio` separately for `FU-*`
  rows and `SL-*` rows. Success = both ≥ 90% (2/2 formats working); a single format dragging the
  overall number down while the other is fine is still worth noting separately.

---

## 5. How to run the pack and measure latency (metric 4)

### 5.1 Running the pack

1. Fill in real links + expected places in §1 (and pick a handful of inputs for §3).
2. Start the bot per the adapter's deploy command, e.g.:
   ```
   docker compose up -d --build
   ```
   (dev; use `docker compose -f compose.yaml -f compose.prod.yaml up -d --build` for prod).
   There is no health/smoke endpoint (long polling, no HTTP server) — confirm the bot is up via
   logs (see below) rather than a curl/ping.
3. Work through §1 rows and §3 rows in Telegram per the steps in §2/§3, filling in verdicts as
   you go.

### 5.2 Measuring latency (`link_resolved.latency_ms`, PRD metric 4: median ≤ 3s, fail > 8s)

Every reply emits one `link_resolved` JSON log line to stdout (`bot/observability.py`), containing
`{format, provider, outcome, point_source, latency_ms, kind}` (since I2, `bot/handlers/message.py`
— the log now carries both providers; this pack is Google-only, so every jq recipe below filters
`.provider == "google"` to keep Apple requests, which have extra network hops, out of the median;
the live-tail grep below is unfiltered and shows both providers).
Pull it out of the container logs:

```
# Note: docker compose prefixes each line with the service name (e.g. "bot-1  | "), which
# breaks jq parsing — use --no-log-prefix to get raw JSON lines.

# Tail all link_resolved events as they happen (both providers; raw JSON, not pretty-printed):
docker compose logs -f --no-log-prefix bot | grep --line-buffered '"event": "link_resolved"'

# After the run: dump every Google link_resolved event as one JSON object per line (jq -c),
# filtered to the `event` and `provider` fields via jq itself (more robust than grep against log
# noise):
docker compose logs --no-log-prefix bot | grep '{' \
  | jq -c 'select(.event == "link_resolved" and .provider == "google")'

# Extract just the latency values (ms), one per line, for a set of successful Google resolves:
docker compose logs --no-log-prefix bot | grep '{' \
  | jq 'select(.event == "link_resolved" and .outcome == "success" and .provider == "google") | .latency_ms'

# Median over that run: sort the latency_ms values and take the middle one (or the mean of the
# two middle values if the count is even) — no extra tooling required for ~50 samples, e.g.:
docker compose logs --no-log-prefix bot | grep '{' \
  | jq 'select(.event == "link_resolved" and .outcome == "success" and .provider == "google") | .latency_ms' \
  | sort -n | awk '{a[NR]=$1} END {print (NR%2==1) ? a[(NR+1)/2] : (a[NR/2]+a[NR/2+1])/2}'
```

Record the resulting median here once computed:

- Median latency (ms) over this run: **____**
- Verdict: ≤ 3000ms = pass · 3000–8000ms = borderline (note it) · > 8000ms = fail (PRD metric 4).

(`docker compose logs bot` reads from whatever service name the `bot` container in
`compose.yaml` uses; no separate log file/DB — this *is* the analytics store per
`analytics-spec.md`.)

---

## 6. `manual_episode_log` — 2-week real-use window (PRD metric 3)

Separate from the ~50-link pack above: this tracks **real, unprompted** incoming links over a
2-week window of actual use, to measure whether the bot replaces the manual path
(`navigated_via_bot=true` / `resolved=true`, success ≥ 80%, fail < 50% — PRD metric 3). Telegram
URL-buttons don't send taps back to the bot, so `navigated_via_bot` can only be filled in by hand,
right after using it.

Fill in one row per real link received, as it happens, for 14 days starting the day the bot goes
live for daily use:

| date | format (full_url\|short_link) | sent to bot? | resolved correctly? | navigated via bot tap? | note |
|---|---|---|---|---|---|
| _(YYYY-MM-DD)_ | | | | | |
| | | | | | |
| | | | | | |
| | | | | | |
| | | | | | |
| | | | | | |
| | | | | | |
| | | | | | |
| | | | | | |
| | | | | | |
| | | | | | |
| | | | | | |
| | | | | | |
| | | | | | |
| | | | | | |
| | | | | | |
| | | | | | |
| | | | | | |
| | | | | | |
| | | | | | |

(Add rows freely if more than 20 links arrive in the window — this is a starting template, not
a hard cap.)

**End-of-window computation (matches `analytics-spec.md` metric 3):**

```
substitution_ratio = count(navigated via bot tap? = yes) / count(resolved correctly? = yes)
```

- Success ≥ 80% → the tool has displaced the manual path (fit-criterion met, metric 3 side).
- Success < 50% → tool is not sticking in daily use even if resolving works — stop/freeze per
  `mvp.md`'s failure branch ("resolving ≥ 90% but substitution < 50%").
