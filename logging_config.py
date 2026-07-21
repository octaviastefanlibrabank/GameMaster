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
import re
from pathlib import Path

LOG_FORMAT = (
    "%(asctime)s | %(levelname)-8s | %(name)s | %(message)s"
)
DATE_FORMAT = "%Y-%m-%d %H:%M:%S"

LOG_FILE = Path(__file__).parent / "app.log"

# ANSI colors used only for the console handler. Errors and
# warnings stand out in red/yellow, everything else (INFO,
# DEBUG) is green, so a normal run reads as "green = fine".
_RESET = "\033[0m"
_GREEN = "\033[32m"
_LEVEL_COLORS = {
    logging.DEBUG: _GREEN,
    logging.INFO: _GREEN,
    logging.WARNING: "\033[33m",   # yellow
    logging.ERROR: "\033[31m",     # red
    logging.CRITICAL: "\033[31m",  # red
}

# HTTP request logs (e.g. "GET /path HTTP/1.1" 200 -) also
# get their method colored green, so GET/POST stand out the
# same way the INFO label does.
_METHOD_RE = re.compile(r"\b(GET|POST)\b")


class ColoredFormatter(logging.Formatter):
    """
    Colors the level label (e.g. "INFO", "ERROR") and, within
    the message, the GET/POST HTTP methods, leaving the
    timestamp and logger name in the default terminal color.

    Builds the line manually instead of mutating the shared
    LogRecord, since the same record is also passed to the
    plain file handler.
    """

    def format(self, record):
        color = _LEVEL_COLORS.get(record.levelno, "")

        asctime = self.formatTime(record, self.datefmt)
        levelname = record.levelname.ljust(8)
        message = record.getMessage()

        if record.exc_info:
            if not record.exc_text:
                record.exc_text = self.formatException(
                    record.exc_info
                )

        if record.exc_text:
            message = f"{message}\n{record.exc_text}"

        if record.stack_info:
            message = (
                f"{message}\n"
                f"{self.formatStack(record.stack_info)}"
            )

        if color:
            levelname = f"{color}{levelname}{_RESET}"

        message = _METHOD_RE.sub(
            rf"{_GREEN}\1{_RESET}",
            message
        )

        return (
            f"{asctime} | {levelname} | "
            f"{record.name} | {message}"
        )


def _enable_ansi_on_windows():
    """
    Enables ANSI escape sequence processing on Windows
    consoles that don't support it by default.
    """

    import os

    if os.name != "nt":
        return

    try:
        import ctypes

        kernel32 = ctypes.windll.kernel32
        handle = kernel32.GetStdHandle(-11)  # STD_OUTPUT_HANDLE

        mode = ctypes.c_uint32()

        if not kernel32.GetConsoleMode(
            handle,
            ctypes.byref(mode)
        ):
            return

        ENABLE_VIRTUAL_TERMINAL_PROCESSING = 0x0004

        kernel32.SetConsoleMode(
            handle,
            mode.value | ENABLE_VIRTUAL_TERMINAL_PROCESSING
        )

    except Exception:
        # Best effort only; if it fails, colors may not
        # render but logging still works.
        pass


def setup_logging(level=logging.INFO):
    """
    Configures logging for the whole application.

    Messages are sent both to the console and to the
    app.log file, using the same structured format
    (timestamp | level | module | message). The console
    output is colored (green for info, red for errors);
    the file output stays plain text.
    """

    _enable_ansi_on_windows()

    formatter = logging.Formatter(
        LOG_FORMAT,
        datefmt=DATE_FORMAT
    )

    console_formatter = ColoredFormatter(
        LOG_FORMAT,
        datefmt=DATE_FORMAT
    )

    console_handler = logging.StreamHandler()
    console_handler.setFormatter(console_formatter)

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
