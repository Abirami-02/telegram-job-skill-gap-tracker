"""Keep secrets and user data out of the logs."""
import logging
import traceback
from pathlib import Path


class HideSecrets(logging.Formatter):
    """Mask secrets in finished log lines, including library tracebacks."""

    def __init__(self, *secrets: str):
        super().__init__(logging.BASIC_FORMAT)
        # A very short value would mask ordinary letters all over the log.
        self.secrets = [secret for secret in secrets if len(secret) >= 8]

    def format(self, record: logging.LogRecord) -> str:
        text = super().format(record)
        for secret in self.secrets:
            text = text.replace(secret, "[SECRET]")
        return text


def describe(error: BaseException) -> str:
    """Name an error without its message, which may quote user data."""
    status = getattr(error, "status_code", None)
    name = type(error).__name__
    return f"{name} status={status}" if status else name


def location(error: BaseException) -> str:
    return " > ".join(
        f"{Path(frame.filename).name}:{frame.lineno} {frame.name}"
        for frame in traceback.extract_tb(error.__traceback__)
    )
