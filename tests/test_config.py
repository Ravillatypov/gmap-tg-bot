"""Tests for bot.config.Settings (task_002).

NOTE (RISK high — secrets): tests must never log/print the token value.
Assertions compare against a fixed placeholder string only; no ``repr(settings)``
or ``print(settings)`` anywhere in this file.

Imports of ``bot.config`` are done lazily inside each test function (not at module
level) so that, while ``bot/config.py`` does not exist yet, pytest reports a clear
per-test failure (ModuleNotFoundError) instead of a single collection error that
would hide all other tests in this file.
"""

import os
import subprocess
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
PLACEHOLDER_TOKEN = "test-token-placeholder"  # nosec - not a real secret


def test_settings_with_valid_token_sets_expected_defaults(monkeypatch):
    """Happy path: token provided via env -> fields populated, defaults applied."""
    monkeypatch.delenv("GOOGLE_MAPS_API_KEY", raising=False)
    monkeypatch.delenv("LOG_LEVEL", raising=False)
    monkeypatch.delenv("HTTP_TIMEOUT", raising=False)
    monkeypatch.delenv("RESOLVE_DEADLINE", raising=False)
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", PLACEHOLDER_TOKEN)

    from bot.config import Settings

    settings = Settings(_env_file=None)

    assert settings.telegram_bot_token == PLACEHOLDER_TOKEN
    assert settings.google_maps_api_key is None
    assert settings.log_level == "INFO"
    assert settings.http_timeout == 6


def test_settings_without_token_raises_validation_error(monkeypatch):
    """Error path: missing TELEGRAM_BOT_TOKEN must fail fast with ValidationError."""
    monkeypatch.delenv("TELEGRAM_BOT_TOKEN", raising=False)

    from pydantic import ValidationError

    from bot.config import Settings

    with pytest.raises(ValidationError):
        Settings(_env_file=None)


def test_settings_env_overrides_log_level_and_http_timeout(monkeypatch):
    """LOG_LEVEL and HTTP_TIMEOUT are overridable via env and HTTP_TIMEOUT parses to float."""
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", PLACEHOLDER_TOKEN)
    monkeypatch.setenv("LOG_LEVEL", "DEBUG")
    monkeypatch.setenv("HTTP_TIMEOUT", "12.5")

    from bot.config import Settings

    settings = Settings(_env_file=None)

    assert settings.log_level == "DEBUG"
    assert settings.http_timeout == 12.5
    assert isinstance(settings.http_timeout, float)


def test_settings_empty_google_maps_api_key_becomes_none(monkeypatch):
    """Edge case (task_002 contract): empty GOOGLE_MAPS_API_KEY normalizes to None."""
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", PLACEHOLDER_TOKEN)
    monkeypatch.setenv("GOOGLE_MAPS_API_KEY", "")

    from bot.config import Settings

    settings = Settings(_env_file=None)

    assert settings.google_maps_api_key is None


def test_import_bot_config_without_env_file_does_not_raise():
    """``import bot.config`` must be safe without a .env file and without any secrets in env.

    Runs in a subprocess with a clean environment (no TELEGRAM_BOT_TOKEN / GOOGLE_MAPS_API_KEY,
    no .env in cwd) so this check is independent of other tests' monkeypatched env vars and of
    module import caching. A module-level ``Settings()`` instantiation would make this fail with
    a non-zero exit code (ValidationError), which is exactly what this test guards against.
    """
    env = os.environ.copy()
    env.pop("TELEGRAM_BOT_TOKEN", None)
    env.pop("GOOGLE_MAPS_API_KEY", None)
    env.pop("LOG_LEVEL", None)
    env.pop("HTTP_TIMEOUT", None)

    result = subprocess.run(
        [sys.executable, "-c", "import bot.config"],
        cwd=REPO_ROOT,
        env=env,
        capture_output=True,
        text=True,
        timeout=30,
    )

    assert result.returncode == 0, result.stderr


def test_settings_resolve_deadline_defaults_to_eight_seconds(monkeypatch):
    """GTG-011: RESOLVE_DEADLINE unset -> overall resolve deadline is 8 seconds."""
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", PLACEHOLDER_TOKEN)
    monkeypatch.delenv("RESOLVE_DEADLINE", raising=False)

    from bot.config import Settings

    settings = Settings(_env_file=None)

    assert settings.resolve_deadline == 8.0
    assert isinstance(settings.resolve_deadline, float)


def test_settings_env_overrides_resolve_deadline(monkeypatch):
    """GTG-011: RESOLVE_DEADLINE env var is read and parsed to a float."""
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", PLACEHOLDER_TOKEN)
    monkeypatch.setenv("RESOLVE_DEADLINE", "2.5")

    from bot.config import Settings

    settings = Settings(_env_file=None)

    assert settings.resolve_deadline == 2.5
    assert isinstance(settings.resolve_deadline, float)
