"""SSRF-safe manual redirect follower for Google and Apple Maps short links
(spec.md §1 / task_001 "Contract and design" §1).

Follows redirects by hand (``follow_redirects=False``) instead of trusting
httpx's built-in redirect handling, so the allowed-host check can be enforced
*before* every single GET on the chain - including the very first request,
independent of whatever ``detect()`` already classified the URL as (defense in
depth on this SSRF-critical boundary; ``bot/resolver/**`` is high risk per
``repos/gmap-tg.yaml``).

``provider="google"`` (the default) is the original maps.app.goo.gl behavior,
unchanged. ``provider="apple"`` resolves ``maps.apple/p/...`` short links: a
strict two-host allowlist (no suffix rule - Apple has no subdomains per
ADR-0005), no cookies at all, and a GET on ``maps.apple.com`` is never issued -
reaching that host on any hop is itself the success value.
"""

import logging

import httpx

from bot.config import Settings
from bot.models import Provider, ResolvedPoint, ResolveError
from bot.resolver.url_parser import parse_full_url

logger = logging.getLogger(__name__)

USER_AGENT = "gmap-tg-bot/1.0 (+https://github.com/<owner>/gmap-tg)"
MAX_HOPS = 5  # max number of GET requests in the chain (initial request counts as hop 1)

# Cookieless clients from certain regions (e.g. EU datacenter IPs) get redirected
# to consent.google.com, which would otherwise become the terminal URL and hide
# the place data behind a consent wall. Presenting a "consent already given"
# cookie makes Google serve the real maps redirect chain instead.
_CONSENT_COOKIES = {"CONSENT": "YES+", "SOCS": "CAI"}

_ALLOWED_HOSTS_EXACT = {"maps.app.goo.gl", "google.com"}
_ALLOWED_HOST_SUFFIX = ".google.com"

# Apple has exactly two relevant hosts and no subdomains to allow for (ADR-0005):
# the short-link host, and the host a successful redirect lands on. Exact match
# only - endswith(".apple.com") would widen the SSRF surface to subdomains that
# were never part of the 122-link verification behind ADR-0005.
_APPLE_ALLOWED_HOSTS_EXACT = {"maps.apple", "maps.apple.com"}
_APPLE_COM_HOST = "maps.apple.com"

_RESOLVE_FAILED = ResolveError("resolve_failed")


def _host_allowed(host: str) -> bool:
    host = host.lower()
    return host in _ALLOWED_HOSTS_EXACT or host.endswith(_ALLOWED_HOST_SUFFIX)


def _apple_host_allowed(host: str) -> bool:
    return host.lower() in _APPLE_ALLOWED_HOSTS_EXACT


async def follow_redirect(url: str, settings: Settings, provider: Provider = "google") -> str | ResolveError:
    """Manually follow redirects starting at ``url``, re-checking the SSRF
    allowlist before every GET (including the first).

    ``provider="google"`` (default): original behavior, byte-for-byte -
    ``_ALLOWED_HOSTS_EXACT``/``_ALLOWED_HOST_SUFFIX`` allowlist, consent cookies
    sent on every request, GET performed through to the terminal response.

    ``provider="apple"``: allowlist is exactly ``{"maps.apple",
    "maps.apple.com"}`` (no suffix rule), no cookies are sent at all - the
    client's cookie jar is cleared before every single GET, not just left
    empty at construction time, so a ``Set-Cookie`` on an earlier hop (e.g.
    maps.apple -> maps.apple) can never ride along on a later one - and once
    a hop's host is ``"maps.apple.com"`` that URL is returned as the success
    value *without* issuing a GET on it - "resolved" means "reached
    maps.apple.com", not "fetched its page".

    Returns the final URL (str) once a non-redirect, non-error response is
    reached on an allowed host (or, for apple, once maps.apple.com is reached),
    or ``ResolveError("resolve_failed")`` for: a disallowed host (at the start
    or on any hop), a timeout, any network exception, a non-redirect response
    with status >= 400 on any hop, a missing/empty/unparsable ``Location``
    header, or exceeding MAX_HOPS without reaching a terminal response. Never
    raises.
    """
    current_url = url
    is_apple = provider == "apple"
    host_allowed = _apple_host_allowed if is_apple else _host_allowed
    cookies = None if is_apple else _CONSENT_COOKIES
    try:
        async with httpx.AsyncClient(follow_redirects=False, timeout=settings.http_timeout, cookies=cookies) as client:
            for _hop in range(MAX_HOPS):
                try:
                    host = httpx.URL(current_url).host
                except Exception:
                    logger.warning("shortlink: could not parse current URL, aborting")
                    return _RESOLVE_FAILED

                if not host_allowed(host):
                    logger.warning("shortlink: disallowed host on redirect chain, aborting")
                    return _RESOLVE_FAILED

                if is_apple and host.lower() == _APPLE_COM_HOST:
                    # Reaching maps.apple.com is itself success - never GET it
                    # (ADR-0005 forbids fetching the place page before GTG-013).
                    return current_url

                if is_apple:
                    # Drop any Set-Cookie the previous hop handed back before
                    # issuing this GET - an empty starting jar only guarantees
                    # no cookies on hop 1; httpx accumulates Set-Cookie into
                    # client.cookies across the whole client lifetime, so a
                    # multi-hop maps.apple -> maps.apple chain would otherwise
                    # leak cookies into hop 2+ despite cookies=None at
                    # construction.
                    client.cookies.clear()

                response = await client.get(current_url, headers={"User-Agent": USER_AGENT})

                if response.is_redirect:
                    location = response.headers.get("Location")
                    if not location:
                        logger.warning("shortlink: redirect response missing Location header")
                        return _RESOLVE_FAILED
                    try:
                        current_url = str(httpx.URL(current_url).join(location))
                    except Exception:
                        logger.warning("shortlink: could not join Location against current URL")
                        return _RESOLVE_FAILED
                    continue

                if response.status_code >= 400:
                    logger.warning("shortlink: non-redirect error status on hop, aborting")
                    return _RESOLVE_FAILED

                if is_apple:
                    # Success for apple is defined only as "reached
                    # maps.apple.com" (returned above, before any GET on it).
                    # A terminal, non-redirect response from "maps.apple"
                    # itself means the chain never got there.
                    logger.warning("shortlink: apple host terminated without reaching maps.apple.com")
                    return _RESOLVE_FAILED

                return current_url

            logger.warning("shortlink: exceeded MAX_HOPS=%d without a terminal response", MAX_HOPS)
            return _RESOLVE_FAILED
    except httpx.HTTPError:
        logger.warning("shortlink: HTTP error while following redirect chain", exc_info=True)
        return _RESOLVE_FAILED
    except Exception:
        logger.exception("shortlink: unexpected error while following redirect chain")
        return _RESOLVE_FAILED


async def resolve_shortlink(url: str, settings: Settings) -> ResolvedPoint | ResolveError:
    """Public strategy entry point: ``follow_redirect()`` + ``parse_full_url()``
    on the final URL. Collapses every failure (redirect-level, or a final URL
    with no parsable coordinates) to ``ResolveError("resolve_failed")``.
    """
    final = await follow_redirect(url, settings)
    if isinstance(final, ResolveError):
        return final
    result = parse_full_url(final)
    if isinstance(result, ResolvedPoint):
        return result
    return _RESOLVE_FAILED
