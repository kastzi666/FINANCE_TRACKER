"""Application entry point: initializes logging, enforces single-instance lock, checks database
integrity (with plain-Tk recovery if corrupted), shows the lightweight Tk splash screen, preloads
heavy dependencies on a background thread, and launches the main CustomTkinter window.

Startup sequence:
  1. File logging & stream/exception hooks (captures early startup failures).
  2. Windows process tweaks (per-monitor DPI awareness and taskbar AppUserModelID).
  3. OS-level single-instance lock (`app.lock`, disabled with `FT_ALLOW_MULTI=1`).
  4. Lightweight Tkinter splash screen (peeks theme/language read-only from SQLite).
  5. Background boot thread: checks `finance.db` integrity before opening `AppController`,
     runs startup auto-backup (when due >24 h and user data exists) & due recurring rules,
     and preloads Matplotlib backends.
  6. If the database is corrupted, the main thread closes the splash and presents a plain-Tk
     recovery dialog (up to 3 attempts) before retrying boot.
  7. Splash fades out and destroys its Tk root before the CustomTkinter root window is created.

Heavy imports (CustomTkinter, controllers, views, Matplotlib) are deferred into `_Boot._run`
so the splash screen appears immediately.
"""
import logging
import os
import sqlite3
import sys
import threading
from pathlib import Path
from typing import Callable, Mapping, Optional

from services import app_logging, currency, i18n
from services.i18n import t
from services.single_instance import SingleInstanceLock, should_enforce_single_instance
from services.splash import SplashScreen, splash_palette
from services.startup_check import (
    STATUS_CORRUPT,
    STATUS_MISSING,
    STATUS_OK,
    check_database_file,
    list_backup_candidates,
    quarantine_database,
    restore_from_backup,
)

log = logging.getLogger("financetracker.main")

MAX_RECOVERY_ATTEMPTS = 3


def decide_startup_action(status: str) -> str:
    """Map a `check_database_file` status to `'proceed'`, `'recover'`, or `'fatal'`."""
    if status in (STATUS_MISSING, STATUS_OK):
        return "proceed"
    if status == STATUS_CORRUPT:
        return "recover"
    return "fatal"


def should_check_single_instance(env: Optional[Mapping[str, str]] = None) -> bool:
    """Gate helper returning False when `FT_ALLOW_MULTI=1` disables the single-instance lock."""
    return should_enforce_single_instance(env)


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


def _peek_startup_prefs(db_file: Path, *, first_run: bool = False) -> tuple[str, str]:
    """Best-effort read-only peek of language and theme from `db_file`; returns `(mode, lang)`.

    On first run (when `db_file` does not exist yet), detects the OS locale language instead of
    reading from SQLite so the splash screen matches the user's system language immediately.
    """
    mode = "dark"
    lang = i18n.DEFAULT_LANGUAGE
    try:
        lang = i18n.detect_os_language() if first_run else i18n.peek_language(db_file)
        i18n.set_language(lang)
        mode = i18n.peek_theme(db_file)
    except Exception:
        log.debug("Startup prefs peek failed; using defaults", exc_info=True)
    return mode, lang


def apply_first_run_language(app, *, first_run: bool, detected_lang: Optional[str] = None) -> Optional[str]:
    """Persist the OS-detected language into `app_settings` only when the DB did not exist before boot."""
    if not first_run:
        return None
    lang = detected_lang if detected_lang in i18n.LANGUAGES else i18n.detect_os_language()
    app.db.set_settings({"language": lang})
    return lang


def _open_splash(db_file: Path, *, first_run: bool = False) -> tuple[Optional[SplashScreen], str, str]:
    """Best-effort splash creation after peeking stored language/theme; returns `(splash, mode, lang)`."""
    mode, lang = _peek_startup_prefs(db_file, first_run=first_run)
    try:
        return SplashScreen(mode=mode), mode, lang
    except Exception:
        log.exception("Splash screen failed to open; continuing without it")
        return None, mode, lang


class _Boot:
    """Background loader that checks DB integrity, imports heavy UI/chart modules, and opens SQLite.

    Thread-safety invariant: this thread never creates or touches Tk widgets—only module imports
    and short-lived per-operation SQLite connections.
    """

    def __init__(
        self,
        status: Callable[[str], None],
        db_path: Optional[Path] = None,
        *,
        first_run: bool = False,
        first_run_lang: Optional[str] = None,
    ):
        self._status = status
        self._db_path = db_path
        self._first_run = first_run
        self._first_run_lang = first_run_lang
        self.theme = None
        self.theme_mode = "dark"
        self.i18n = None
        self.language = "en"
        self.currency = None
        self.currency_code = currency.DEFAULT_CURRENCY
        self.window_cls = None
        self.app = None
        self.generated_recurring: int = 0
        self.needs_recovery: bool = False
        self.corrupt_detail: str = ""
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
            from model.database import get_data_dir

            db_file = self._db_path if self._db_path is not None else get_data_dir() / "finance.db"
            check = check_database_file(db_file)
            action = decide_startup_action(check.status)
            if action == "recover":
                log.warning("Database integrity check reported corruption: %s", check.detail)
                self.needs_recovery = True
                self.corrupt_detail = check.detail
                return
            if action == "fatal":
                raise RuntimeError(check.detail or "Database file is unreadable")

            from controller.app_controller import AppController
            self.app = AppController(self._db_path)          # initializes DB schema and migrations
            apply_first_run_language(
                self.app, first_run=self._first_run, detected_lang=self._first_run_lang
            )

            startup_backup = self.app.auto_backup_on_start()
            if startup_backup.ok and startup_backup.data:
                log.info("Startup automatic backup created: %s", startup_backup.data)
            elif not startup_backup.ok:
                log.warning("Startup automatic backup failed: %s", startup_backup.message)

            generated = self.app.recurring.generate_due()
            if generated.ok and generated.data:
                self.generated_recurring = int(generated.data)
                log.info("Generated %s recurring transaction(s)", self.generated_recurring)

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


def _show_already_running() -> None:
    """Display a localized plain-Tk notice when another Finance Tracker instance holds the lock."""
    try:
        import tkinter as tk
        from tkinter import messagebox

        root = tk.Tk()
        root.withdraw()
        messagebox.showinfo(
            t("startup.already_running_title"),
            t("startup.already_running_body"),
            parent=root,
        )
        root.destroy()
    except Exception:
        log.exception("Failed to display already-running dialog")


def _show_recovery_dialog(data_dir: Path, db_path: Path, detail: str, mode: str) -> bool:
    """Present a plain-Tk recovery dialog before CustomTkinter starts.

    Offers restoring a verified backup from the default folder, picking a backup file from disk,
    starting with a new empty database (quarantining the corrupt file), or quitting.
    Returns True if recovery succeeded and boot should retry, or False if the user chose Quit.
    """
    import tkinter as tk
    from tkinter import filedialog, messagebox

    palette = splash_palette(mode)
    candidates = [c for c in list_backup_candidates(data_dir, db_stem=db_path.stem) if c["valid"]]
    recovered = False

    root = tk.Tk()
    root.title(t("startup.recovery_title"))
    root.configure(bg=palette["BG"])
    root.resizable(False, False)

    container = tk.Frame(root, bg=palette["BG"], padx=22, pady=18)
    container.pack(fill="both", expand=True)

    tk.Label(
        container,
        text=t("startup.recovery_heading"),
        bg=palette["BG"],
        fg=palette["TEXT"],
        font=("Segoe UI", 14, "bold"),
        anchor="w",
        justify="left",
    ).pack(fill="x", pady=(0, 8))

    tk.Label(
        container,
        text=t("startup.recovery_body"),
        bg=palette["BG"],
        fg=palette["MUTED"],
        font=("Segoe UI", 10),
        anchor="w",
        justify="left",
        wraplength=520,
    ).pack(fill="x", pady=(0, 6))

    if detail:
        tk.Label(
            container,
            text=t("startup.recovery_detail", detail=detail),
            bg=palette["BG"],
            fg=palette["MUTED"],
            font=("Segoe UI", 9),
            anchor="w",
            justify="left",
            wraplength=520,
        ).pack(fill="x", pady=(0, 10))

    tk.Label(
        container,
        text=t("startup.recovery_backups_label"),
        bg=palette["BG"],
        fg=palette["TEXT"],
        font=("Segoe UI", 10, "bold"),
        anchor="w",
    ).pack(fill="x", pady=(4, 4))

    listbox: Optional[tk.Listbox] = None
    if candidates:
        listbox = tk.Listbox(
            container,
            width=64,
            height=min(6, max(3, len(candidates))),
            bg=palette["TRACK"],
            fg=palette["TEXT"],
            selectbackground=palette["ACCENT"],
            selectforeground="#ffffff",
            highlightthickness=1,
            highlightbackground=palette["BORDER"],
            bd=0,
            exportselection=False,
        )
        for cand in candidates:
            date_txt = cand["modified"].strftime("%d/%m/%Y %H:%M")
            size_kb = max(1, round(cand["size"] / 1024))
            listbox.insert("end", f"{date_txt}  ·  {cand['name']}  ({size_kb} KB)")
        listbox.selection_set(0)
        listbox.pack(fill="x", pady=(0, 12))
    else:
        tk.Label(
            container,
            text=t("startup.recovery_no_backups"),
            bg=palette["TRACK"],
            fg=palette["MUTED"],
            font=("Segoe UI", 10),
            padx=12,
            pady=10,
            anchor="w",
            justify="left",
            wraplength=500,
        ).pack(fill="x", pady=(0, 12))

    def _do_restore_selected() -> None:
        nonlocal recovered
        if listbox is None or not listbox.curselection():
            messagebox.showwarning(
                t("startup.recovery_title"),
                t("startup.recovery_select_backup"),
                parent=root,
            )
            return
        chosen = candidates[listbox.curselection()[0]]["path"]
        try:
            restore_from_backup(data_dir, chosen, db_name=db_path.name)
        except (OSError, sqlite3.Error, ValueError) as exc:
            messagebox.showerror(t("startup.recovery_error_title"), str(exc), parent=root)
            return
        recovered = True
        root.destroy()

    def _do_browse() -> None:
        nonlocal recovered
        chosen = filedialog.askopenfilename(
            parent=root,
            title=t("startup.recovery_choose_title"),
            filetypes=[
                (t("startup.recovery_filetype_db"), "*.db"),
                (t("csv_dlg.filetype_all"), "*.*"),
            ],
        )
        if not chosen:
            return
        try:
            restore_from_backup(data_dir, Path(chosen), db_name=db_path.name)
        except (OSError, sqlite3.Error, ValueError) as exc:
            messagebox.showerror(t("startup.recovery_error_title"), str(exc), parent=root)
            return
        recovered = True
        root.destroy()

    def _do_fresh() -> None:
        nonlocal recovered
        if not messagebox.askyesno(
            t("startup.recovery_title"),
            t("startup.recovery_fresh_confirm"),
            parent=root,
        ):
            return
        try:
            if db_path.exists():
                quarantine_database(db_path)
        except OSError as exc:
            messagebox.showerror(t("startup.recovery_error_title"), str(exc), parent=root)
            return
        recovered = True
        root.destroy()

    def _do_quit() -> None:
        root.destroy()

    btn_row1 = tk.Frame(container, bg=palette["BG"])
    btn_row1.pack(fill="x", pady=(2, 6))
    restore_btn = tk.Button(
        btn_row1,
        text=t("startup.recovery_restore_btn"),
        command=_do_restore_selected,
        bg=palette["ACCENT"],
        fg="#ffffff",
        activebackground=palette["ACCENT"],
        activeforeground="#ffffff",
        relief="flat",
        padx=14,
        pady=7,
        state=("normal" if candidates else "disabled"),
    )
    restore_btn.pack(side="left", padx=(0, 8))
    tk.Button(
        btn_row1,
        text=t("startup.recovery_browse_btn"),
        command=_do_browse,
        bg=palette["TRACK"],
        fg=palette["TEXT"],
        relief="flat",
        padx=14,
        pady=7,
    ).pack(side="left")

    btn_row2 = tk.Frame(container, bg=palette["BG"])
    btn_row2.pack(fill="x")
    tk.Button(
        btn_row2,
        text=t("startup.recovery_fresh_btn"),
        command=_do_fresh,
        bg=palette["TRACK"],
        fg=palette["TEXT"],
        relief="flat",
        padx=14,
        pady=7,
    ).pack(side="left", padx=(0, 8))
    tk.Button(
        btn_row2,
        text=t("startup.recovery_quit_btn"),
        command=_do_quit,
        bg=palette["TRACK"],
        fg=palette["TEXT"],
        relief="flat",
        padx=14,
        pady=7,
    ).pack(side="right")

    root.protocol("WM_DELETE_WINDOW", _do_quit)
    root.update_idletasks()
    w, h = root.winfo_reqwidth(), root.winfo_reqheight()
    x = max(0, (root.winfo_screenwidth() - w) // 2)
    y = max(0, (root.winfo_screenheight() - h) // 2 - 20)
    root.geometry(f"{w}x{h}+{x}+{y}")
    root.mainloop()
    return recovered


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
    """Run the full application lifecycle from single-instance check and splash to main event loop."""
    log_path = _init_logging()
    if os.environ.get("FT_SKIP_WIN_TWEAKS") != "1":            # diagnostic override: FT_SKIP_WIN_TWEAKS=1
        _configure_windows_process()

    from model.database import get_data_dir
    data_dir = get_data_dir()
    db_file = data_dir / "finance.db"

    lock: Optional[SingleInstanceLock] = None
    if should_check_single_instance():
        lock = SingleInstanceLock(data_dir / "app.lock")
        if not lock.acquire():
            _peek_startup_prefs(db_file)
            log.info("Another Finance Tracker instance is already running; exiting")
            _show_already_running()
            sys.exit(0)

    splash: Optional[SplashScreen] = None
    try:
        recovery_attempts = 0
        boot: Optional[_Boot] = None
        while True:
            first_run = not db_file.exists()
            splash, mode, detected_lang = _open_splash(db_file, first_run=first_run)
            boot = _Boot(
                splash.set_status if splash else (lambda text: None),
                db_path=db_file,
                first_run=first_run,
                first_run_lang=detected_lang if first_run else None,
            )
            boot.start()
            if splash is not None:
                splash.run_until(lambda: boot.done)           # animate splash while boot thread loads
            boot.join()
            if boot.error is not None:
                raise boot.error
            if boot.needs_recovery:
                if splash is not None:
                    splash.destroy()
                    splash = None
                recovery_attempts += 1
                if recovery_attempts > MAX_RECOVERY_ATTEMPTS:
                    raise RuntimeError(t("startup.recovery_max_attempts"))
                if not _show_recovery_dialog(data_dir, db_file, boot.corrupt_detail, mode):
                    log.info("User exited from database recovery dialog")
                    return
                continue
            break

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
        boot.window_cls(boot.app, generated_recurring=boot.generated_recurring).mainloop()
    except Exception as exc:
        # Runtime UI callbacks are guarded inside MainWindow; only fatal startup errors reach here.
        log.critical("Application terminated due to fatal error", exc_info=True)
        if splash is not None:
            splash.destroy()
        _show_fatal(f"{type(exc).__name__}: {exc}", log_path)
        sys.exit(1)
    finally:
        if lock is not None:
            lock.release()
    log.info("Normal shutdown")


if __name__ == "__main__":
    main()
