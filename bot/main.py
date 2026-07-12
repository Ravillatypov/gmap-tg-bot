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

from bot.config import get_settings
from bot.handlers import commands, message


async def main() -> None:
    settings = get_settings()

    logging.basicConfig(
        level=settings.log_level,
        stream=sys.stdout,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )

    bot = Bot(token=settings.telegram_bot_token)
    dp = Dispatcher()

    # commands.router must be included before message.router: otherwise the catch-all
    # handler in message.router would intercept /start and /help before they get here.
    dp.include_router(commands.router)
    dp.include_router(message.router)

    await dp.start_polling(bot)


if __name__ == "__main__":
    asyncio.run(main())
