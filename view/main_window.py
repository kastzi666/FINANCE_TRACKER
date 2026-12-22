"""Root application window: collapsible sidebar + icon rail, lazy tab switching via `tkraise`,
global keyboard shortcut dispatch, backup/export actions, and UI callback crash handling."""
from __future__ import annotations

import logging
from tkinter import TclError, filedialog

import customtkinter as ctk

from controller.app_controller import AppController
from controller.common import Result
from controller.debt_controller import KIND_DEBT, KIND_SURPLUS
from controller.onboarding_controller import should_show_onboarding
from services import app_logging, currency, i18n
from services.i18n import t, tn
from view import icons, theme
from view.base_view import BaseView
from view.expense_view import ExpenseView
from view.income_view import IncomeView
from view.dashboard_view import DashboardView
from view.debt_view import DebtView
from view.transfer_view import TransferView
from view.settings_view import SettingsView
from view.stats_view import StatsView
from view.widgets.backup_dialog import BackupDialog, open_backup_dialog
from view.widgets.error_dialog import open_error_dialog
from view.widgets.onboarding_wizard import OnboardingWizard
from view.shortcuts import build_registry, nav_combo
from view.sidebar_state import SidebarState
from view.widgets.history_tree import HistoryTree
from view.widgets.popups import ShortcutHelpDialog, notify_result, show_shortcuts_help, show_toast
from view.widgets.tooltip import Tooltip
from view.widgets.utils import (apply_window_icon, find_open_dialog, get_scaling,
                                install_safe_focus)

log = logging.getLogger("financetracker.ui")

# (tab_key, i18n_label_key, view_class) -> adding a top-level tab requires only one entry here
NAV_ITEMS: list[tuple[str, str, type[BaseView]]] = [
    ("dashboard", "nav.dashboard", DashboardView),
    ("income",    "nav.income",    IncomeView),
    ("expenses",  "nav.expenses",  ExpenseView),
    ("transfers", "nav.transfers", TransferView),
    ("stats",     "nav.stats",     StatsView),
    ("debt",      "nav.debt",      DebtView),
    ("settings",  "nav.settings",  SettingsView),
]

NAV_ICONS: dict[str, str] = {
    "dashboard": "dashboard",
    "income":    "income",
    "expenses":  "expenses",
    "transfers": "transfers",
    "stats":     "stats",
    "debt":      "debt",
    "settings":  "settings",
}

WIN_W, WIN_H = 1400, 900          # preferred window dimensions (logical px)
MIN_W, MIN_H = 1000, 720
SIDEBAR_W, RAIL_W = 240, 56       # expanded sidebar width / collapsed clickable icon-rail width
SCREEN_FRACTION = 0.92            # cap window to 92% of screen dimensions so taskbar/titlebar fit


class MainWindow(ctk.CTk):
    """Top-level CustomTkinter window managing navigation views, theme/language rebuilds, and shortcuts."""

    _error_dialog_open = False    # True while an unexpected-error dialog is open (prevents dialog cascades)

    def __init__(self, app: AppController, *, generated_recurring: int = 0):
        install_safe_focus()
        super().__init__()
        self.app = app
        self._generated_recurring = max(0, int(generated_recurring or 0))
        self.title("Finance Tracker")
        self.configure(fg_color=theme.BG)
        apply_window_icon(self)                            # titlebar and taskbar application icon
        self._center_on_screen()

        self._views: dict[str, BaseView] = {}              # instantiated lazily on first tab visit
        self._nav_buttons: dict[str, ctk.CTkButton] = {}
        self._rail_buttons: dict[str, ctk.CTkButton] = {}
        self._nav_images: dict[str, tuple[ctk.CTkImage, ctk.CTkImage]] = {}
        self._rail_tooltips: dict[str, Tooltip] = {}
        self._current: str | None = None
        self._sidebar_state = SidebarState(
            collapsed=self.app.settings.get_sidebar_collapsed(),
            save=self._save_sidebar,
            on_change=self._apply_sidebar,
        )

        self.grid_columnconfigure(1, weight=1)
        self.grid_rowconfigure(0, weight=1)
        self._build_sidebar()
        self._build_content()

        self.app.subscribe(self._on_data_changed)          # refresh active view and debt badge after mutations
        self._shortcuts = build_registry(self, NAV_ITEMS)  # single registry drives key bindings and F1 help
        self._shortcuts.bind(self, self._shortcut_context)
        self.bind("<Control-Shift-F12>", lambda e: self._raise_test_error())      # diagnostic crash-dialog trigger
        self.protocol("WM_DELETE_WINDOW", self._on_close)

        self._update_debt_badge()
        initial = self.app.settings.get_preferences()["initial_tab"]
        self.show_view(initial if initial in {key for key, _, _ in NAV_ITEMS} else "dashboard")
        if self._generated_recurring > 0:
            self.after(250, lambda n=self._generated_recurring: self._show_startup_recurring_toast(n))
        self._onboarding_scheduled = False
        if should_show_onboarding(self.app):
            self._onboarding_scheduled = True
            self.after(300, self._maybe_open_onboarding)

    def _maybe_open_onboarding(self) -> None:
        """Auto-open the onboarding wizard once after startup on a fresh empty database."""
        if not self.winfo_exists() or not self.winfo_viewable():
            return
        if should_show_onboarding(self.app):
            self.open_onboarding_wizard()

    def open_onboarding_wizard(self) -> None:
        """Open the modal 3-step onboarding wizard and rebuild UI if language/currency changed."""
        if find_open_dialog(self, OnboardingWizard) is not None:
            return
        OnboardingWizard(self, self.app, on_finish=self._after_onboarding).present()

    def _after_onboarding(self, result: Result) -> None:
        """Apply any language/currency changes from the onboarding wizard and notify the user."""
        data = result.data if isinstance(result.data, dict) else {}
        if data.get("language_changed") or data.get("currency_changed"):
            self._rebuild_ui_now()
        else:
            self._on_data_changed()
        notify_result(self, result)

    def open_new_wallet(self) -> None:
        """Switch to Settings and focus the new-account form."""
        self.show_view("settings")
        settings_view = self._views.get("settings")
        if settings_view is not None and hasattr(settings_view, "focus_new_wallet"):
            settings_view.focus_new_wallet()

    def _show_startup_recurring_toast(self, count: int) -> None:
        """Display a one-time info toast after startup when due recurring rules generated entries."""
        if count > 0 and self.winfo_exists():
            show_toast(self, tn("settings.rec_generated_toast", count), kind="info", duration_ms=4000)

    # ---------- Window geometry & layout ----------
    def _center_on_screen(self) -> None:
        """Size (clamped to `SCREEN_FRACTION`) and center the window accounting for CustomTkinter DPI scaling."""
        s = get_scaling(self)
        screen_w, screen_h = self.winfo_screenwidth(), self.winfo_screenheight()   # physical px
        w = min(WIN_W, int(screen_w * SCREEN_FRACTION / s))                        # logical px
        h = min(WIN_H, int(screen_h * SCREEN_FRACTION / s))
        self.minsize(min(MIN_W, w), min(MIN_H, h))
        x = max(0, (screen_w - int(w * s)) // 2)
        y = max(0, (screen_h - int(h * s)) // 2 - 20)
        self.geometry(f"{w}x{h}+{x}+{y}")           # CTk scales width/height automatically, not +x/+y offsets

    @staticmethod
    def _icon_image(name: str, color: str, size: int = 20) -> ctk.CTkImage:
        pil_img = icons.draw(name, color)
        return ctk.CTkImage(light_image=pil_img, dark_image=pil_img, size=(size, size))

    def _build_sidebar(self) -> None:
        sb = ctk.CTkFrame(self, width=SIDEBAR_W, corner_radius=0, fg_color=theme.SIDEBAR)
        sb.grid_propagate(False)
        sb.grid_columnconfigure(0, weight=1)
        self._sb = sb
        self._nav_images = {
            key: (
                self._icon_image(NAV_ICONS[key], theme.TEXT_MUTED, 20),
                self._icon_image(NAV_ICONS[key], theme.TEXT, 20),
            )
            for key, _, _ in NAV_ITEMS
        }
        self._build_rail()
        sb.grid_rowconfigure(len(NAV_ITEMS) + 2, weight=1)       # flexible spacer pushing footer to bottom

        header = ctk.CTkFrame(sb, fg_color="transparent")
        header.grid(row=0, column=0, sticky="ew", padx=(8, 14), pady=(12, 2))
        self._toggle_btn = ctk.CTkButton(
            header, text="☰", width=36, height=36, corner_radius=8, font=theme.font(18),
            fg_color="transparent", hover_color=theme.HOVER, text_color=theme.TEXT,
            command=self.toggle_sidebar)
        self._toggle_btn.pack(side="left")
        Tooltip(self._toggle_btn, f"{t('shortcuts.toggle_sidebar')} · Ctrl+B")
        ctk.CTkLabel(header, text=t("common.app_title"), anchor="w", font=theme.font(19, "bold"),
                     text_color=theme.TEXT).pack(side="left", padx=(6, 0))
        ctk.CTkLabel(sb, text=t("sidebar.subtitle"), anchor="w", font=theme.font(12),
                     text_color=theme.TEXT_MUTED).grid(row=1, column=0, sticky="ew", padx=(48, 12), pady=(0, 20))

        for row, (key, label_key, _) in enumerate(NAV_ITEMS, start=2):
            muted_img, _active_img = self._nav_images[key]
            btn = ctk.CTkButton(
                sb, text=f"  {t(label_key)}", image=muted_img, compound="left",
                anchor="w", height=42, corner_radius=10,
                font=theme.font(15, "bold"), fg_color="transparent",
                hover_color=theme.HOVER, text_color=theme.TEXT_MUTED,
                command=lambda k=key: self.show_view(k),
            )
            btn.grid(row=row, column=0, sticky="ew", padx=14, pady=3)
            self._nav_buttons[key] = btn

        # Footer: debt/surplus badge + backups + full Excel export
        footer_row = len(NAV_ITEMS) + 3
        self._debt_frame = ctk.CTkFrame(sb, corner_radius=theme.RADIUS, fg_color=theme.CARD)
        self._debt_frame.grid(row=footer_row, column=0, sticky="ew", padx=14, pady=(0, 10))
        self._debt_label = ctk.CTkLabel(self._debt_frame, text="", wraplength=180, justify="left",
                                        font=theme.font(13, "bold"), text_color=theme.TEXT_MUTED)
        self._debt_label.pack(padx=14, pady=12, anchor="w")
        self._debt_frame.bind("<Button-1>", lambda e: self.show_view("debt"))
        self._debt_label.bind("<Button-1>", lambda e: self.show_view("debt"))

        ctk.CTkFrame(sb, height=1, fg_color=theme.BORDER).grid(
            row=footer_row + 1, column=0, sticky="ew", padx=14, pady=(2, 8))
        self._sb_backup_img = self._icon_image("backup", theme.TEXT_MUTED, 20)
        self._sb_excel_img = self._icon_image("excel", theme.TEXT_MUTED, 20)
        self._sb_backup_btn = ctk.CTkButton(
            sb, text=f"  {t('sidebar.backups')}", image=self._sb_backup_img, compound="left",
            anchor="w", height=36, corner_radius=10, font=theme.font(14),
            fg_color=theme.SECONDARY_BG, hover_color=theme.HOVER, text_color=theme.TEXT_MUTED,
            command=self._open_backups,
        )
        self._sb_backup_btn.grid(row=footer_row + 2, column=0, sticky="ew", padx=14, pady=(0, 6))
        self._sb_excel_btn = ctk.CTkButton(
            sb, text=f"  {t('sidebar.export_excel')}", image=self._sb_excel_img, compound="left",
            anchor="w", height=36, corner_radius=10, font=theme.font(14),
            fg_color=theme.SECONDARY_BG, hover_color=theme.HOVER, text_color=theme.TEXT_MUTED,
            command=self._export,
        )
        self._sb_excel_btn.grid(row=footer_row + 3, column=0, sticky="ew", padx=14, pady=(0, 20))
        self._apply_sidebar()

    def _build_rail(self) -> None:
        """Build the collapsed 56px icon rail: menu toggle at top, 7 nav icons, backup & Excel at bottom."""
        rail = ctk.CTkFrame(self, width=RAIL_W, corner_radius=0, fg_color=theme.SIDEBAR)
        rail.grid_propagate(False)
        rail.grid_columnconfigure(0, weight=1)
        rail.grid_rowconfigure(len(NAV_ITEMS) + 1, weight=1)     # flexible spacer above footer actions

        self._rail_toggle_btn = ctk.CTkButton(
            rail, text="☰", width=40, height=40, corner_radius=10, font=theme.font(18),
            fg_color="transparent", hover_color=theme.HOVER, text_color=theme.TEXT,
            command=self.toggle_sidebar,
        )
        self._rail_toggle_btn.grid(row=0, column=0, padx=8, pady=(12, 16))
        self._rail_tooltips["toggle"] = Tooltip(
            self._rail_toggle_btn, f"{t('shortcuts.toggle_sidebar')} · Ctrl+B", side="right"
        )

        self._rail_buttons.clear()
        for idx, (key, label_key, _) in enumerate(NAV_ITEMS, start=1):
            muted_img, _active_img = self._nav_images[key]
            btn = ctk.CTkButton(
                rail, text="", image=muted_img, width=40, height=40, corner_radius=10,
                fg_color="transparent", hover_color=theme.HOVER,
                command=lambda k=key: self.show_view(k),
            )
            btn.grid(row=idx, column=0, padx=8, pady=3)
            self._rail_buttons[key] = btn
            self._rail_tooltips[key] = Tooltip(
                btn, f"{t(label_key)} · {nav_combo(idx)}", side="right"
            )

        footer_row = len(NAV_ITEMS) + 2
        ctk.CTkFrame(rail, height=1, fg_color=theme.BORDER).grid(
            row=footer_row, column=0, sticky="ew", padx=10, pady=(2, 6))

        self._rail_backup_img = self._icon_image("backup", theme.TEXT_MUTED, 20)
        self._rail_backup_btn = ctk.CTkButton(
            rail, text="", image=self._rail_backup_img, width=40, height=36, corner_radius=10,
            fg_color="transparent", hover_color=theme.HOVER,
            command=self._open_backups,
        )
        self._rail_backup_btn.grid(row=footer_row + 1, column=0, padx=8, pady=(0, 4))
        self._rail_tooltips["backup"] = Tooltip(
            self._rail_backup_btn, f"{t('sidebar.backups')} · Ctrl+Shift+B", side="right"
        )

        self._rail_excel_img = self._icon_image("excel", theme.TEXT_MUTED, 20)
        self._rail_excel_btn = ctk.CTkButton(
            rail, text="", image=self._rail_excel_img, width=40, height=36, corner_radius=10,
            fg_color="transparent", hover_color=theme.HOVER,
            command=self._export,
        )
        self._rail_excel_btn.grid(row=footer_row + 2, column=0, padx=8, pady=(0, 18))
        self._rail_tooltips["excel"] = Tooltip(
            self._rail_excel_btn, t("sidebar.export_full_tooltip"), side="right"
        )
        self._rail = rail

    def _apply_sidebar(self) -> None:
        if self._sidebar_state.collapsed:
            self._sb.grid_remove()
            self._rail.grid(row=0, column=0, sticky="nsew")
        else:
            self._rail.grid_remove()
            self._sb.grid(row=0, column=0, sticky="nsew")

    def _save_sidebar(self, collapsed: bool) -> None:
        try:
            self.app.settings.set_sidebar_collapsed(collapsed)
        except Exception:
            log.exception("Failed to save sidebar state")

    def toggle_sidebar(self) -> None:
        self._sidebar_state.toggle()

    def _build_content(self) -> None:
        """Create the right-hand container where tab views are stacked and raised."""
        self.content = ctk.CTkFrame(self, corner_radius=0, fg_color=theme.BG)
        self.content.grid(row=0, column=1, sticky="nsew")
        self.content.grid_columnconfigure(0, weight=1)
        self.content.grid_rowconfigure(0, weight=1)

    def rebuild_ui(self) -> None:
        """Schedule a full widget-tree rebuild (theme & language) after the current button click finishes."""
        if getattr(self, "_ui_rebuild_pending", False):
            return
        self._ui_rebuild_pending = True
        self.after(10, self._rebuild_ui_now)

    def apply_saved_theme(self) -> None:
        """Backwards-compatible alias for `rebuild_ui()`."""
        self.rebuild_ui()

    def _rebuild_ui_now(self) -> None:
        """Destroy and recreate sidebar, rail, and views using the persisted theme and language."""
        self._ui_rebuild_pending = False
        if not self.winfo_exists():
            return
        prefs = self.app.settings.get_preferences()
        i18n.set_language(prefs.get("language"))
        currency.set_currency(prefs.get("currency"))
        theme.apply(prefs["theme"])
        current = self._current or "dashboard"
        for child in self.winfo_children():
            child.destroy()
        self._views.clear()
        self._nav_buttons.clear()
        self._rail_buttons.clear()
        self._rail_tooltips.clear()
        self.configure(fg_color=theme.BG)
        self.grid_columnconfigure(1, weight=1)
        self.grid_rowconfigure(0, weight=1)
        self._build_sidebar()
        self._build_content()
        self._update_debt_badge()
        self.show_view(current)
        try:
            self.focus_set()
        except TclError:
            pass

    # ---------- Navigation ----------
    _RECORD_KIND_TABS = {
        "income": "income",
        "expense": "expenses",
        "transfer": "transfers",
    }

    def open_record(self, kind: str, record_id: int) -> None:
        """Switch to the tab for `kind` (`income`/`expense`/`transfer`), refresh if stale,
        and highlight `record_id` when it is present on the current page."""
        tab_key = self._RECORD_KIND_TABS.get(kind)
        if tab_key is None:
            return
        self.show_view(tab_key)
        view = self._views.get(tab_key)
        if view is not None and hasattr(view, "history"):
            view.history.highlight(record_id)

    def show_view(self, key: str) -> None:
        if key not in self._views:                              # instantiate view lazily on first visit
            cls = next(c for k, _, c in NAV_ITEMS if k == key)
            view = cls(self.content, self.app)
            view.grid(row=0, column=0, sticky="nsew")
            self._views[key] = view
        view = self._views[key]
        view.tkraise()                                          # bring frame to front of content stack
        view.activate()                                         # refresh only when marked stale
        self._current = key
        for k, btn in self._nav_buttons.items():                # highlight active button in sidebar & rail
            active = k == key
            muted_img, active_img = self._nav_images[k]
            img = active_img if active else muted_img
            btn.configure(fg_color=theme.NAV_ACTIVE if active else "transparent",
                          text_color=theme.TEXT if active else theme.TEXT_MUTED,
                          image=img)
            rail_btn = self._rail_buttons.get(k)
            if rail_btn is not None:
                rail_btn.configure(fg_color=theme.NAV_ACTIVE if active else "transparent",
                                   image=img)

    # ---------- Reactions ----------
    def _on_data_changed(self) -> None:
        """Notifier callback: update debt badge, mark all views stale, and refresh the visible view."""
        self._update_debt_badge()
        for v in self._views.values():
            v.invalidate()
        if self._current:
            self._views[self._current].refresh_now()

    def _update_debt_badge(self) -> None:
        info = self.app.debt.get_debt_label()
        if info["kind"] == KIND_DEBT:
            self._debt_frame.configure(fg_color=theme.DEBT_BG)
            self._debt_label.configure(text=info["text"], text_color="#ffffff")
        else:
            is_surplus = info["kind"] == KIND_SURPLUS
            bg = theme.SURPLUS_BG if is_surplus else theme.CLEAR_BG
            self._debt_frame.configure(fg_color=bg)
            self._debt_label.configure(
                text=info["text"],
                text_color="#ffffff" if is_surplus else theme.TEXT)

    def _export(self) -> None:
        path = filedialog.asksaveasfilename(
            parent=self, title=t("sidebar.export_dialog_title"), defaultextension=".xlsx",
            initialfile=self.app.default_export_name(), filetypes=[("Excel", "*.xlsx")])
        if path:
            notify_result(self, self.app.export_history(path))

    # ---------- Backups ----------
    def _open_backups(self) -> None:
        if find_open_dialog(self, BackupDialog) is not None:   # guard against double-click opening two dialogs
            return
        open_backup_dialog(self, self.app, self._after_restore)

    def _after_restore(self, result: Result) -> None:
        """Rebuild all views (or the entire UI if theme/language changed) after restoring a backup
        so dropdowns, filters, preferences, and edit states match the restored database."""
        log.info("Database restored from backup")
        prefs = self.app.settings.get_preferences()
        lang_changed = prefs.get("language") != i18n.get_language()
        theme_changed = prefs.get("theme") != theme.CURRENT_MODE
        currency_changed = prefs.get("currency") != currency.get_currency()
        if lang_changed or theme_changed or currency_changed:
            self._rebuild_ui_now()
        else:
            self._update_debt_badge()
            current = self._current or "expenses"
            for view in self._views.values():
                view.destroy()
            self._views.clear()
            self.show_view(current)
        notify_result(self, result)

    # ---------- Keyboard shortcuts (registry: view/shortcuts.py) ----------
    def _focus_widget(self):
        try:
            return self.focus_get()
        except (KeyError, TclError):                            # e.g. internal Tk combobox popdown widget
            return None

    def _open_dialogs(self) -> list:
        return [w for w in self.winfo_children()
                if isinstance(w, ctk.CTkToplevel) and w.winfo_exists() and w.winfo_viewable()]

    def _shortcut_context(self) -> tuple[str | None, bool]:
        w = self._focus_widget()
        return (w.winfo_class() if w is not None else None), bool(self._open_dialogs())

    def _view_hook(self, name: str) -> bool:
        """Invoke an optional shortcut hook (`shortcut_save`, `shortcut_cancel`, `shortcut_focus_search`,
        `shortcut_export`) on the active view; returns False if absent or explicitly unhandled."""
        view = self._views.get(self._current) if self._current else None
        hook = getattr(view, name, None)
        if callable(hook):
            return hook() is not False                 # False = view declined handling (e.g. fallback to full export)
        return False

    def shortcut_save(self) -> None:
        self._view_hook("shortcut_save")

    def shortcut_quick_add(self) -> None:
        self.show_view("expenses")
        self._view_hook("shortcut_quick_add")

    def shortcut_focus_search(self) -> None:
        self._view_hook("shortcut_focus_search")

    def shortcut_escape(self) -> None:
        dialogs = self._open_dialogs()
        if dialogs:                                             # dismiss topmost modal dialog first
            top = dialogs[-1]
            getattr(top, "_cancel", top.destroy)()
            return
        self._view_hook("shortcut_cancel")

    def shortcut_tree_action(self, name: str) -> None:
        w = self._focus_widget()
        while w is not None and not isinstance(w, HistoryTree):
            w = getattr(w, "master", None)
        if w is not None:
            w.trigger(name)

    def shortcut_export(self) -> None:
        if not self._view_hook("shortcut_export"):
            self._export()                                      # Dashboard / Settings fallback: full workbook export

    def shortcut_backup(self) -> None:
        self._open_backups()

    def show_shortcut_help(self) -> None:
        existing = find_open_dialog(self, ShortcutHelpDialog)
        if existing is not None:
            existing._cancel()
            return
        if not self._open_dialogs():
            show_shortcuts_help(self, self._shortcuts.help_rows())

    # ---------- Unhandled UI callback errors ----------
    def report_callback_exception(self, exc_type, exc, tb) -> None:
        """Tk callback exception hook (buttons, key bindings, `after` timers).

        Always logs the full traceback and opens at most one modal error dialog at a time.
        """
        log.error("Unhandled UI callback error", exc_info=(exc_type, exc, tb))
        if self._error_dialog_open:
            return
        self._error_dialog_open = True
        try:
            open_error_dialog(self, f"{exc_type.__name__}: {exc}", app_logging.open_log_folder,
                              on_close=self._on_error_dialog_closed)
        except Exception:                                   # never allow the error handler itself to crash
            self._error_dialog_open = False
            log.exception("Failed to display error dialog")

    def _on_error_dialog_closed(self) -> None:
        self._error_dialog_open = False

    def _raise_test_error(self) -> None:
        """`Ctrl+Shift+F12`: raise a synthetic error to verify logging and the crash dialog."""
        raise RuntimeError("Test error (Ctrl+Shift+F12) - synthetic diagnostic exception")

    def _on_close(self) -> None:
        log.info("Closing application")
        res = self.app.auto_backup_on_exit()         # guaranteed never to raise
        if res.ok:
            log.info("Automatic backup created: %s", res.data)
        else:
            log.error(res.message)
        self.quit()          # exit mainloop explicitly (required when Matplotlib TkAgg figures exist)
        self.destroy()
