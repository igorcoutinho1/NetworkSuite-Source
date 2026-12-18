import logging
from logging.handlers import RotatingFileHandler

from constants import LOGS_DIR


def setup_logger(name, log_file="app.log", level=logging.INFO):
    logger = logging.getLogger(name)
    logger.setLevel(level)
    if not logger.handlers:
        try:
            LOGS_DIR.mkdir(mode=0o700, parents=True, exist_ok=True)
            handler = RotatingFileHandler(
                LOGS_DIR / log_file, maxBytes=512_000, backupCount=2, encoding="utf-8"
            )
            handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(message)s"))
            logger.addHandler(handler)
        except OSError:
            logger.addHandler(logging.NullHandler())
    return logger
