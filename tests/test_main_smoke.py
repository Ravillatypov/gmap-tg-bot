"""Smoke tests for bot.main / bot.handlers wiring (task_004, spec.md sec 5.8).

Required smoke checks per spec sec 5.8:
1. ``import bot.main`` is safe without network, without a running event loop, and without
   ``TELEGRAM_BOT_TOKEN`` set (RISK medium, bot/main.py: no Bot/Settings construction at
   import time - only inside ``main()``).
2. ``Settings`` built from test env values validates.
3. A ``Dispatcher`` can register both ``commands.router`` and ``message.router`` without
   raising.

The remaining tests exercise the real ``bot.main.main()`` wiring end to end (commands
registered before the catch-all, identical onboarding text for /start and /help, no crash
on any input including non-text messages and a failing outgoing call) via
``Dispatcher.feed_update``. The only mocked boundary is ``Bot.__call__`` (the point where
aiogram would make an actual Telegram Bot API HTTP call) - no real network access happens
anywhere in this file, and ``Dispatcher.start_polling`` is replaced so ``main()`` returns
instead of polling forever.

Imports of not-yet-existing modules (``bot.main``, ``bot.handlers.commands``,
``bot.handlers.message``) are done lazily inside each test function (not at module level),
so a missing module fails only the tests that need it instead of a single collection error
hiding every test in this file.
"""

import datetime
import os
import subprocess
import sys
from pathlib import Path
from unittest.mock import AsyncMock

import pytest
from aiogram import Bot, Dispatcher
from aiogram.types import Chat, Message, Sticker, Update

REPO_ROOT = Path(__file__).resolve().parents[1]
# aiogram validates the token shape (digits ":" alnum) even though no request is ever sent.
PLACEHOLDER_TOKEN = "123456:test-token-placeholder"  # nosec - not a real secret


def _build_message(**overrides) -> Message:
    fields = {
        "message_id": 1,
        "date": datetime.datetime(2026, 1, 1, tzinfo=datetime.timezone.utc),
        "chat": Chat(id=1, type="private"),
    }
    fields.update(overrides)
    return Message(**fields)


def _build_update(message: Message, update_id: int = 1) -> Update:
    return Update(update_id=update_id, message=message)


def _reload_handlers():
    """(Re)import bot.handlers.commands/message and reload them so each caller gets fresh,
    unattached Router instances.

    aiogram routers can only ever be attached to a single parent Dispatcher
    (``router.parent_router = dp`` raises ``RuntimeError`` on a second attach), and
    ``commands.router`` / ``message.router`` are module-level singletons. Several tests in
    this file each build their own Dispatcher and attach these routers, so every test must
    start from a clean, never-attached Router - otherwise test order would make later tests
    fail with an unrelated "Router is already attached" error instead of testing anything
    about bot.main/handlers.
    """
    import importlib

    import bot.handlers.commands as commands_module
    import bot.handlers.message as message_module

    importlib.reload(commands_module)
    importlib.reload(message_module)
    return commands_module, message_module


# ---------------------------------------------------------------------------
# Test 1 (spec sec 5.8): import bot.main is safe without network / event loop.
# ---------------------------------------------------------------------------


def test_import_bot_main_does_not_raise_without_token_or_network():
    """``import bot.main`` must succeed in a clean-env subprocess (no token, no .env).

    Runs in a subprocess so this is independent of other tests' monkeypatched env vars
    and of module import caching. A module-level ``Settings()``/``Bot()`` construction
    would make this fail with a non-zero exit code, which is exactly the RISK (medium)
    this test guards against.
    """
    env = os.environ.copy()
    for key in ("TELEGRAM_BOT_TOKEN", "GOOGLE_MAPS_API_KEY", "LOG_LEVEL", "HTTP_TIMEOUT"):
        env.pop(key, None)

    result = subprocess.run(
        [sys.executable, "-c", "import bot.main"],
        cwd=REPO_ROOT,
        env=env,
        capture_output=True,
        text=True,
        timeout=30,
    )

    assert result.returncode == 0, result.stderr


# ---------------------------------------------------------------------------
# Test 2 (spec sec 5.8): Settings built from test env values validates.
# ---------------------------------------------------------------------------


def test_settings_with_test_env_validates(monkeypatch):
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", PLACEHOLDER_TOKEN)

    from bot.config import Settings

    settings = Settings(_env_file=None)

    assert settings.telegram_bot_token == PLACEHOLDER_TOKEN


# ---------------------------------------------------------------------------
# Test 3 (spec sec 5.8): Dispatcher registers both routers without raising.
# ---------------------------------------------------------------------------


def test_dispatcher_includes_commands_and_message_routers_without_raising():
    commands, message = _reload_handlers()

    dp = Dispatcher()

    dp.include_router(commands.router)
    dp.include_router(message.router)

    assert commands.router in dp.sub_routers
    assert message.router in dp.sub_routers


# ---------------------------------------------------------------------------
# Integration-style tests against the real bot.main.main() wiring.
# No real Telegram API call ever happens: Bot.__call__ (the HTTP boundary) is mocked,
# and Dispatcher.start_polling is replaced so main() returns instead of polling forever.
# ---------------------------------------------------------------------------


@pytest.fixture
async def wired_dispatcher(monkeypatch):
    """Build the real Bot + Dispatcher from ``bot.main.main()`` without polling/network.

    Returns a ``(dispatcher, bot)`` tuple captured from the arguments
    ``bot.main.main()`` passes to ``Dispatcher.start_polling``.
    """
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", PLACEHOLDER_TOKEN)

    _reload_handlers()

    import bot.main as bot_main

    captured = {}

    async def fake_start_polling(self, bot, *args, **kwargs):
        captured["dp"] = self
        captured["bot"] = bot

    monkeypatch.setattr(Dispatcher, "start_polling", fake_start_polling)

    await bot_main.main()

    assert "dp" in captured, "bot.main.main() must call dp.start_polling(bot)"
    return captured["dp"], captured["bot"]


async def test_main_builds_dispatcher_and_bot_without_network(wired_dispatcher):
    dp, bot = wired_dispatcher

    assert isinstance(dp, Dispatcher)
    assert isinstance(bot, Bot)


async def test_start_and_help_send_identical_onboarding_text(wired_dispatcher, monkeypatch):
    """DoD: /start and /help must produce the exact same ONBOARDING_TEXT.

    This only passes if commands.router is registered before message.router - otherwise
    the catch-all in message.router (which must match ANY non-command message) would
    intercept /start and /help first and reply with STUB_REPLY_TEXT instead.
    """
    from bot.replies.texts import ONBOARDING_TEXT

    dp, bot = wired_dispatcher

    sent = AsyncMock()
    monkeypatch.setattr(Bot, "__call__", sent)

    await dp.feed_update(bot, _build_update(_build_message(text="/start"), update_id=1))
    await dp.feed_update(bot, _build_update(_build_message(text="/help"), update_id=2))

    assert sent.await_count == 2
    sent_texts = [call.args[0].text for call in sent.await_args_list]
    assert sent_texts[0] == ONBOARDING_TEXT
    assert sent_texts[1] == ONBOARDING_TEXT


async def test_catchall_replies_with_no_link_text_for_plain_message(wired_dispatcher, monkeypatch):
    """A plain message with no Google Maps link gets the S-4 NO_LINK_TEXT reply (task_004:
    real resolve() pipeline replaces the old STUB_REPLY_TEXT placeholder). Two outgoing
    calls are expected: the typing indicator (sendChatAction), then the S-4 reply.
    """
    from bot.replies.texts import NO_LINK_TEXT

    dp, bot = wired_dispatcher

    sent = AsyncMock()
    monkeypatch.setattr(Bot, "__call__", sent)

    update = _build_update(_build_message(text="how do I use this?"), update_id=1)
    await dp.feed_update(bot, update)

    assert sent.await_count == 2
    sent_texts = [getattr(call.args[0], "text", None) for call in sent.await_args_list]
    assert NO_LINK_TEXT in sent_texts


async def test_catchall_does_not_raise_on_non_text_message(wired_dispatcher, monkeypatch):
    """Edge case (spec: non-text message, e.g. sticker/photo - catch-all must not crash).

    A sticker with no caption yields an empty resolve() input text, which is treated
    identically to any other link-less message: the S-4 NO_LINK_TEXT reply, no crash.
    """
    from bot.replies.texts import NO_LINK_TEXT

    dp, bot = wired_dispatcher

    sent = AsyncMock()
    monkeypatch.setattr(Bot, "__call__", sent)

    sticker = Sticker(
        file_id="AAAA-sticker-file-id",
        file_unique_id="AAAA-sticker-unique-id",
        type="regular",
        width=100,
        height=100,
        is_animated=False,
        is_video=False,
    )
    update = _build_update(_build_message(sticker=sticker), update_id=1)

    await dp.feed_update(bot, update)  # must not raise

    assert sent.await_count == 2
    sent_texts = [getattr(call.args[0], "text", None) for call in sent.await_args_list]
    assert NO_LINK_TEXT in sent_texts


async def test_catchall_does_not_raise_when_sending_reply_fails(wired_dispatcher, monkeypatch):
    """NFR (the bot must not crash on any input): even if the outgoing Bot API call itself
    raises (here, on the very first call - sendChatAction), the message handler must
    swallow the exception (try/except + logging) so that processing the update completes
    instead of propagating and killing the process. The message text has no link, so
    resolve() itself would not need any network call anyway - this test only exercises the
    "the Bot API transport is down" failure mode (spec.md sec 6, scenario 10).
    """
    dp, bot = wired_dispatcher

    monkeypatch.setattr(Bot, "__call__", AsyncMock(side_effect=RuntimeError("network down")))

    update = _build_update(_build_message(text="anything"), update_id=1)

    await dp.feed_update(bot, update)  # must not raise despite the failing Bot API call
