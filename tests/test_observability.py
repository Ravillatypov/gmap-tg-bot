"""Red tests for bot.observability (task_002, spec.md sec 5.2).

Covers ``JsonLogFormatter`` (LogRecord -> single-line JSON: ts/level/logger/message always
present, ``extra=`` fields merged as top-level keys, reserved LogRecord attributes never
leak, exc_info/traceback serialized without raising) and ``log_event(logger, event,
**fields)`` (calls ``logger.info(event, extra={"event": event, **fields})`` exactly).

``bot.observability`` does not exist yet - every test below is expected to fail at
collection with ``ModuleNotFoundError``, not because of a bug in the test itself.
"""

import json
import logging
from unittest.mock import MagicMock

from bot.observability import JsonLogFormatter, log_event

FORMATTER = JsonLogFormatter()

STANDARD_KEYS = {"ts", "level", "logger", "message"}

# Reserved LogRecord attributes that must never leak as stray top-level JSON keys
# (see bot/observability.py spec: filtered out unless explicitly passed via extra=).
RESERVED_ATTRS = [
    "msg",
    "args",
    "pathname",
    "filename",
    "module",
    "exc_text",
    "stack_info",
    "lineno",
    "funcName",
    "created",
    "msecs",
    "relativeCreated",
    "thread",
    "threadName",
    "processName",
    "process",
    "name",
    "levelname",
    "levelno",
]


def _emit(caplog, msg="hello world", extra=None, exc_info=None, level=logging.INFO, logger_name="test.observability"):
    """Emit one record through a real logger/caplog and return the raw LogRecord.

    Using a real ``logging.Logger.info(..., extra=...)`` call (rather than constructing
    ``logging.LogRecord`` directly) is important: ``extra=`` semantics (rejecting reserved
    key clashes, attaching each key as a plain record attribute) are implemented by
    ``Logger.makeRecord``, not by the LogRecord constructor.
    """
    logger = logging.getLogger(logger_name)
    with caplog.at_level(level, logger=logger_name):
        logger.log(level, msg, extra=extra, exc_info=exc_info)
    return caplog.records[-1]


# ---------------------------------------------------------------------------
# JsonLogFormatter: happy path - one JSON object per line, standard fields
# ---------------------------------------------------------------------------


def test_format_returns_json_loads_parseable_string(caplog):
    record = _emit(caplog, msg="hello world")

    formatted = FORMATTER.format(record)

    parsed = json.loads(formatted)  # must not raise
    assert isinstance(parsed, dict)


def test_format_contains_standard_fields_with_expected_values(caplog):
    record = _emit(caplog, msg="hello world", logger_name="test.observability.std")

    parsed = json.loads(FORMATTER.format(record))

    assert parsed["level"] == "INFO"
    assert parsed["logger"] == "test.observability.std"
    assert parsed["message"] == "hello world"
    assert isinstance(parsed["ts"], str)
    assert parsed["ts"] != ""


def test_format_output_is_a_single_line(caplog):
    record = _emit(caplog, msg="a message\nwith an embedded newline")

    formatted = FORMATTER.format(record)

    assert "\n" not in formatted
    # The embedded newline must still round-trip through the JSON string value.
    assert json.loads(formatted)["message"] == "a message\nwith an embedded newline"


# ---------------------------------------------------------------------------
# JsonLogFormatter: extra= fields become top-level keys
# ---------------------------------------------------------------------------


def test_extra_fields_become_top_level_keys(caplog):
    record = _emit(caplog, msg="link_received", extra={"event": "link_received", "format": "full_url"})

    parsed = json.loads(FORMATTER.format(record))

    assert parsed["event"] == "link_received"
    assert parsed["format"] == "full_url"
    # Still sibling to the standard fields, not nested.
    assert STANDARD_KEYS <= parsed.keys()


def test_extra_field_types_round_trip_through_json(caplog):
    record = _emit(
        caplog,
        msg="link_resolved",
        extra={
            "outcome": "success",
            "latency_ms": 42,
            "ratio": 1.5,
            "kind": None,
            "is_retry": False,
        },
    )

    parsed = json.loads(FORMATTER.format(record))

    assert parsed["outcome"] == "success"
    assert parsed["latency_ms"] == 42
    assert isinstance(parsed["latency_ms"], int)
    assert parsed["ratio"] == 1.5
    assert isinstance(parsed["ratio"], float)
    assert parsed["kind"] is None
    assert parsed["is_retry"] is False


# ---------------------------------------------------------------------------
# JsonLogFormatter: reserved LogRecord attributes never leak
# ---------------------------------------------------------------------------


def test_reserved_attributes_do_not_leak_without_extra(caplog):
    record = _emit(caplog, msg="plain message, no extra at all")

    parsed = json.loads(FORMATTER.format(record))

    for attr in RESERVED_ATTRS:
        assert attr not in parsed, f"reserved LogRecord attribute {attr!r} leaked into JSON output"
    assert set(parsed.keys()) == STANDARD_KEYS


def test_reserved_attributes_do_not_leak_alongside_extra_fields(caplog):
    record = _emit(caplog, msg="link_received", extra={"event": "link_received"})

    parsed = json.loads(FORMATTER.format(record))

    for attr in RESERVED_ATTRS:
        assert attr not in parsed, f"reserved LogRecord attribute {attr!r} leaked into JSON output"
    assert set(parsed.keys()) == STANDARD_KEYS | {"event"}


# ---------------------------------------------------------------------------
# JsonLogFormatter: exc_info / traceback
# ---------------------------------------------------------------------------


def test_format_with_exc_info_does_not_raise_and_stays_parseable(caplog):
    logger = logging.getLogger("test.observability.exc")
    with caplog.at_level(logging.ERROR, logger="test.observability.exc"):
        try:
            raise ValueError("boom")
        except ValueError:
            logger.exception("something failed")
    record = caplog.records[-1]

    formatted = FORMATTER.format(record)  # must not raise

    parsed = json.loads(formatted)
    assert isinstance(parsed, dict)


def test_exc_info_serialized_as_nonempty_string_field_with_exception_info(caplog):
    logger = logging.getLogger("test.observability.exc2")
    with caplog.at_level(logging.ERROR, logger="test.observability.exc2"):
        try:
            raise ValueError("boom")
        except ValueError:
            logger.exception("something failed")
    record = caplog.records[-1]

    parsed = json.loads(FORMATTER.format(record))

    exc_field = parsed.get("exc_info")
    assert isinstance(exc_field, str)
    assert exc_field != ""
    assert "ValueError" in exc_field or "boom" in exc_field


def test_no_exc_info_does_not_add_meaningless_field(caplog):
    record = _emit(caplog, msg="normal info line, no exception")

    parsed = json.loads(FORMATTER.format(record))

    # Either absent entirely, or present but falsy - never raises, never breaks parsing.
    assert not parsed.get("exc_info")


# ---------------------------------------------------------------------------
# JsonLogFormatter: serialization robustness (default=str fallback)
# ---------------------------------------------------------------------------


class _NotJsonNative:
    def __str__(self) -> str:
        return "weird-str-repr"


def test_non_json_native_extra_value_falls_back_to_str_without_raising(caplog):
    record = _emit(caplog, msg="weird payload", extra={"weird": _NotJsonNative()})

    formatted = FORMATTER.format(record)  # must not raise

    parsed = json.loads(formatted)
    assert parsed["weird"] == "weird-str-repr"


# ---------------------------------------------------------------------------
# log_event: happy path - logger.info called with expected extra shape
# ---------------------------------------------------------------------------


def test_log_event_sets_event_and_field_attributes_on_the_emitted_record(caplog):
    logger = logging.getLogger("test.observability.log_event.1")
    with caplog.at_level(logging.INFO, logger="test.observability.log_event.1"):
        log_event(logger, "link_received", format="full_url")

    record = caplog.records[-1]
    assert record.event == "link_received"
    assert record.format == "full_url"


def test_log_event_all_fields_match_value_and_type(caplog):
    logger = logging.getLogger("test.observability.log_event.2")
    with caplog.at_level(logging.INFO, logger="test.observability.log_event.2"):
        log_event(
            logger,
            "link_resolved",
            format="full_url",
            outcome="success",
            latency_ms=42,
            kind="venue",
        )

    record = caplog.records[-1]
    assert record.event == "link_resolved"
    assert record.format == "full_url"
    assert record.outcome == "success"
    assert record.latency_ms == 42
    assert isinstance(record.latency_ms, int)
    assert record.kind == "venue"


def test_log_event_message_equals_the_event_name(caplog):
    logger = logging.getLogger("test.observability.log_event.3")
    with caplog.at_level(logging.INFO, logger="test.observability.log_event.3"):
        log_event(logger, "link_received", format="short_link")

    record = caplog.records[-1]
    assert record.getMessage() == "link_received"


# ---------------------------------------------------------------------------
# log_event: exact call contract via a mocked logger
# ---------------------------------------------------------------------------


def test_log_event_calls_logger_info_with_exact_args_and_kwargs():
    logger = MagicMock()

    log_event(logger, "link_received", format="full_url")

    logger.info.assert_called_once_with("link_received", extra={"event": "link_received", "format": "full_url"})
    logger.debug.assert_not_called()
    logger.warning.assert_not_called()
    logger.error.assert_not_called()


def test_log_event_with_no_extra_fields_does_not_raise(caplog):
    logger = logging.getLogger("test.observability.log_event.4")
    with caplog.at_level(logging.INFO, logger="test.observability.log_event.4"):
        log_event(logger, "some_event")  # must not raise

    record = caplog.records[-1]
    assert record.event == "some_event"
