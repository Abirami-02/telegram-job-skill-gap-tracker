import logging
import sqlite3
from pathlib import Path

from telegram import Update
from telegram.error import InvalidToken, TelegramError
from telegram.ext import (
    Application, CommandHandler, ContextTypes, MessageHandler, filters,
)

from app.bot import handlers
from app.bot.access import access_gate
from app.config import load_settings
from app.db.database import Database
from app.services.llm import create_client
from app.services.rate_limit import RateLimiter
from app.services.safe_log import HideSecrets, describe, location

logging.basicConfig(level=logging.INFO)
logging.getLogger("httpx").setLevel(logging.WARNING)
logger = logging.getLogger(__name__)


async def on_error(update: object, context: ContextTypes.DEFAULT_TYPE) -> None:
    error = context.error
    database = isinstance(error, sqlite3.Error)
    # SQLite messages describe the database, not the user's text.
    detail = f" ({error})" if database else ""
    logger.error(
        "Update failed: %s%s at %s", describe(error), detail, location(error)
    )
    if isinstance(update, Update) and update.effective_message:
        try:
            await update.effective_message.reply_text(
                "I couldn't access my local database. Please try again."
                if database else "Something went wrong. Please try again."
            )
        except TelegramError as send_error:
            logger.warning("Could not report the error: %s", describe(send_error))


def register_handlers(app: Application, allowed_user_ids: frozenset[int]) -> None:
    # Group -1 runs first, so strangers never reach any handler below.
    app.add_handler(access_gate(allowed_user_ids), group=-1)

    private = filters.ChatType.PRIVATE & filters.UpdateType.MESSAGE
    commands = {
        "start": handlers.start,
        "help": handlers.help_command,
        "new": handlers.new_job,
        "delete": handlers.delete_data,
        "resume": handlers.resume_command,
        "confirm": handlers.confirm,
        "done": handlers.done,
        "status": handlers.status,
        "profile": handlers.profile_command,
        "score": handlers.run_analysis,
        "cancel": handlers.cancel,
    }
    for name, function in commands.items():
        app.add_handler(CommandHandler(name, function, filters=private))

    app.add_handler(
        MessageHandler(private & filters.TEXT & ~filters.COMMAND, handlers.handle_text)
    )
    app.add_handler(
        MessageHandler(private & filters.Document.ALL, handlers.handle_document)
    )
    app.add_handler(
        MessageHandler(private & ~filters.TEXT & ~filters.COMMAND, handlers.handle_other)
    )
    app.add_error_handler(on_error)


def main() -> None:
    settings = load_settings()
    secrets = HideSecrets(settings.telegram_token, settings.api_key)
    for handler in logging.getLogger().handlers:
        handler.setFormatter(secrets)
    app = (
        Application.builder()
        .token(settings.telegram_token)
        .connect_timeout(20)
        .read_timeout(30)
        .get_updates_connect_timeout(20)
        .get_updates_read_timeout(30)
        .build()
    )
    app.bot_data["db"] = Database(Path(__file__).resolve().parent.parent / "bot.db")
    app.bot_data["llm"] = create_client(settings)
    app.bot_data["model"] = settings.model

    app.bot_data["limiter"] = RateLimiter(
        settings.ai_rate_limit, settings.ai_rate_window
    )
    register_handlers(app, settings.allowed_user_ids)

    try:
        app.run_polling(allowed_updates=[Update.MESSAGE], bootstrap_retries=5)
    except InvalidToken:
        # The library's own message contains the token, so don't print it.
        raise SystemExit("Telegram rejected TELEGRAM_BOT_TOKEN. Check .env") from None



if __name__ == "__main__":
    main()