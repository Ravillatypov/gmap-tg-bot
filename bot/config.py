"""Application settings loaded from environment / .env (spec §5.2).

RISK (high): this module is the single entry point for secrets from env
(TELEGRAM_BOT_TOKEN, GOOGLE_MAPS_API_KEY). Never log/print/repr a ``Settings``
instance as a whole - it contains the bot token. Log individual non-secret
fields (e.g. ``settings.log_level``) if needed, never the object itself.

``Settings`` is intentionally NOT instantiated at module import time - doing so
would make ``import bot.config`` fail without a ``.env`` file / env vars set
(e.g. during tests or tooling). Callers should use ``get_settings()`` or
construct ``Settings()`` inside ``main()``.
"""

from functools import lru_cache

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    telegram_bot_token: str = Field(alias="TELEGRAM_BOT_TOKEN")
    google_maps_api_key: str | None = Field(default=None, alias="GOOGLE_MAPS_API_KEY")
    log_level: str = Field(default="INFO", alias="LOG_LEVEL")
    http_timeout: float = Field(default=6, alias="HTTP_TIMEOUT")
    resolve_deadline: float = Field(default=8, alias="RESOLVE_DEADLINE")

    @field_validator("google_maps_api_key", mode="before")
    @classmethod
    def _empty_string_to_none(cls, value: str | None) -> str | None:
        """Normalize an empty GOOGLE_MAPS_API_KEY (e.g. unset in .env) to None."""
        if value == "":
            return None
        return value


@lru_cache
def get_settings() -> Settings:
    """Build (and cache) the process-wide Settings instance.

    Not called at import time - only from main() / other explicit call sites.
    """
    return Settings()
