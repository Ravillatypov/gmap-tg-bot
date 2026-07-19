"""Bot entry point (spec §5.3): assembles Bot + Dispatcher and starts long polling.

RISK (medium): no ``Bot``/``Settings`` construction, and no other network/side-effecting
call, may happen at module import time - only inside ``main()``. ``import bot.main`` must
stay safe without a token, without an event loop, and without network access (see
``tests/test_main_smoke.py``).
"""

import asyncio
import logging
import sys

from aiogram import Bot, Dispatcher
from aiogram.exceptions import TelegramAPIError

from bot.config import get_settings
from bot.handlers import commands, message
from bot.observability import JsonLogFormatter

logger = logging.getLogger(__name__)

# Telegram API errors during startup (e.g. an invalid/not-yet-propagated token) must not
# crash the process - see task_005 edge case: a bad token retries with backoff instead of a
# container crash loop. Transient network errors are already retried internally by aiogram's
# own polling loop; this only covers failures that surface as an exception out of
# `start_polling` itself (e.g. `bot.me()` rejecting the token with 401 on startup).
STARTUP_RETRY_DELAY_SECONDS = 5


async def main() -> None:
    settings = get_settings()

    handler = logging.StreamHandler(stream=sys.stdout)
    handler.setFormatter(JsonLogFormatter())
    logging.basicConfig(level=settings.log_level, handlers=[handler])

    # httpx logs every request line at INFO, including the full outbound URL
    # (user place data, and historically the API key in the query string) -
    # a privacy/secret leak. Cap it at WARNING regardless of LOG_LEVEL.
    logging.getLogger("httpx").setLevel(logging.WARNING)

    bot = Bot(token=settings.telegram_bot_token)
    dp = Dispatcher()

    # commands.router must be included before message.router: otherwise the catch-all
    # handler in message.router would intercept /start and /help before they get here.
    dp.include_router(commands.router)
    dp.include_router(message.router)

    while True:
        try:
            await dp.start_polling(bot)
            return
        except TelegramAPIError:
            logger.exception(
                "Telegram API rejected startup (invalid token?) - retrying in %ss",
                STARTUP_RETRY_DELAY_SECONDS,
            )
            await asyncio.sleep(STARTUP_RETRY_DELAY_SECONDS)


if __name__ == "__main__":
    asyncio.run(main())
