"""Progress logging for the server and its background sync.

`configure_logging` sends the `delivery_analysis` loggers to stdout, one line per event, so a hosted container's
console log (for example Azure App Service) shows what a refresh is doing. Every line passes through a filter that
replaces credential values with `***`. `LOG_LEVEL` (default INFO) sets the level; DEBUG adds per-batch detail.
The CLI does not call it, so command-line output stays as it was.
"""
from __future__ import annotations

import logging
import sys
from typing import Iterable, Mapping, Optional

from delivery_analysis.settings import redact, secret_values

ROOT = "delivery_analysis"
FORMAT = "%(asctime)s %(levelname)s %(name)s: %(message)s"
_MARK = "_delivery_analysis_handler"


class RedactFilter(logging.Filter):
    """Replaces credential values in the finished message (arguments included) with `***`."""

    def __init__(self, secrets: Iterable[str]) -> None:
        super().__init__()
        self._secrets = [s for s in secrets if s]

    def filter(self, record: logging.LogRecord) -> bool:
        message = record.getMessage()
        if record.exc_info and not record.exc_text:
            record.exc_text = logging.Formatter().formatException(record.exc_info)
        record.msg = redact(message, self._secrets)
        record.args = None
        if record.exc_text:
            record.exc_text = redact(record.exc_text, self._secrets)
        return True


def level_from(environ: Mapping[str, str]) -> int:
    name = (environ.get("LOG_LEVEL") or "INFO").strip().upper()
    level = logging.getLevelName(name)
    return level if isinstance(level, int) else logging.INFO


def configure_logging(environ: Mapping[str, str], stream: Optional[object] = None) -> logging.Logger:
    """Send `delivery_analysis.*` log lines to stdout (or `stream`). Calling it again replaces the handler."""
    logger = logging.getLogger(ROOT)
    for handler in list(logger.handlers):
        if getattr(handler, _MARK, False):
            logger.removeHandler(handler)
    handler = logging.StreamHandler(stream or sys.stdout)  # flushes after every line
    setattr(handler, _MARK, True)
    handler.setFormatter(logging.Formatter(FORMAT))
    handler.addFilter(RedactFilter(secret_values(environ)))
    logger.addHandler(handler)
    logger.setLevel(level_from(environ))
    logger.propagate = False  # uvicorn's own handlers must not print each line a second time
    return logger
