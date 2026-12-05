"""Red tests for bot/handlers/message.py (task_004, spec.md sec 5.3/sec 7).

The handler is the integration node: typing -> detect() (for `link_received`) ->
resolve() (with latency measurement) -> dispatch to sendVenue/sendLocation/sendMessage
(error) -> `link_resolved` -> never-crash. Per spec.md sec 7, the test approach mirrors
tests/test_main_smoke.py: a real ``Dispatcher.feed_update()`` with real ``Message``/
``Update`` objects, and the *only* mocked boundary is ``Bot.__call__`` (the point where
aiogram would make an actual Telegram Bot API HTTP call), via ``AsyncMock``. In addition,
``bot.handlers.message.resolve`` (the name imported into the handler module, not the
``bot.resolver.resolve`` source - see tests/test_resolve.py's identical monkeypatch
pattern for ``resolve_via_places``) is monkeypatched in most tests so this file exercises
handler-level dispatch logic only, never real network calls; resolve()'s own contract is
already covered end to end by tests/test_resolve.py / tests/test_shortlink.py.

Every test builds its own Dispatcher/Bot/reloaded message-router inside the test body
(never a module-level singleton) - same "fresh state per test" principle as
``_reload_handlers()`` in tests/test_main_smoke.py, and the same principle behind lesson
20260705-testclient-real-async-engine-cross-loop (even though this file has no DB engine
to leak across event loops, aiogram Router instances can only ever be attached to one
parent Dispatcher, so reusing one across tests/loops would raise on the second attach
regardless).

Until bot/handlers/message.py is replaced (task_004 developer step), it is a catch-all
stub that always sends STUB_REPLY_TEXT and never imports/calls ``resolve``, ``detect``,
``get_settings`` or ``build_s1_keyboard`` - so every test below is red either via
``AttributeError`` from ``monkeypatch.setattr(message_module, "resolve", ...)`` (module
has no such attribute yet) or via a real assertion failure against the stub's actual
(wrong) behavior.
"""

import datetime
import io
import json
import logging
from unittest.mock import AsyncMock

import pytest
from aiogram import Bot, Dispatcher
from aiogram.methods import SendChatAction, SendLocation, SendMessage, SendVenue
from aiogram.types import Chat, InlineKeyboardMarkup, Message, Sticker, Update

from bot.models import ResolvedPoint, ResolveError
from bot.observability import JsonLogFormatter
from bot.replies import texts
from bot.replies.texts import NO_LINK_TEXT, RESOLVE_FAILED_TEXT, UNSUPPORTED_FORMAT_TEXT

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


def _fresh_message_module():
    """(Re)import bot.handlers.message and reload it for a fresh, unattached Router.

    Mirrors ``_reload_handlers()`` in tests/test_main_smoke.py: aiogram routers can only
    ever be attached to a single parent Dispatcher, and ``message.router`` is a
    module-level singleton, so every test needs its own never-attached Router.
    """
    import importlib

    import bot.handlers.message as message_module

    importlib.reload(message_module)
    return message_module


def _build_dispatcher(message_module) -> Dispatcher:
    dp = Dispatcher()
    dp.include_router(message_module.router)
    return dp


@pytest.fixture(autouse=True)
def _settings_env(monkeypatch):
    """Provide a valid TELEGRAM_BOT_TOKEN for the handler's own ``get_settings()`` call.

    ``get_settings()`` (bot/config.py) is process-wide ``lru_cache``'d; clearing it before
    and after each test prevents one test's env from leaking into another via the cache.
    """
    from bot.config import get_settings

    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", PLACEHOLDER_TOKEN)
    monkeypatch.delenv("GOOGLE_MAPS_API_KEY", raising=False)
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


def _sent_calls_of_type(sent: AsyncMock, method_type: type) -> list:
    return [call.args[0] for call in sent.await_args_list if isinstance(call.args[0], method_type)]


# ---------------------------------------------------------------------------
# 1. ResolvedPoint(title, address) -> sendVenue.
# ---------------------------------------------------------------------------


async def test_resolved_point_with_title_sends_venue(monkeypatch):
    message_module = _fresh_message_module()
    dp = _build_dispatcher(message_module)
    bot = Bot(token=PLACEHOLDER_TOKEN)

    sent = AsyncMock()
    monkeypatch.setattr(Bot, "__call__", sent)

    resolved = ResolvedPoint(
        lat=59.4372,
        lng=24.7454,
        title="Some Cafe",
        address="1 Example St, Tallinn",
        source_url="https://maps.app.goo.gl/abc123",
    )

    async def fake_resolve(text, settings):
        return resolved

    monkeypatch.setattr(message_module, "resolve", fake_resolve)

    update = _build_update(_build_message(text="check this out https://maps.app.goo.gl/abc123"))
    await dp.feed_update(bot, update)

    venue_calls = _sent_calls_of_type(sent, SendVenue)
    assert len(venue_calls) == 1
    venue = venue_calls[0]

    assert venue.latitude == resolved.lat
    assert venue.longitude == resolved.lng
    assert venue.title == resolved.title
    assert venue.address == resolved.address
    assert isinstance(venue.reply_markup, InlineKeyboardMarkup)
    assert [len(row) for row in venue.reply_markup.inline_keyboard] == [1, 1, 1]
    button_texts = [row[0].text for row in venue.reply_markup.inline_keyboard]
    assert button_texts == ["Waze", "Uber", "Open in Google Maps"]


# ---------------------------------------------------------------------------
# 2. ResolvedPoint(title=None) -> sendLocation.
# ---------------------------------------------------------------------------


async def test_resolved_point_without_title_sends_location(monkeypatch):
    message_module = _fresh_message_module()
    dp = _build_dispatcher(message_module)
    bot = Bot(token=PLACEHOLDER_TOKEN)

    sent = AsyncMock()
    monkeypatch.setattr(Bot, "__call__", sent)

    resolved = ResolvedPoint(
        lat=1.23,
        lng=4.56,
        title=None,
        address=None,
        source_url="https://maps.app.goo.gl/xyz789",
    )

    async def fake_resolve(text, settings):
        return resolved

    monkeypatch.setattr(message_module, "resolve", fake_resolve)

    update = _build_update(_build_message(text="https://maps.app.goo.gl/xyz789"))
    await dp.feed_update(bot, update)

    location_calls = _sent_calls_of_type(sent, SendLocation)
    assert len(location_calls) == 1
    location = location_calls[0]

    assert location.latitude == resolved.lat
    assert location.longitude == resolved.lng
    # SendLocation has no title/address fields at all (unlike SendVenue) - nothing to set.
    assert not hasattr(location, "title")
    assert not hasattr(location, "address")
    assert isinstance(location.reply_markup, InlineKeyboardMarkup)
    assert [len(row) for row in location.reply_markup.inline_keyboard] == [1, 1, 1]


# ---------------------------------------------------------------------------
# 3-5. ResolveError(kind) -> matching error text via sendMessage.
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("error_kind", "expected_text"),
    [
        ("unsupported_format", UNSUPPORTED_FORMAT_TEXT),
        ("resolve_failed", RESOLVE_FAILED_TEXT),
        ("not_a_link", NO_LINK_TEXT),
        # Looked up lazily so a missing constant fails this case, not the whole module at collection.
        ("place_not_found", getattr(texts, "PLACE_NOT_FOUND_TEXT", "<PLACE_NOT_FOUND_TEXT missing>")),
    ],
)
async def test_resolve_error_kind_sends_matching_text(monkeypatch, error_kind, expected_text):
    message_module = _fresh_message_module()
    dp = _build_dispatcher(message_module)
    bot = Bot(token=PLACEHOLDER_TOKEN)

    sent = AsyncMock()
    monkeypatch.setattr(Bot, "__call__", sent)

    async def fake_resolve(text, settings):
        return ResolveError(error_kind)

    monkeypatch.setattr(message_module, "resolve", fake_resolve)

    update = _build_update(_build_message(text="some message text"))
    await dp.feed_update(bot, update)

    message_calls = _sent_calls_of_type(sent, SendMessage)
    assert len(message_calls) == 1
    assert message_calls[0].text == expected_text


# ---------------------------------------------------------------------------
# 6. Empty/non-text input (sticker without caption) -> not_a_link path, no crash.
# ---------------------------------------------------------------------------


async def test_sticker_without_caption_is_treated_as_not_a_link(monkeypatch):
    message_module = _fresh_message_module()
    dp = _build_dispatcher(message_module)
    bot = Bot(token=PLACEHOLDER_TOKEN)

    sent = AsyncMock()
    monkeypatch.setattr(Bot, "__call__", sent)

    async def fake_resolve(text, settings):
        assert text == ""  # sticker has neither .text nor .caption
        return ResolveError("not_a_link")

    monkeypatch.setattr(message_module, "resolve", fake_resolve)

    sticker = Sticker(
        file_id="AAAA-sticker-file-id",
        file_unique_id="AAAA-sticker-unique-id",
        type="regular",
        width=100,
        height=100,
        is_animated=False,
        is_video=False,
    )
    update = _build_update(_build_message(sticker=sticker))

    await dp.feed_update(bot, update)  # must not raise

    message_calls = _sent_calls_of_type(sent, SendMessage)
    assert len(message_calls) == 1
    assert message_calls[0].text == NO_LINK_TEXT


# ---------------------------------------------------------------------------
# 7. send_chat_action (typing) happens before resolve().
# ---------------------------------------------------------------------------


async def test_send_chat_action_happens_before_resolve(monkeypatch):
    message_module = _fresh_message_module()
    dp = _build_dispatcher(message_module)
    bot = Bot(token=PLACEHOLDER_TOKEN)

    order: list[str] = []

    def record_bot_call(method):
        order.append(f"bot:{type(method).__name__}")
        return None

    sent = AsyncMock(side_effect=record_bot_call)
    monkeypatch.setattr(Bot, "__call__", sent)

    async def fake_resolve(text, settings):
        order.append("resolve")
        return ResolvedPoint(lat=1.0, lng=2.0, title=None, address=None, source_url="https://maps.app.goo.gl/order")

    monkeypatch.setattr(message_module, "resolve", fake_resolve)

    update = _build_update(_build_message(text="https://maps.app.goo.gl/order"))
    await dp.feed_update(bot, update)

    assert "bot:SendChatAction" in order
    assert "resolve" in order
    assert order.index("bot:SendChatAction") < order.index("resolve")

    typing_calls = _sent_calls_of_type(sent, SendChatAction)
    assert len(typing_calls) == 1
    assert typing_calls[0].chat_id == 1
    assert typing_calls[0].action == "typing"


# ---------------------------------------------------------------------------
# 8. resolve() raises -> handler does not crash, sends RESOLVE_FAILED_TEXT, logs it.
# ---------------------------------------------------------------------------


async def test_resolve_exception_falls_back_to_resolve_failed_text(monkeypatch, caplog):
    message_module = _fresh_message_module()
    dp = _build_dispatcher(message_module)
    bot = Bot(token=PLACEHOLDER_TOKEN)

    sent = AsyncMock()
    monkeypatch.setattr(Bot, "__call__", sent)

    async def broken_resolve(text, settings):
        raise RuntimeError("boom - resolve should never raise, but defense in depth")

    monkeypatch.setattr(message_module, "resolve", broken_resolve)

    caplog.set_level(logging.ERROR)

    update = _build_update(_build_message(text="https://maps.app.goo.gl/boom"))
    await dp.feed_update(bot, update)  # must not raise

    message_calls = _sent_calls_of_type(sent, SendMessage)
    assert len(message_calls) == 1
    assert message_calls[0].text == RESOLVE_FAILED_TEXT

    assert any(record.levelname == "ERROR" for record in caplog.records)


# ---------------------------------------------------------------------------
# 9. answer_venue (render) raises after a successful resolve() -> fallback sent,
#    and link_resolved{outcome=success} was still logged before the render failure.
# ---------------------------------------------------------------------------


async def test_render_failure_after_successful_resolve_still_logs_success_and_falls_back(monkeypatch, caplog):
    message_module = _fresh_message_module()
    dp = _build_dispatcher(message_module)
    bot = Bot(token=PLACEHOLDER_TOKEN)

    def raise_for_venue(method):
        if isinstance(method, SendVenue):
            raise RuntimeError("telegram API rejected sendVenue")
        return None

    sent = AsyncMock(side_effect=raise_for_venue)
    monkeypatch.setattr(Bot, "__call__", sent)

    resolved = ResolvedPoint(
        lat=10.0, lng=20.0, title="Render-Failure Cafe", address="Somewhere", source_url="https://maps.app.goo.gl/rf"
    )

    async def fake_resolve(text, settings):
        return resolved

    monkeypatch.setattr(message_module, "resolve", fake_resolve)

    caplog.set_level(logging.INFO)

    update = _build_update(_build_message(text="https://maps.app.goo.gl/rf"))
    await dp.feed_update(bot, update)  # must not raise despite the render failure

    # The venue send was attempted (and failed) - proves the failure happened post-resolve.
    assert len(_sent_calls_of_type(sent, SendVenue)) == 1

    # A fallback error message was still sent.
    message_calls = _sent_calls_of_type(sent, SendMessage)
    assert len(message_calls) == 1
    assert message_calls[0].text == RESOLVE_FAILED_TEXT

    # link_resolved{outcome=success} was logged - and logged BEFORE the render failure was
    # logged (spec.md sec 5.3 step 5: log_resolved happens before the render attempt, so a
    # rendering failure never erases the fact that resolve() itself already succeeded).
    records = caplog.records
    resolved_index = next(i for i, r in enumerate(records) if getattr(r, "event", None) == "link_resolved")
    assert getattr(records[resolved_index], "outcome", None) == "success"

    error_index = next(i for i, r in enumerate(records) if r.levelname == "ERROR")
    assert resolved_index < error_index


# ---------------------------------------------------------------------------
# 10. Structured JSON logs: one line per event, parses via json.loads, no raw text/URL.
# ---------------------------------------------------------------------------


async def test_logs_are_json_lines_with_expected_keys_and_no_raw_text(monkeypatch):
    message_module = _fresh_message_module()
    dp = _build_dispatcher(message_module)
    bot = Bot(token=PLACEHOLDER_TOKEN)

    sent = AsyncMock()
    monkeypatch.setattr(Bot, "__call__", sent)

    resolved = ResolvedPoint(
        lat=1.0,
        lng=2.0,
        title="Secret Cafe",
        address="Secret Address",
        source_url="https://maps.app.goo.gl/SECRET123",
    )

    async def fake_resolve(text, settings):
        return resolved

    monkeypatch.setattr(message_module, "resolve", fake_resolve)

    stream = io.StringIO()
    handler = logging.StreamHandler(stream)
    handler.setFormatter(JsonLogFormatter())
    logger = logging.getLogger("bot.handlers.message")
    previous_level = logger.level
    logger.addHandler(handler)
    logger.setLevel(logging.INFO)

    secret_text = "come check this place out https://maps.app.goo.gl/SECRET123 see you there"
    try:
        update = _build_update(_build_message(text=secret_text))
        await dp.feed_update(bot, update)
    finally:
        logger.removeHandler(handler)
        logger.setLevel(previous_level)

    raw_output = stream.getvalue()
    assert secret_text not in raw_output
    assert "SECRET123" not in raw_output

    lines = [line for line in raw_output.splitlines() if line.strip()]
    assert len(lines) >= 2
    parsed_lines = [json.loads(line) for line in lines]  # must be valid JSON, one obj/line

    received_events = [p for p in parsed_lines if p.get("event") == "link_received"]
    assert len(received_events) == 1
    assert "format" in received_events[0]

    resolved_events = [p for p in parsed_lines if p.get("event") == "link_resolved"]
    assert len(resolved_events) == 1
    resolved_event = resolved_events[0]
    assert {"format", "outcome", "latency_ms", "kind"}.issubset(resolved_event.keys())
    assert resolved_event["outcome"] == "success"
    assert resolved_event["kind"] == "venue"
    assert isinstance(resolved_event["latency_ms"], (int, float))


# ---------------------------------------------------------------------------
# 11. Very long text (>4000 chars) with a valid link in the tail resolves normally.
#     Not mocking resolve() here: full_url format needs no network at all (real
#     bot.resolver.resolve -> parse_full_url()), so this exercises the real pipeline.
# ---------------------------------------------------------------------------


async def test_long_text_with_link_in_tail_resolves_normally(monkeypatch):
    message_module = _fresh_message_module()
    dp = _build_dispatcher(message_module)
    bot = Bot(token=PLACEHOLDER_TOKEN)

    sent = AsyncMock()
    monkeypatch.setattr(Bot, "__call__", sent)

    filler = "lorem ipsum dolor sit amet consectetur adipiscing elit " * 80
    url = "https://www.google.com/maps/place/Cafe+Test/@59.4372,24.7454,17z"
    text = filler + " " + url
    assert len(text) > 4000

    update = _build_update(_build_message(text=text))
    await dp.feed_update(bot, update)  # real resolve() - full_url path, no network involved

    venue_calls = _sent_calls_of_type(sent, SendVenue)
    assert len(venue_calls) == 1
    venue = venue_calls[0]

    assert venue.latitude == pytest.approx(59.4372)
    assert venue.longitude == pytest.approx(24.7454)
    assert venue.title == "Cafe Test"
    assert venue.address == ""
    assert isinstance(venue.reply_markup, InlineKeyboardMarkup)


# ---------------------------------------------------------------------------
# 12. I2 s3: point_source in {geocoded, link_weak} -> venue with the check-point line.
# ---------------------------------------------------------------------------


async def _feed_resolved(monkeypatch, resolved: ResolvedPoint, text: str = "https://maps.app.goo.gl/abc123") -> AsyncMock:
    message_module = _fresh_message_module()
    dp = _build_dispatcher(message_module)
    bot = Bot(token=PLACEHOLDER_TOKEN)

    sent = AsyncMock()
    monkeypatch.setattr(Bot, "__call__", sent)

    async def fake_resolve(text, settings):
        return resolved

    monkeypatch.setattr(message_module, "resolve", fake_resolve)

    await dp.feed_update(bot, _build_update(_build_message(text=text)))
    return sent


async def test_geocoded_point_with_title_and_address_sends_venue_with_check_point_mark(monkeypatch):
    resolved = ResolvedPoint(
        lat=59.4372,
        lng=24.7454,
        title="Some Cafe",
        address="1 Example St, Tallinn",
        source_url="https://maps.apple.com/?address=1+Example+St",
        provider="apple",
        point_source="geocoded",
    )

    sent = await _feed_resolved(monkeypatch, resolved, "https://maps.apple.com/?address=1+Example+St")

    assert _sent_calls_of_type(sent, SendLocation) == []
    venue_calls = _sent_calls_of_type(sent, SendVenue)
    assert len(venue_calls) == 1
    venue = venue_calls[0]
    assert venue.latitude == resolved.lat
    assert venue.longitude == resolved.lng
    assert venue.title == resolved.title
    assert venue.address.startswith(texts.CHECK_POINT_MARK)
    assert resolved.address in venue.address
    assert isinstance(venue.reply_markup, InlineKeyboardMarkup)
    assert [len(row) for row in venue.reply_markup.inline_keyboard] == [1, 1, 1]


async def test_link_weak_point_without_title_and_address_sends_venue_titled_with_mark(monkeypatch):
    resolved = ResolvedPoint(
        lat=1.5,
        lng=2.5,
        title=None,
        address=None,
        source_url="https://maps.apple.com/?sll=1.5,2.5",
        provider="apple",
        point_source="link_weak",
    )

    sent = await _feed_resolved(monkeypatch, resolved, "https://maps.apple.com/?sll=1.5,2.5")

    assert _sent_calls_of_type(sent, SendLocation) == []
    venue_calls = _sent_calls_of_type(sent, SendVenue)
    assert len(venue_calls) == 1
    venue = venue_calls[0]
    assert venue.title == texts.CHECK_POINT_MARK
    assert venue.address.startswith(texts.CHECK_POINT_MARK)
    assert venue.address.strip() == texts.CHECK_POINT_MARK
    assert isinstance(venue.reply_markup, InlineKeyboardMarkup)
    assert [len(row) for row in venue.reply_markup.inline_keyboard] == [1, 1, 1]


async def test_geocoded_point_without_address_has_exactly_the_mark_as_address(monkeypatch):
    resolved = ResolvedPoint(
        lat=3.0,
        lng=4.0,
        title="Named Place",
        address=None,
        source_url="https://maps.apple.com/?q=x",
        provider="apple",
        point_source="geocoded",
    )

    sent = await _feed_resolved(monkeypatch, resolved, "https://maps.apple.com/?q=x")

    venue_calls = _sent_calls_of_type(sent, SendVenue)
    assert len(venue_calls) == 1
    assert venue_calls[0].title == "Named Place"
    assert venue_calls[0].address == texts.CHECK_POINT_MARK


async def test_link_weak_point_with_address_keeps_address_after_the_mark(monkeypatch):
    resolved = ResolvedPoint(
        lat=5.0,
        lng=6.0,
        title=None,
        address="9 Weak Rd",
        source_url="https://maps.apple.com/?sll=5,6",
        provider="apple",
        point_source="link_weak",
    )

    sent = await _feed_resolved(monkeypatch, resolved, "https://maps.apple.com/?sll=5,6")

    venue = _sent_calls_of_type(sent, SendVenue)[0]
    assert venue.title == texts.CHECK_POINT_MARK
    assert venue.address.startswith(texts.CHECK_POINT_MARK)
    assert "9 Weak Rd" in venue.address


@pytest.mark.parametrize("point_source", ["link", "place_page"])
async def test_trusted_point_without_title_still_sends_location_without_mark(monkeypatch, point_source):
    resolved = ResolvedPoint(
        lat=7.0,
        lng=8.0,
        title=None,
        address=None,
        source_url="https://maps.app.goo.gl/trusted",
        point_source=point_source,
    )

    sent = await _feed_resolved(monkeypatch, resolved)

    assert _sent_calls_of_type(sent, SendVenue) == []
    location_calls = _sent_calls_of_type(sent, SendLocation)
    assert len(location_calls) == 1
    assert location_calls[0].latitude == resolved.lat
    assert location_calls[0].longitude == resolved.lng


@pytest.mark.parametrize("point_source", ["link", "place_page"])
async def test_trusted_point_with_title_sends_venue_without_mark(monkeypatch, point_source):
    resolved = ResolvedPoint(
        lat=7.0,
        lng=8.0,
        title="Trusted Cafe",
        address="2 Trusted St",
        source_url="https://maps.app.goo.gl/trusted",
        point_source=point_source,
    )

    sent = await _feed_resolved(monkeypatch, resolved)

    venue_calls = _sent_calls_of_type(sent, SendVenue)
    assert len(venue_calls) == 1
    assert venue_calls[0].title == "Trusted Cafe"
    assert venue_calls[0].address == "2 Trusted St"
    assert texts.CHECK_POINT_MARK not in venue_calls[0].address


async def test_google_point_with_default_point_source_has_no_check_point_mark(monkeypatch):
    # Google regression: a Places-fallback point keeps the default point_source="link".
    resolved = ResolvedPoint(
        lat=9.0,
        lng=10.0,
        title="Google Place",
        address="3 Google Way",
        source_url="https://maps.app.goo.gl/g",
    )
    assert resolved.point_source == "link"

    sent = await _feed_resolved(monkeypatch, resolved)

    venue = _sent_calls_of_type(sent, SendVenue)[0]
    assert venue.title == "Google Place"
    assert venue.address == "3 Google Way"


# ---------------------------------------------------------------------------
# 13. I2 s4: provider / point_source in the link_received / link_resolved log events.
# ---------------------------------------------------------------------------


async def _feed_and_capture_events(monkeypatch, result, text: str) -> list[dict]:
    message_module = _fresh_message_module()
    dp = _build_dispatcher(message_module)
    bot = Bot(token=PLACEHOLDER_TOKEN)

    monkeypatch.setattr(Bot, "__call__", AsyncMock())

    async def fake_resolve(text, settings):
        return result

    monkeypatch.setattr(message_module, "resolve", fake_resolve)

    stream = io.StringIO()
    handler = logging.StreamHandler(stream)
    handler.setFormatter(JsonLogFormatter())
    logger = logging.getLogger("bot.handlers.message")
    previous_level = logger.level
    logger.addHandler(handler)
    logger.setLevel(logging.INFO)
    try:
        await dp.feed_update(bot, _build_update(_build_message(text=text)))
    finally:
        logger.removeHandler(handler)
        logger.setLevel(previous_level)

    raw_output = stream.getvalue()
    assert text not in raw_output  # privacy: the raw message never reaches the log
    return [json.loads(line) for line in raw_output.splitlines() if line.strip()]


def _event(events: list[dict], name: str) -> dict:
    matching = [e for e in events if e.get("event") == name]
    assert len(matching) == 1
    return matching[0]


async def test_google_link_logs_provider_google_on_both_events(monkeypatch):
    resolved = ResolvedPoint(lat=1.0, lng=2.0, title="Cafe", address="Addr", source_url="https://maps.app.goo.gl/PRIV456")

    events = await _feed_and_capture_events(monkeypatch, resolved, "https://maps.app.goo.gl/PRIV456")

    received = _event(events, "link_received")
    assert received["provider"] == "google"
    assert received["format"] == "short_link"

    logged = _event(events, "link_resolved")
    assert {"format", "provider", "outcome", "point_source", "latency_ms", "kind"}.issubset(logged.keys())
    assert logged["provider"] == "google"
    assert logged["format"] == "short_link"
    assert logged["outcome"] == "success"
    assert logged["point_source"] == "link"
    assert logged["kind"] == "venue"


async def test_apple_link_logs_provider_apple_and_point_source_of_result(monkeypatch):
    resolved = ResolvedPoint(
        lat=1.0,
        lng=2.0,
        title=None,
        address="Addr",
        source_url="https://maps.apple.com/?address=PRIV",
        provider="apple",
        point_source="geocoded",
    )

    events = await _feed_and_capture_events(monkeypatch, resolved, "https://maps.apple.com/?address=PRIV")

    assert _event(events, "link_received")["provider"] == "apple"
    logged = _event(events, "link_resolved")
    assert logged["provider"] == "apple"
    assert logged["outcome"] == "success"
    assert logged["point_source"] == "geocoded"
    assert logged["kind"] == "venue"


@pytest.mark.parametrize("point_source", ["link", "link_weak", "place_page", "geocoded"])
async def test_link_resolved_point_source_mirrors_result(monkeypatch, point_source):
    resolved = ResolvedPoint(
        lat=1.0,
        lng=2.0,
        title=None,
        address=None,
        source_url="https://maps.apple.com/?ll=1,2",
        provider="apple",
        point_source=point_source,
    )

    events = await _feed_and_capture_events(monkeypatch, resolved, "https://maps.apple.com/?ll=1,2")

    assert _event(events, "link_resolved")["point_source"] == point_source


@pytest.mark.parametrize("error_kind", ["unsupported_format", "resolve_failed", "place_not_found"])
async def test_resolve_error_logs_null_point_source_and_kind(monkeypatch, error_kind):
    events = await _feed_and_capture_events(monkeypatch, ResolveError(error_kind), "https://maps.apple.com/?address=PRIVERR")

    logged = _event(events, "link_resolved")
    assert logged["provider"] == "apple"
    assert logged["outcome"] == error_kind
    assert logged["point_source"] is None
    assert logged["kind"] is None
    assert isinstance(logged["latency_ms"], (int, float))


async def test_no_link_logs_provider_null(monkeypatch):
    events = await _feed_and_capture_events(monkeypatch, ResolveError("not_a_link"), "just some words, no link")

    received = _event(events, "link_received")
    assert received["format"] == "no_link"
    assert "provider" in received
    assert received["provider"] is None

    logged = _event(events, "link_resolved")
    assert logged["provider"] is None
    assert logged["outcome"] == "not_a_link"
    assert logged["point_source"] is None
