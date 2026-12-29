import logging

from telegram import Update
from telegram.ext import ApplicationHandlerStop, ContextTypes, TypeHandler

logger = logging.getLogger(__name__)

DENIED = "Access denied."


def access_gate(allowed: frozenset[int]) -> TypeHandler:
    """A handler that runs before all others and stops unknown users."""

    async def check(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        user = update.effective_user
        if user is not None and user.id in allowed:
            return
        try:
            message, chat = update.effective_message, update.effective_chat
            if message and chat and chat.type == chat.PRIVATE:
                await message.reply_text(DENIED)
        except Exception as error:
            # Must not escape: the library would then run the normal handlers.
            logger.warning("Could not send the denial: %s", type(error).__name__)
        raise ApplicationHandlerStop

    return TypeHandler(Update, check)
