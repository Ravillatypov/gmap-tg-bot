"""SSRF-safe manual redirect follower for maps.app.goo.gl short links (spec.md §1).

Follows redirects by hand (``follow_redirects=False``) instead of trusting
httpx's built-in redirect handling, so the allowed-host check can be enforced
*before* every single GET on the chain - including the very first request,
independent of whatever ``detect()`` already classified the URL as (defense in
depth on this SSRF-critical boundary; ``bot/resolver/**`` is high risk per
``repos/gmap-tg.yaml``).
"""

import logging

import httpx

from bot.config import Settings
from bot.models import ResolvedPoint, ResolveError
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

_RESOLVE_FAILED = ResolveError("resolve_failed")


def _host_allowed(host: str) -> bool:
    host = host.lower()
    return host in _ALLOWED_HOSTS_EXACT or host.endswith(_ALLOWED_HOST_SUFFIX)


async def follow_redirect(url: str, settings: Settings) -> str | ResolveError:
    """Manually follow redirects starting at ``url``, re-checking the SSRF
    allowlist before every GET (including the first).

    Returns the final URL (str) once a non-redirect, non-error response is
    reached on an allowed host, or ``ResolveError("resolve_failed")`` for:
    a disallowed host (at the start or on any hop), a timeout, any network
    exception, a non-redirect response with status >= 400 on any hop, a
    missing/empty/unparsable ``Location`` header, or exceeding MAX_HOPS
    without reaching a terminal response. Never raises.
    """
    current_url = url
    try:
        async with httpx.AsyncClient(
            follow_redirects=False, timeout=settings.http_timeout, cookies=_CONSENT_COOKIES
        ) as client:
            for _hop in range(MAX_HOPS):
                try:
                    host = httpx.URL(current_url).host
                except Exception:
                    logger.warning("shortlink: could not parse current URL, aborting")
                    return _RESOLVE_FAILED

                if not _host_allowed(host):
                    logger.warning("shortlink: disallowed host on redirect chain, aborting")
                    return _RESOLVE_FAILED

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
