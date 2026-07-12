"""Catch-all message handler (spec §5.5).

Matches any update ``bot.handlers.commands.router`` did not already handle
(any non-command message, including non-text ones such as stickers/photos)
and replies with a temporary stub text. Must never crash the process, per
the NFR "does not fail on any input" - hence the broad try/except below.
"""

import logging

from aiogram import Router
from aiogram.types import Message

from bot.replies.texts import STUB_REPLY_TEXT

router = Router(name="message")
logger = logging.getLogger(__name__)


@router.message()
async def catch_all(message: Message) -> None:
    # stub reply, replaced in GTG-005 by the actual link-resolving logic
    try:
        await message.answer(STUB_REPLY_TEXT)
    except Exception:
        logger.exception("Failed to send stub reply to chat %s", message.chat.id)
