"""Command handlers: /start and /help (spec §5.4).

Both commands must return the exact same onboarding text (screen S-3, see
``bot.replies.texts.ONBOARDING_TEXT``). This router is included in the
Dispatcher before ``bot.handlers.message.router`` so commands are matched
here first, before the catch-all handler below sees them.
"""

from aiogram import Router
from aiogram.filters import Command
from aiogram.types import Message

from bot.replies.texts import ONBOARDING_TEXT

router = Router(name="commands")


@router.message(Command(commands=["start", "help"]))
async def cmd_start_help(message: Message) -> None:
    """Reply to /start and /help with the identical S-3 onboarding text."""
    await message.answer(ONBOARDING_TEXT)
