"""Catch-all message handler (spec §5.3): typing -> resolve() -> venue/location/error.

Matches any update ``bot.handlers.commands.router`` did not already handle (any
non-command message, including non-text ones such as stickers/photos without a
caption). This is the integration node of the bot's non-command path: it sends
``typing`` immediately, resolves the first Google Maps or Apple Maps link found in the
text via ``resolve()``, emits the ``link_received``/``link_resolved`` structured events
(including ``provider``/``point_source``, I2 s4), and renders the result as
``sendVenue``/``sendLocation``/an error text (S-2/A, S-2/B, S-4; plus ``place_not_found``).
A venue whose ``point_source`` is ``geocoded`` or ``link_weak`` gets its address prefixed
with ``texts.CHECK_POINT_MARK`` (I2 s3) since the match is weaker than a direct link.

The whole body is wrapped in a single broad ``try/except Exception`` (with a nested
``try/except`` around the fallback reply itself) - per the NFR "does not fail on any
input" (US-1 AC-3), this handler must never raise and must never crash the process.
"""

import logging
import time

from aiogram import Router
from aiogram.methods import SendChatAction
from aiogram.types import Message

from bot.config import get_settings
from bot.models import ResolvedPoint
from bot.observability import log_event
from bot.replies import texts
from bot.replies.keyboards import build_s1_keyboard
from bot.resolver import resolve
from bot.resolver.detect import detect

router = Router(name="message")
logger = logging.getLogger(__name__)

_ERROR_TEXT = {
    "unsupported_format": texts.UNSUPPORTED_FORMAT_TEXT,
    "resolve_failed": texts.RESOLVE_FAILED_TEXT,
    "not_a_link": texts.NO_LINK_TEXT,
    "place_not_found": texts.PLACE_NOT_FOUND_TEXT,
}

# I2 s3: point_source values that are not a direct link/place-page match, so the venue
# address is prefixed with texts.CHECK_POINT_MARK to ask the user to double-check it.
_CHECK_POINT_SOURCES = {"geocoded", "link_weak"}


@router.message()
async def catch_all(message: Message) -> None:
    try:
        settings = get_settings()
        text = message.text or message.caption or ""

        detected = detect(text)
        log_event(logger, "link_received", format=detected.format, provider=detected.provider)

        # Call the bot directly with the method object (like the `answer_*` shortcuts below
        # do via `.as_(bot)`), not the `Bot.send_chat_action()` convenience wrapper: both reach
        # the Bot API identically, but going through the bare `TelegramMethod` keeps every
        # outgoing call in this handler shaped the same way (`bot(method)`), which is what the
        # test double at the `Bot.__call__` boundary expects (see test_handlers_message.py).
        await message.bot(SendChatAction(chat_id=message.chat.id, action="typing"))

        start = time.monotonic()
        result = await resolve(text, settings)
        latency_ms = round((time.monotonic() - start) * 1000)

        if isinstance(result, ResolvedPoint):
            point_source = result.point_source
            # I2 s3: a check-point source always renders as a venue (title falls back to
            # CHECK_POINT_MARK below) even with no title, so the reconciliation line is
            # never silently dropped onto a plain sendLocation.
            kind = "venue" if result.title or point_source in _CHECK_POINT_SOURCES else "location"
            outcome = "success"
        else:
            kind = None
            outcome = result.kind
            point_source = None

        log_event(
            logger,
            "link_resolved",
            format=detected.format,
            provider=detected.provider,
            outcome=outcome,
            point_source=point_source,
            latency_ms=latency_ms,
            kind=kind,
        )

        if kind == "venue" and point_source in _CHECK_POINT_SOURCES:
            keyboard = build_s1_keyboard(result.lat, result.lng)
            address = texts.CHECK_POINT_MARK
            if result.address:
                address = f"{texts.CHECK_POINT_MARK}\n{result.address}"
            await message.answer_venue(
                latitude=result.lat,
                longitude=result.lng,
                title=result.title or texts.CHECK_POINT_MARK,
                address=address,
                reply_markup=keyboard,
            )
        elif kind == "venue":
            keyboard = build_s1_keyboard(result.lat, result.lng)
            await message.answer_venue(
                latitude=result.lat,
                longitude=result.lng,
                title=result.title,
                address=result.address or "",
                reply_markup=keyboard,
            )
        elif kind == "location":
            keyboard = build_s1_keyboard(result.lat, result.lng)
            await message.answer_location(
                latitude=result.lat,
                longitude=result.lng,
                reply_markup=keyboard,
            )
        else:
            await message.answer(_ERROR_TEXT[result.kind])
    except Exception:
        logger.exception("Unhandled error in message handler")
        try:
            await message.answer(texts.RESOLVE_FAILED_TEXT)
        except Exception:
            logger.exception("Failed to send fallback error reply")
