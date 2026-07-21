"""
Centralized logging configuration.

Every module gets its own logger with:

    import logging
    logger = logging.getLogger(__name__)

`setup_logging()` is called once, at application startup
(CLI or web), and configures the format and destinations
(console + file) used by every logger.
"""

import logging
from pathlib import Path

LOG_FORMAT = (
    "%(asctime)s | %(levelname)-8s | %(name)s | %(message)s"
)
DATE_FORMAT = "%Y-%m-%d %H:%M:%S"

LOG_FILE = Path(__file__).parent / "app.log"


def setup_logging(level=logging.INFO):
    """
    Configures logging for the whole application.

    Messages are sent both to the console and to the
    app.log file, using the same structured format
    (timestamp | level | module | message).
    """

    formatter = logging.Formatter(
        LOG_FORMAT,
        datefmt=DATE_FORMAT
    )

    console_handler = logging.StreamHandler()
    console_handler.setFormatter(formatter)

    file_handler = logging.FileHandler(
        LOG_FILE,
        encoding="utf-8"
    )
    file_handler.setFormatter(formatter)

    root_logger = logging.getLogger()
    root_logger.setLevel(level)

    # Avoid duplicate handlers if setup_logging()
    # is called more than once (e.g. tests, reload)
    root_logger.handlers.clear()

    root_logger.addHandler(console_handler)
    root_logger.addHandler(file_handler)

    # Third-party HTTP libraries are very noisy on INFO/DEBUG
    logging.getLogger("httpx").setLevel(logging.WARNING)
    logging.getLogger("httpcore").setLevel(logging.WARNING)
    logging.getLogger("openai").setLevel(logging.WARNING)
