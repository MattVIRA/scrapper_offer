"""Log file of the collections, next to the database."""

import logging
from contextlib import contextmanager
from logging.handlers import RotatingFileHandler
from pathlib import Path

from offers.errors import OffersError

LOG_NAME = "offers.log"
# Parent of the loggers of all the project's modules.
ROOT_LOGGER = "offers"
LOG_FORMAT = "%(asctime)s %(levelname)s %(name)s : %(message)s"
MAX_LOG_BYTES = 1_000_000
OLD_LOGS_KEPT = 3


class LogError(OffersError):
    """The log file cannot be written."""


def log_path(db_path):
    """Return the path of the log file of this database."""
    return Path(db_path).parent / LOG_NAME


@contextmanager
def log_to_file(path):
    """Write the project's logs to path inside the with block."""
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        handler = RotatingFileHandler(
            path, maxBytes=MAX_LOG_BYTES, backupCount=OLD_LOGS_KEPT, encoding="utf-8"
        )
    except OSError as err:
        raise LogError(
            f"Impossible d'écrire le journal {path} : {err}. Vérifie les droits du dossier."
        ) from err
    handler.setFormatter(logging.Formatter(LOG_FORMAT))
    logger = logging.getLogger(ROOT_LOGGER)
    previous_level = logger.level
    logger.addHandler(handler)
    logger.setLevel(logging.INFO)
    try:
        yield
    finally:
        # The interface runs many collections in one process.
        logger.setLevel(previous_level)
        logger.removeHandler(handler)
        handler.close()
