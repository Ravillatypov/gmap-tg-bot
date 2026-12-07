# Apple Maps manual test-case pack — I2 fit-criterion (US-7)

This is a **human-run, doc-only** deliverable (no automated test in `tests/`), the Apple
counterpart of `regression-testcases.md`. The author (single owner of this personal tool) sends
real Apple Maps links to the bot — a mix of links they already have and links made fresh via
iPhone's Share sheet (roadmap demo, step 2) — and records the verdict. This is the "concierge
measurement" for the I2 fit-criterion gate (4 weeks after release, per `roadmap.md`).

Sources: `products/gmap-tg/definition/roadmap.md` (I2 fit-criterion, demo steps 1–5),
`products/gmap-tg/definition/analytics-spec.md` (`manual_verification` event, metrics 1, 2, 4, 5),
`products/gmap-tg/definition/prd.md` (US-7 "Reliability", "Google regression"),
`bot/replies/texts.py` (error texts). Pattern: `tests/manual/regression-testcases.md` (GTG-007).

## Scope note — `apple_format` vs. the log's `point_source` / `format`

Per `analytics-spec.md` ("Limitations and discrepancies"): the PRD's 3 Apple formats are a different
axis from what the bot logs. The `apple_format` column below is the **manual** label (what the
link looked like to a human); the bot's own log fields are `format` (`full_url` | `short_link`,
unchanged meaning from Google) and `point_source` (how the point was actually obtained). The two
don't line up 1:1:

| `apple_format` (this doc) | What it looks like | Expected `point_source` |
|---|---|---|
| 1 — coordinates in the link | `maps.apple.com/?ll=...`, `?coordinate=...`, or `?q=<lat,lng>` | `link` (or `link_weak` if only `sll=` gave a coordinate, no strong `ll`/`coordinate`/`q`) |
| 2 — place reference | `maps.apple/p/<id>` short link, or a full `maps.apple.com` link with `auid=`/`place-id=` | `place_page`, or `link`/`link_weak` if the short link's own redirect target already carries coordinates |
| 3 — address/query, no coordinates or id | `maps.apple.com/?address=...` and/or `?q=<text>` (no coordinate, no id) | `geocoded` |

**Verdict** column = the `manual_verification.verdict` value for that `seq_id` (`correct` |
`wrong`) — the manual event from `analytics-spec.md`, recorded here rather than in a separate
file.

**Before running the format-3 rows (§1c):** confirm `GOOGLE_MAPS_API_KEY` is set in the prod
`.env` with "Places API (New)" enabled and billing on (see `README.md` → Get secrets). Without
it, every format-3 link — including the negative case in §4 — answers with the generic
unsupported-link-format error instead of actually geocoding, and §5's format-3 ratio can't be
measured at all (roadmap.md, "Questions for the gate").

---

## 1. Positive cases — Apple formats 1–3

### 1a. Format 1 — coordinates in the link (`apple_format = 1`)

| seq_id | link | expected place | apple_format | point_source | verdict (correct\|wrong) |
|---|---|---|---|---|---|
| AP1-01 | `<paste real maps.apple.com link with ll=/coordinate=/q=<lat,lng> #1 here>` | _(fill in)_ | 1 | | |
| AP1-02 | `<paste real maps.apple.com link with coordinates #2 here>` | _(fill in)_ | 1 | | |
| AP1-03 | `<paste real maps.apple.com link with coordinates #3 here>` | _(fill in)_ | 1 | | |
| AP1-04 | `<paste real maps.apple.com link with coordinates #4 here>` | _(fill in)_ | 1 | | |
| AP1-05 | `<paste real maps.apple.com link with coordinates #5 here>` | _(fill in)_ | 1 | | |
| AP1-06 | `<paste real maps.apple.com link with coordinates #6 here>` | _(fill in)_ | 1 | | |
| AP1-07 | `<paste real maps.apple.com link with coordinates #7 here>` | _(fill in)_ | 1 | | |
| AP1-08 | `<paste real maps.apple.com link with coordinates #8 here>` | _(fill in)_ | 1 | | |
| AP1-09 | `<paste real maps.apple.com link with coordinates #9 here>` | _(fill in)_ | 1 | | |
| AP1-10 | `<paste real maps.apple.com link with coordinates #10 here>` | _(fill in)_ | 1 | | |

### 1b. Format 2 — place reference (`apple_format = 2`)

At least a few of these should be fresh `maps.apple/p/...` links made via "Share" from the Apple
Maps app on the author's own iPhone (roadmap demo, step 2); at least one should be an older
`auid=`-only link already on hand, to re-check the "id-only" assumption behind ADR-0005.

| seq_id | link | expected place | apple_format | point_source | verdict (correct\|wrong) |
|---|---|---|---|---|---|
| AP2-01 | `<paste real maps.apple/p/<id> short link #1 here, made via Share>` | _(fill in)_ | 2 | | |
| AP2-02 | `<paste real maps.apple/p/<id> short link #2 here, made via Share>` | _(fill in)_ | 2 | | |
| AP2-03 | `<paste real maps.apple/p/<id> short link #3 here, made via Share>` | _(fill in)_ | 2 | | |
| AP2-04 | `<paste real maps.apple/p/<id> short link #4 here, made via Share>` | _(fill in)_ | 2 | | |
| AP2-05 | `<paste real maps.apple/p/<id> short link #5 here, made via Share>` | _(fill in)_ | 2 | | |
| AP2-06 | `<paste an older auid=-only maps.apple.com link, already on hand>` | _(fill in)_ | 2 | | |
| AP2-07 | `<paste real maps.apple/p/<id> or auid= link #7 here>` | _(fill in)_ | 2 | | |
| AP2-08 | `<paste real maps.apple/p/<id> or auid= link #8 here>` | _(fill in)_ | 2 | | |
| AP2-09 | `<paste real maps.apple/p/<id> or auid= link #9 here>` | _(fill in)_ | 2 | | |
| AP2-10 | `<paste real maps.apple/p/<id> or auid= link #10 here>` | _(fill in)_ | 2 | | |

### 1c. Format 3 — address/query only (`apple_format = 3`)

| seq_id | link | expected place | apple_format | point_source | verdict (correct\|wrong) |
|---|---|---|---|---|---|
| AP3-01 | `<paste real maps.apple.com link with address=/q=<text>, no coordinates #1 here>` | _(fill in)_ | 3 | | |
| AP3-02 | `<paste real address/query-only link #2 here>` | _(fill in)_ | 3 | | |
| AP3-03 | `<paste real address/query-only link #3 here>` | _(fill in)_ | 3 | | |
| AP3-04 | `<paste real address/query-only link #4 here>` | _(fill in)_ | 3 | | |
| AP3-05 | `<paste real address/query-only link #5 here>` | _(fill in)_ | 3 | | |
| AP3-06 | `<paste real address/query-only link #6 here>` | _(fill in)_ | 3 | | |
| AP3-07 | `<paste real address/query-only link #7 here>` | _(fill in)_ | 3 | | |
| AP3-08 | `<paste real address/query-only link #8 here>` | _(fill in)_ | 3 | | |

(Format 3 is expected to be rare — ADR-0006 notes a `geocoded` link is less than 1/month on the
current estimate. 8 rows is a starting template, not a hard floor; add more if more arrive, or
run with fewer if that's genuinely all that's on hand within the 4-week window.)

---

## 2. Steps to run per case (US-7)

For every row in §1 (`AP1-*`, `AP2-*`, `AP3-*`):

1. **Send** the link (paste, exactly as received/shared — do not clean it up) to the bot in
   Telegram.
2. Bot shows `typing…`, then replies with a **venue** (📍 title + address), or a **plain location
   pin** (no title) for a coordinate-only `AP1-*` link whose query string carries no `name=`/`q=`
   — not a bug, that link simply has no place name to show. For `AP1-*`/`AP2-*` rows that do
   resolve to a venue the address is plain; for `AP3-*` rows (and any `AP1-*`/`AP2-*` row that
   happens to resolve via `link_weak` instead of a strong coordinate) the address starts with
   "Found by address — check the point" — this prefix itself is expected, not a bug, for those
   `point_source` values (see §1's table above).
3. **Verify the point:** compare the venue title/address against the expected place you noted
   before sending, and cross-check the pin against Apple Maps itself (the same link you just
   sent) — coordinates must match (US-2-equivalent AC for Apple, roadmap demo steps 1–2).
   - Matches → mark **correct**. A plain location pin with no title is still **correct** if the
     link itself carried no `name=`/`q=` — that's expected, not an empty/wrong venue.
   - Does not match (wrong place, wrong pin, garbled venue text, or a missing title on a link that
     did carry a name) → mark **wrong**.
4. **Verify the buttons (US-3):** under the reply there are exactly 3 buttons — `Waze`, `Uber`,
   `Open in Google Maps` (no Bolt, no "Open in Apple Maps" — same keyboard as the Google path).
   Tap each one **on the device** and confirm it opens the same point. A button that fails to
   open the correct app/point is itself a `wrong` verdict for that case, even if step 3 was
   correct — note it in a comment.
5. Record the `point_source` you actually observed (not guessed) — read it off the
   `link_resolved` log line for this message (`docker compose logs --no-log-prefix bot`, see
   `README.md` → Observability) — and the verdict (`correct`/`wrong`) in the table. This is the
   `manual_verification {seq_id, apple_format, point_source, verdict}` event from
   `analytics-spec.md`; this table row is the record, no separate file.

---

## 3. Mixed-provider case — Google and Apple link in one message

Roadmap demo, step 4: "a message with a Google link and an Apple link gives the reply for the
first of them." `detect()` (`bot/resolver/detect.py`) scans the message text left to right and
returns the first URL that classifies as a Maps link of either provider — the other link in the
message is never looked at.

| seq_id | message | expected reply | verdict (correct\|wrong) |
|---|---|---|---|
| MIX-01 | One real Google Maps link, followed by one real Apple Maps link, in the same message (Google link first) | Venue/location for the **Google** link only | |
| MIX-02 | One real Apple Maps link, followed by one real Google Maps link, in the same message (Apple link first) | Venue/location for the **Apple** link only | |

Steps: send the message → verify the reply (venue title/address or pin) matches the place behind
the **first** link in the text, not the second → mark correct/wrong.

---

## 4. Negative case — format 3, no matching place

Roadmap demo, step 3: a `maps.apple.com/?address=<made-up address>` link must answer with
`PLACE_NOT_FOUND_TEXT`, not silence and not the generic "couldn't resolve" error — the request to
Places succeeded, it just found nothing. Expected text copied **verbatim** from
`bot/replies/texts.py` (source of truth — check character for character):

| # | Input | Expected screen | Expected bot reply (verbatim) |
|---|---|---|---|
| NEG-A1 | `maps.apple.com/?address=<a street + city combination that doesn't exist, made up>` | `place_not_found` | `Couldn't find this address.`<br>`Try a link that points to a specific`<br>`place instead of a plain address.` |

(Requires `GOOGLE_MAPS_API_KEY` configured — see the scope note above. Without the key this input
instead answers with the `unsupported_format` text from `regression-testcases.md` §3 NEG-02, which
is itself correct behaviour for that precondition, not a failure of this case.)

---

## 5. Fit-criterion (I2 fit-criterion gate — `roadmap.md` / `analytics-spec.md` metrics 1, 2, 5)

**Thresholds** (`roadmap.md`, "I2 fit-criterion"):
- Formats 1–2 combined: **≥ 90%** correct, **fail if < 80%** (same grouping as
  `analytics-spec.md` metric 1: "for apple, only `apple_format∈{1,2}`").
- Format 3 alone: **≥ 85%** correct, **fail if < 70%** (`analytics-spec.md` metric 5,
  "Geocoding").
- Coverage (metric 2, Apple 3/3): each of `apple_format` 1, 2, 3 must have at least one
  `link_resolved` log line with `outcome=success` in the matching `point_source` cell (1 →
  `link`/`link_weak`; 2 → `place_page`/`link`/`link_weak`; 3 → `geocoded`) — at least one row
  actually run in
  each of §1a/§1b/§1c with `outcome=success` in the logs satisfies this.

**How to compute the percentages** (per `analytics-spec.md` — metrics 1 and 5 are *not*
derivable from bot logs alone, same caveat as the Google pack):

```
correct_1_2 = number of rows in §1a + §1b with verdict = correct
total_1_2   = number of rows in §1a + §1b that were actually run (filled in and sent)
fit_ratio_1_2 = correct_1_2 / total_1_2

correct_3 = number of rows in §1c with verdict = correct
total_3   = number of rows in §1c that were actually run
fit_ratio_3 = correct_3 / total_3
```

- The automatic `link_resolved.outcome` field gives a **lower bound** on failures: `outcome ≠
  success` is automatically "wrong" and does not need manual verification — rows with
  `outcome≠success` are marked **wrong** in §1 directly (`analytics-spec.md` metric 5:
  `place_not_found` and format-3 errors count as wrong).
- `outcome = success` alone is **not enough**: only the manual verdict in §1/§2 step 3 decides
  `correct` vs `wrong`.
- Also record the Apple share and `point_source` mix (`analytics-spec.md`, "4-week diagnostics"):
  `count(link_received, provider=apple) / count(format≠no_link)`, and the proportion of
  successful Apple resolves that landed on `link` vs `place_page` vs `link_weak` vs `geocoded`.

Record the result here once computed (fill in after the 4-week window, or after one full pass of
§1 if run sooner):

- Formats 1–2: **____** / **____** = **____%** (pass ≥ 90% · iterate 80–90% · fail < 80%)
- Format 3: **____** / **____** = **____%** (pass ≥ 85% · iterate 70–85% · fail < 70%)
- Coverage 3/3: **____**

---

## 6. Latency, split by provider / `point_source` (metric 4)

Every reply emits one `link_resolved` JSON log line to stdout (`bot/observability.py`,
`bot/handlers/message.py:80-89`), containing `{format, provider, outcome, point_source,
latency_ms, kind}` (see `README.md` → Observability). `analytics-spec.md` metric 4 reads the
median by provider, with the same ≤3s-pass / >8s-fail thresholds applied again per
`point_source` slice (`link` / `place_page` / `geocoded`).

```
# Note: docker compose prefixes each line with the service name; use --no-log-prefix for raw JSON.

# (a) Overall Apple median — all successful Apple resolves, one median across the whole set
# (no group_by — this is the "overall Apple median" the thresholds below refer to):
docker compose logs --no-log-prefix bot | grep '{' \
  | jq -c 'select(.event == "link_resolved" and .outcome == "success" and .provider == "apple")' \
  | jq -s 'map(.latency_ms) | sort
      | (if (length % 2 == 1)
         then .[(length - 1) / 2]
         else ((.[length / 2 - 1] + .[length / 2]) / 2) end)'

# All successful Apple resolves, grouped by point_source, with the median latency per group:
docker compose logs --no-log-prefix bot | grep '{' \
  | jq -c 'select(.event == "link_resolved" and .outcome == "success" and .provider == "apple")' \
  | jq -s 'group_by(.point_source)
      | map({point_source: .[0].point_source,
             count: length,
             median_ms: (map(.latency_ms) | sort
                         | (if (length % 2 == 1)
                            then .[(length - 1) / 2]
                            else ((.[length / 2 - 1] + .[length / 2]) / 2) end))})'

# (b) All successful resolves (Google+Apple together), grouped by provider — the
# provider-level slice alongside the point_source slice above:
docker compose logs --no-log-prefix bot | grep '{' \
  | jq -c 'select(.event == "link_resolved" and .outcome == "success")' \
  | jq -s 'group_by(.provider)
      | map({provider: .[0].provider,
             count: length,
             median_ms: (map(.latency_ms) | sort
                         | (if (length % 2 == 1)
                            then .[(length - 1) / 2]
                            else ((.[length / 2 - 1] + .[length / 2]) / 2) end))})'
```

- A `resolve_failed` row with `latency_ms` close to `RESOLVE_DEADLINE * 1000` (8000ms by default)
  means that case hit the deadline, not a fast failure (`analytics-spec.md` metric 4 note). These
  rows already have `outcome != "success"`, so the `select(... .outcome == "success" ...)` filter
  above never pulls them into the medians in the first place — they aren't "excluded" from the
  same sample, they're a separate signal (slow redirect/place-page/geocode chain), independent of
  the correctness ratio in §5. Count them separately and note a cluster if one shows up.
- Thresholds, same for the overall Apple median, the `point_source` slice, and the `provider`
  slice: ≤ 3000ms = pass · 3000–8000ms = borderline (note it) · > 8000ms = fail.

Record the resulting medians here once computed:

- Overall Apple median (ms): **____**
- `link` / `link_weak` median (ms): **____**
- `place_page` median (ms): **____**
- `geocoded` median (ms): **____**
- `google` provider median (ms): **____**
- `apple` provider median (ms): **____**
- `resolve_failed` rows at/near `RESOLVE_DEADLINE` (count): **____**
