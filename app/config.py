import os
from dataclasses import dataclass, field

from dotenv import load_dotenv


@dataclass(frozen=True)
class Settings:
    api_key: str = field(repr=False)
    telegram_token: str = field(repr=False)
    model: str
    allowed_user_ids: frozenset[int] = field(repr=False)
    ai_rate_limit: int
    ai_rate_window: int


def _is_positive_int(value: str) -> bool:
    return value.isascii() and value.isdigit() and int(value) > 0


def _user_ids(raw: str) -> frozenset[int]:
    parts = [part.strip() for part in raw.split(",") if part.strip()]
    # Fail closed: an empty or mistyped list must never mean "everyone".
    if not parts or not all(map(_is_positive_int, parts)):
        raise RuntimeError(
            "ALLOWED_USER_IDS must list numeric Telegram user IDs, "
            "separated by commas. Add it to .env"
        )
    return frozenset(map(int, parts))


def _positive_int(name: str, default: int) -> int:
    value = os.getenv(name, "").strip() or str(default)
    if not _is_positive_int(value):
        raise RuntimeError(f"{name} must be a whole number above zero")
    return int(value)


def load_settings() -> Settings:
    load_dotenv()

    api_key = os.getenv("OPENROUTER_API_KEY", "").strip()
    if not api_key:
        raise RuntimeError("OPENROUTER_API_KEY is missing. Add it to .env")

    model = os.getenv("OPENROUTER_MODEL", "").strip() or "openai/gpt-4o-mini"

    telegram_token = os.getenv("TELEGRAM_BOT_TOKEN", "").strip()
    if not telegram_token:
        raise RuntimeError("TELEGRAM_BOT_TOKEN is missing. Add it to .env")

    return Settings(
        api_key=api_key,
        model=model,
        telegram_token=telegram_token,
        allowed_user_ids=_user_ids(os.getenv("ALLOWED_USER_IDS", "")),
        ai_rate_limit=_positive_int("AI_RATE_LIMIT", 6),
        ai_rate_window=_positive_int("AI_RATE_WINDOW_SECONDS", 60),
    )
