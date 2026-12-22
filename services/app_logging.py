"""Rotating file logging and crash hooks for both console runs and windowless frozen executables.

  setup_logging()            -> configures rotating `logs/app.log` (and optional stderr warnings)
  redirect_missing_streams() -> routes `sys.stdout`/`sys.stderr` to loggers when frozen without a console
  install_exception_hooks()  -> logs unhandled exceptions on the main thread and worker threads
  open_log_folder()          -> opens the log directory in the OS file manager
"""
from __future__ import annotations

import logging
import os
import platform
import subprocess
import sys
import threading
from logging.handlers import RotatingFileHandler
from pathlib import Path
from typing import Optional

from model.database import get_data_dir
from services.app_info import APP_NAME, __version__

LOGGER_NAME = "financetracker"            # root application logger; all module loggers inherit from it
LOG_FILE_NAME = "app.log"
MAX_BYTES = 500_000                       # max bytes per log file before rotation
BACKUP_COUNT = 2                          # keeps app.log, app.log.1, app.log.2 (3 files total)
FORMAT = "%(asctime)s [%(levelname)s] %(name)s: %(message)s"

_file_handler: Optional[RotatingFileHandler] = None
_console_handler: Optional[logging.Handler] = None
_log_dir: Optional[Path] = None


# =====================================================================
#  Configuration
# =====================================================================
def get_log_dir() -> Path:
    """Return the active log directory (falls back to `<data_dir>/logs` before initialization)."""
    return _log_dir if _log_dir else get_data_dir() / "logs"


def setup_logging(log_dir: Optional[Path] = None, *, console: bool = True) -> Path:
    """Configure rotating file logging and return the `app.log` path.

    Idempotent: closes and detaches any previously installed handlers first.
    Raises `OSError` if the target directory is not writable.
    """
    global _file_handler, _console_handler, _log_dir
    shutdown_logging()

    folder = Path(log_dir) if log_dir else get_data_dir() / "logs"
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / LOG_FILE_NAME

    formatter = logging.Formatter(FORMAT)
    file_handler = RotatingFileHandler(path, maxBytes=MAX_BYTES, backupCount=BACKUP_COUNT,
                                       encoding="utf-8")
    file_handler.setFormatter(formatter)

    logger = logging.getLogger(LOGGER_NAME)
    logger.setLevel(logging.INFO)
    logger.addHandler(file_handler)
    _file_handler, _log_dir = file_handler, folder

    if console and sys.stderr is not None:        # frozen GUI builds have sys.stderr=None -> file only
        console_handler = logging.StreamHandler(sys.stderr)
        console_handler.setLevel(logging.WARNING)
        console_handler.setFormatter(formatter)
        logger.addHandler(console_handler)
        _console_handler = console_handler
    return path


def shutdown_logging() -> None:
    """Detach and close active handlers (releases file locks on Windows during test teardown)."""
    global _file_handler, _console_handler, _log_dir
    logger = logging.getLogger(LOGGER_NAME)
    for handler in (_file_handler, _console_handler):
        if handler is not None:
            logger.removeHandler(handler)
            handler.close()
    _file_handler = _console_handler = _log_dir = None


def log_startup_info() -> None:
    """Write a startup banner with app version, Python, OS, and data-directory details."""
    log = logging.getLogger(LOGGER_NAME)
    log.info("=" * 60)
    log.info("Starting %s %s · Python %s · %s",
             APP_NAME, __version__, platform.python_version(), platform.platform())
    log.info("Data directory: %s%s", get_log_dir().parent,
             " · .exe" if getattr(sys, "frozen", False) else "")


# =====================================================================
#  Stream redirection & unhandled exception hooks
# =====================================================================
class _StreamToLogger:
    """File-like stream adapter that buffers writes and forwards complete lines to a logger."""

    def __init__(self, logger: logging.Logger, level: int):
        self._logger, self._level, self._buffer = logger, level, ""

    def write(self, text: str) -> int:
        if not text:
            return 0
        self._buffer += text
        while "\n" in self._buffer:
            line, self._buffer = self._buffer.split("\n", 1)
            if line.strip():
                self._logger.log(self._level, line.rstrip())
        return len(text)

    def flush(self) -> None:
        pass

    def isatty(self) -> bool:
        return False


def redirect_missing_streams() -> None:
    """Replace missing `sys.stdout`/`sys.stderr` (None in windowless PyInstaller builds) with
    logger-backed streams so stray prints and library warnings are preserved."""
    if sys.stdout is None:
        sys.stdout = _StreamToLogger(logging.getLogger(f"{LOGGER_NAME}.stdout"), logging.INFO)
    if sys.stderr is None:
        sys.stderr = _StreamToLogger(logging.getLogger(f"{LOGGER_NAME}.stderr"), logging.ERROR)


def install_exception_hooks() -> None:
    """Log unhandled exceptions with full tracebacks on both the main thread and background threads."""
    log = logging.getLogger(LOGGER_NAME)

    def _excepthook(exc_type, exc, tb) -> None:
        if issubclass(exc_type, KeyboardInterrupt):
            sys.__excepthook__(exc_type, exc, tb)
            return
        log.critical("Unhandled exception", exc_info=(exc_type, exc, tb))

    def _thread_hook(args) -> None:
        if args.exc_type is SystemExit:
            return
        name = args.thread.name if args.thread else "?"
        log.error("Unhandled exception in thread '%s'", name,
                  exc_info=(args.exc_type, args.exc_value, args.exc_traceback))

    sys.excepthook = _excepthook
    threading.excepthook = _thread_hook


# =====================================================================
#  Log folder launcher
# =====================================================================
def _launch_folder(folder: Path) -> None:
    """Open `folder` in the platform's native file manager."""
    if sys.platform.startswith("win"):
        os.startfile(str(folder))                       # type: ignore[attr-defined]
    elif sys.platform == "darwin":
        subprocess.Popen(["open", str(folder)])
    else:
        subprocess.Popen(["xdg-open", str(folder)])


def open_folder(folder: Path | str) -> bool:
    """Open `folder` in the OS file manager (creating it if needed); return False on failure."""
    target = Path(folder)
    try:
        target.mkdir(parents=True, exist_ok=True)
        _launch_folder(target)
        return True
    except OSError as e:
        logging.getLogger(LOGGER_NAME).warning("Failed to open folder %s: %s", target, e)
        return False


def open_log_folder() -> bool:
    """Open the log directory in the OS file manager; return False and log a warning on failure."""
    return open_folder(get_log_dir())