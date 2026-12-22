"""Application entry point: initializes logging, shows the lightweight Tk splash screen,
preloads heavy dependencies and opens the database on a background thread, and launches
the main CustomTkinter window.

Startup sequence:
  1. File logging & stream/exception hooks (captures early startup failures).
  2. Windows process tweaks (per-monitor DPI awareness and taskbar AppUserModelID).
  3. Lightweight Tkinter splash screen (peeks theme/language read-only from SQLite).
  4. Background boot thread: imports CustomTkinter/views, runs DB migrations & due recurring rules,
     and preloads Matplotlib backends.
  5. Main thread pumps the splash animation until the boot thread completes.
  6. Splash fades out and destroys its Tk root before the CustomTkinter root window is created.

Heavy imports (CustomTkinter, controllers, views, Matplotlib) are deferred into `_Boot._run`
so the splash screen appears immediately.
"""
import logging
import os
import sys
import threading
from typing import Callable, Optional

from services import app_logging, currency, i18n
from services.i18n import t
from services.splash import SplashScreen

log = logging.getLogger("financetracker.main")


def _init_logging() -> Optional[str]:
    """Initialize rotating file logging and global exception hooks.

    Returns the `app.log` path, or None if the log directory is not writable
    (allowing the application to start normally without file logging).
    """
    try:
        path = app_logging.setup_logging()
    except OSError as e:
        print(f"[logging] Could not create log file: {e}")
        return None
    app_logging.redirect_missing_streams()
    app_logging.install_exception_hooks()
    app_logging.log_startup_info()
    return str(path)


APP_USER_MODEL_ID = "FinanceTracker.App.1"


def _configure_windows_process() -> None:
    """Configure Windows DPI awareness and taskbar AppUserModelID before any Tk window is created.

    Setting Per-Monitor DPI Awareness (level 2) upfront ensures the plain-Tk splash screen renders
    sharply without conflicting with CustomTkinter's own DPI initialization. Setting an explicit
    AppUserModelID (matching the Inno Setup shortcut AppUserModelID) ensures Windows groups the
    pinned shortcut and active window under a single Finance Tracker taskbar icon.
    """
    if sys.platform != "win32":
        return
    try:
        import ctypes
        for call in (lambda: ctypes.windll.shcore.SetProcessDpiAwareness(2),
                     lambda: ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(
                         APP_USER_MODEL_ID)):
            try:
                call()
            except Exception:
                log.debug("Windows process configuration failed", exc_info=True)
    except Exception:
        log.debug("Failed to load ctypes", exc_info=True)


def _open_splash() -> Optional[SplashScreen]:
    """Best-effort splash creation after peeking stored language/theme; returns None on failure."""
    mode = "dark"
    try:
        from model.database import get_data_dir

        db_file = get_data_dir() / "finance.db"
        i18n.set_language(i18n.peek_language(db_file))
        mode = i18n.peek_theme(db_file)
    except Exception:
        log.debug("Startup prefs peek failed before splash; using defaults", exc_info=True)
    try:
        return SplashScreen(mode=mode)
    except Exception:
        log.exception("Splash screen failed to open; continuing without it")
        return None


class _Boot:
    """Background loader that imports heavy UI/chart modules and initializes SQLite off the main thread.

    Thread-safety invariant: this thread never creates or touches Tk widgets—only module imports
    and short-lived per-operation SQLite connections.
    """

    def __init__(self, status: Callable[[str], None]):
        self._status = status
        self.theme = None
        self.theme_mode = "dark"
        self.i18n = None
        self.language = "en"
        self.currency = None
        self.currency_code = currency.DEFAULT_CURRENCY
        self.window_cls = None
        self.app = None
        self.error: Optional[BaseException] = None
        self.done = False
        self._thread = threading.Thread(target=self._run, name="boot", daemon=True)

    def start(self) -> None:
        self._thread.start()

    def join(self) -> None:
        self._thread.join()

    @staticmethod
    def _preload_charts() -> None:
        """Import Matplotlib's TkAgg backend while the splash is visible so opening Statistics later
        does not stall the UI thread (~0.5-0.8s). Failures are non-fatal until charts are opened."""
        try:
            import matplotlib.backends.backend_tkagg  # noqa: F401
            import matplotlib.figure                  # noqa: F401
        except Exception:
            log.warning("Matplotlib preload failed", exc_info=True)

    def _run(self) -> None:
        try:
            self._status(t("splash.loading_libs"))
            from view import theme
            self._status(t("splash.loading_views"))
            from view.main_window import MainWindow
            self._status(t("splash.opening_db"))
            from controller.app_controller import AppController
            self.app = AppController()                        # initializes DB schema and migrations
            generated = self.app.recurring.generate_due()
            if generated.ok and generated.data:
                log.info("Generated %s recurring transaction(s)", generated.data)
            prefs = self.app.settings.get_preferences()
            self.language = i18n.set_language(prefs.get("language"))
            self.currency_code = currency.set_currency(prefs.get("currency"))
            self.theme_mode = prefs["theme"]
            self.i18n, self.currency, self.theme, self.window_cls = i18n, currency, theme, MainWindow
            self._status(t("splash.loading_charts"))
            self._preload_charts()
        except BaseException as e:                            # captured and re-raised on the main thread
            self.error = e
        finally:
            self.done = True


def _show_fatal(summary: str, log_path: Optional[str]) -> None:
    """Display a startup error dialog using plain Tkinter before the CustomTkinter root exists."""
    text = t("splash.fatal_body") + "\n\n" + summary
    if log_path:
        text += "\n\n" + t("splash.fatal_log_details", path=log_path)
    try:
        import tkinter as tk
        from tkinter import messagebox

        root = tk.Tk()
        root.withdraw()
        messagebox.showerror(t("splash.fatal_title"), text, parent=root)
        root.destroy()
    except Exception:
        log.exception("Failed to display startup error dialog")


def main() -> None:
    """Run the full application lifecycle from splash startup to main event loop."""
    log_path = _init_logging()
    if os.environ.get("FT_SKIP_WIN_TWEAKS") != "1":            # diagnostic override: FT_SKIP_WIN_TWEAKS=1
        _configure_windows_process()
    splash = _open_splash()
    boot = _Boot(splash.set_status if splash else (lambda text: None))
    try:
        boot.start()
        if splash is not None:
            splash.run_until(lambda: boot.done)               # animate splash while boot thread loads
        boot.join()
        if boot.error is not None:
            raise boot.error
        if splash is not None:
            splash.set_status(t("splash.opening_window"))
            splash.pump()
            splash.close()                                    # fade out and destroy Tk root before CTk()
            splash = None
        import customtkinter as ctk

        boot.i18n.set_language(boot.language)
        boot.currency.set_currency(boot.currency_code)
        boot.theme.apply(boot.theme_mode)                      # must be applied before creating CTk root
        # Optional HiDPI scaling override (e.g. on Linux: FT_UI_SCALE=1.25 python main.py)
        scale = os.environ.get("FT_UI_SCALE")
        if scale:
            ctk.set_widget_scaling(float(scale))
            ctk.set_window_scaling(float(scale))
        boot.window_cls(boot.app).mainloop()
    except Exception as exc:
        # Runtime UI callbacks are guarded inside MainWindow; only fatal startup errors reach here.
        log.critical("Application terminated due to fatal error", exc_info=True)
        if splash is not None:
            splash.destroy()
        _show_fatal(f"{type(exc).__name__}: {exc}", log_path)
        sys.exit(1)
    log.info("Normal shutdown")


if __name__ == "__main__":
    main()
