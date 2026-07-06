"""Lambda-friendly logging setup."""

import logging
import sys


def configure_logger() -> logging.Logger:
    """Return the root logger configured for CloudWatch.

    Clears the default handler first so log lines are not duplicated, then emits
    single-line records to stdout, which CloudWatch captures verbatim.
    """
    logger = logging.getLogger()
    logger.handlers = []
    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(logging.Formatter("[%(levelname)s] %(message)s"))
    logger.addHandler(handler)
    logger.setLevel(logging.INFO)
    return logger
