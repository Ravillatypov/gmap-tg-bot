"""Structured JSON logging (spec.md sec 5.2, analytics-spec privacy requirement).

One stdout line == one JSON object, never free text - this is the sole observability
mechanism for the ``link_received``/``link_resolved`` analytics events (no separate
analytics module). ``JsonLogFormatter`` renders every ``LogRecord`` as a single-line
JSON object; ``log_event`` is the helper used by call sites to emit a named event with
structured properties. Never pass raw message text or full URLs as field values -
privacy (analytics-spec / architecture NFR).
"""

from __future__ import annotations

import datetime
import json
import logging

# LogRecord attributes that are always present on every record and are not
# event-specific data - never surfaced as top-level JSON keys (filtered out so
# only fields explicitly passed via `extra=` show up in the output).
_RESERVED_ATTRS = frozenset(logging.makeLogRecord({}).__dict__) | {"message", "asctime"}


class JsonLogFormatter(logging.Formatter):
    """Render each LogRecord as a single JSON line (stdout), never as free text.

    Standard fields always present: ts, level, logger, message. Any additional
    keyword passed via `extra=` on the logging call (e.g. event properties) is
    merged in verbatim - this is how log_event() attaches event properties
    without a second, ad-hoc analytics module.
    """

    def format(self, record: logging.LogRecord) -> str:
        payload = {
            "ts": datetime.datetime.fromtimestamp(record.created, tz=datetime.timezone.utc).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
        }

        for key, value in record.__dict__.items():
            if key in _RESERVED_ATTRS:
                continue
            payload[key] = value

        if record.exc_info:
            payload["exc_info"] = self.formatException(record.exc_info)
        elif record.exc_text:
            payload["exc_info"] = record.exc_text

        return json.dumps(payload, default=str)


def log_event(logger: logging.Logger, event: str, **fields) -> None:
    """Emit one structured log line for a named event (link_received/link_resolved).

    `event` becomes both the log message and an explicit `event` field (readable
    in plain grep/jq alike). `fields` become sibling top-level JSON keys - never
    pass raw message text or full URLs here (privacy requirement).
    """
    logger.info(event, extra={"event": event, **fields})
