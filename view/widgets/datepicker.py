"""Custom date picker popup (`CTkButton` calendar grid, zero `tkcalendar` dependency) and `DateEntry` field."""
from __future__ import annotations

import calendar
import tkinter as tk
from datetime import date, datetime
from typing import Callable, Optional

import customtkinter as ctk

from services.i18n import t
from view import theme
from view.widgets.utils import keep_visible, place_below, set_dark_titlebar

DISPLAY_FMT = "%d/%m/%Y"
MIN_YEAR, MAX_YEAR = 1990, 2100


def _month_name(month: int) -> str:
    return t(f"calendar.month_{month}")


def _weekday_names() -> list[str]:
    return [t(f"calendar.wd_{i}") for i in range(7)]


class DatePickerPopup(ctk.CTkToplevel):
    """Modal calendar popup with month/year navigation, day grid, and Today/Close actions."""
    CELL_W, CELL_H = 38, 34

    # Disable CustomTkinter's Windows header withdraw/deiconify dance, which can leave modal popups
    # withdrawn while holding grab_set(). Dark titlebar styling is applied directly via set_dark_titlebar().
    _deactivate_windows_window_header_manipulation = True

    def __init__(self, anchor, selected: date, on_select: Callable[[date], None]):
        top = anchor.winfo_toplevel()
        super().__init__(top)
        self.withdraw()                         # keep hidden until positioned below anchor (no flicker)
        self.title(t("datepicker.title"))
        self.resizable(False, False)
        self.configure(fg_color=theme.CARD)
        self.transient(top)
        set_dark_titlebar(self)                 # apply DWM dark titlebar while still withdrawn

        self._anchor, self._selected, self._on_select = anchor, selected, on_select
        self._year, self._month = selected.year, selected.month   # currently displayed month

        self._build()
        self._render()
        self.bind("<Escape>", lambda e: self.destroy())
        self.after(30, self._present)

    # ---------- UI ----------
    def _build(self) -> None:
        root = ctk.CTkFrame(self, fg_color="transparent")
        root.pack(padx=14, pady=14)

        # Header: « ‹  Month Year  › »
        header = ctk.CTkFrame(root, fg_color="transparent")
        header.grid(row=0, column=0, pady=(0, 8), sticky="ew")
        header.grid_columnconfigure(2, weight=1)

        def nav(text, col, delta):
            ctk.CTkButton(header, text=text, width=34, height=30, corner_radius=8,
                          fg_color="transparent", hover_color=theme.HOVER,
                          text_color=theme.TEXT, font=theme.font(16, "bold"),
                          command=lambda: self._shift(delta)).grid(row=0, column=col, padx=1)

        nav("«", 0, -12)          # -1 year
        nav("‹", 1, -1)           # -1 month
        self._title = ctk.CTkLabel(header, text="", font=theme.font(15, "bold"), text_color=theme.TEXT)
        self._title.grid(row=0, column=2, sticky="ew", padx=6)
        nav("›", 3, +1)
        nav("»", 4, +12)

        # Weekday column headers
        wd = ctk.CTkFrame(root, fg_color="transparent")
        wd.grid(row=1, column=0)
        for c, name in enumerate(_weekday_names()):
            ctk.CTkLabel(wd, text=name, width=self.CELL_W, font=theme.font(12, "bold"),
                         text_color=theme.TEXT_MUTED).grid(row=0, column=c, padx=1)

        # Fixed 6x7 button grid (allocated once and reconfigured in-place by _render)
        grid = ctk.CTkFrame(root, fg_color="transparent")
        grid.grid(row=2, column=0, pady=(2, 8))
        self._cells: list[list[ctk.CTkButton]] = []
        for r in range(6):
            row = []
            for c in range(7):
                b = ctk.CTkButton(grid, text="", width=self.CELL_W, height=self.CELL_H,
                                  corner_radius=8, fg_color="transparent",
                                  hover_color=theme.HOVER, font=theme.font(13))
                b.grid(row=r, column=c, padx=1, pady=1)
                row.append(b)
            self._cells.append(row)

        # Footer
        footer = ctk.CTkFrame(root, fg_color="transparent")
        footer.grid(row=3, column=0, sticky="ew")
        footer.grid_columnconfigure((0, 1), weight=1)
        ctk.CTkButton(footer, text=t("datepicker.today"), height=32, corner_radius=8,
                      fg_color=theme.ACCENT, hover_color=theme.ACCENT_HOVER,
                      text_color=theme.ON_ACCENT,
                      command=lambda: self._pick(date.today())).grid(row=0, column=0, padx=(0, 4), sticky="ew")
        ctk.CTkButton(footer, text=t("common.close"), height=32, corner_radius=8,
                      fg_color=theme.CARD_ALT, hover_color=theme.HOVER, text_color=theme.TEXT,
                      command=self.destroy).grid(row=0, column=1, padx=(4, 0), sticky="ew")

    def _render(self) -> None:
        """Render the displayed month, highlighting selected day, today's outline, and weekend columns."""
        self._title.configure(text=f"{_month_name(self._month)} {self._year}")
        weeks = calendar.monthcalendar(self._year, self._month)
        weeks += [[0] * 7] * (6 - len(weeks))                 # pad to 6 rows for constant popup height
        today = date.today()
        for r, week in enumerate(weeks):
            for c, day in enumerate(week):
                btn = self._cells[r][c]
                if day == 0:                                  # padding cell outside displayed month
                    btn.configure(text="", state="disabled", fg_color="transparent",
                                  border_width=0, command=lambda: None)
                    continue
                d = date(self._year, self._month, day)
                is_sel, is_today = d == self._selected, d == today
                btn.configure(
                    text=str(day), state="normal",
                    fg_color=theme.ACCENT if is_sel else "transparent",
                    hover_color=theme.ACCENT_HOVER if is_sel else theme.HOVER,
                    text_color=theme.ON_ACCENT if is_sel else (theme.ACCENT_SOFT if c >= 5 else theme.TEXT),
                    border_width=1 if (is_today and not is_sel) else 0,
                    border_color=theme.ACCENT,
                    command=lambda d=d: self._pick(d))

    # ---------- Navigation & presentation ----------
    def _shift(self, delta_months: int) -> None:
        """Shift displayed month by `delta_months`, clamped within `MIN_YEAR..MAX_YEAR`."""
        total = self._year * 12 + (self._month - 1) + delta_months
        year, month0 = divmod(total, 12)
        self._year = max(MIN_YEAR, min(MAX_YEAR, year))
        self._month = month0 + 1 if MIN_YEAR <= year <= MAX_YEAR else self._month
        self._render()

    def _pick(self, d: date) -> None:
        self._on_select(d)
        self.destroy()

    def _present(self) -> None:
        """Position below anchor, map window, acquire focus/grab, and arm `keep_visible` watchdog."""
        if not self.winfo_exists():
            return
        place_below(self, self._anchor)
        set_dark_titlebar(self)                 # re-apply right before mapping (idempotent)
        self.deiconify()
        self.lift()
        self.focus_force()
        try:
            self.grab_set()
        except tk.TclError:
            pass
        keep_visible(self)                      # watchdog: re-deiconifies if CTk withdraws it on Windows


class DateEntry(ctk.CTkFrame):
    """Date input widget displaying `DD/MM/YYYY` with direct keyboard entry and calendar popup."""

    def __init__(self, master, initial: Optional[date] = None, width: int = 130,
                 on_change: Optional[Callable[[date], None]] = None,
                 on_popup_close: Optional[Callable[[], None]] = None,
                 allow_empty: bool = False):
        """Initialize `DateEntry`.

        `on_popup_close` runs after the calendar popup closes so an enclosing modal dialog can
        re-acquire its own `grab_set()` (which Tk clears when a child popup releases its grab).
        """
        super().__init__(master, fg_color="transparent")
        self._date = initial or date.today()                  # last committed valid date
        self._on_change = on_change
        self._on_popup_close = on_popup_close
        self._allow_empty = allow_empty
        self._empty = initial is None and allow_empty
        self._popup: Optional[DatePickerPopup] = None

        self._var = ctk.StringVar(
            value="" if self._empty else self._date.strftime(DISPLAY_FMT))
        self.entry = ctk.CTkEntry(self, textvariable=self._var, width=width, height=36,
                                  corner_radius=8, justify="center")
        self.entry.grid(row=0, column=0)
        self.button = ctk.CTkButton(self, text="▾", width=36, height=36, corner_radius=8,
                                    fg_color=theme.CARD_ALT, hover_color=theme.HOVER,
                                    text_color=theme.TEXT, command=self._toggle_popup)
        self.button.grid(row=0, column=1, padx=(6, 0))
        self.clear_button: Optional[ctk.CTkButton] = None
        if allow_empty:
            self.clear_button = ctk.CTkButton(
                self, text="×", width=28, height=36, corner_radius=8,
                fg_color="transparent", hover_color=theme.HOVER,
                text_color=theme.TEXT_MUTED, command=self.clear)
            self.clear_button.grid(row=0, column=2, padx=(4, 0))
        self._border_default = self.entry.cget("border_color")

        self.entry.bind("<Return>", self._commit_text)
        self.entry.bind("<FocusOut>", self._commit_text)

    # ---------- Public API ----------
    def get(self) -> str:
        """Return `DD/MM/YYYY` text (or `''` when empty is allowed), ready for `controller.common.parse_date`."""
        if self._allow_empty and self._empty:
            return ""
        return self._date.strftime(DISPLAY_FMT)

    def get_date(self) -> date:
        return self._date

    def iso(self) -> str:
        return self._date.isoformat()

    def set_date(self, value: date) -> None:
        self._empty = False
        changed = value != self._date
        self._date = value
        self._var.set(value.strftime(DISPLAY_FMT))
        if changed and self._on_change:
            self._on_change(value)

    def clear(self) -> None:
        if not self._allow_empty:
            return
        self._empty = True
        self._var.set("")
        if self._on_change:
            self._on_change(None)

    def insert(self, index: int, text: str) -> None:
        """Compatibility text entry API used by tests and older filter code."""
        if isinstance(index, str):
            text = index
        self._var.set(text)
        self.commit()

    def delete(self, first: int = 0, last: Optional[int] = None) -> None:
        self.clear()

    def reset_today(self) -> None:
        self.set_date(date.today())

    def commit(self) -> None:
        """Validate and commit typed text before saving (clicking a `CTkButton` does not move focus,
        so `<FocusOut>` does not fire automatically on button clicks)."""
        self._commit_text()

    # ---------- Internals ----------
    def _commit_text(self, _event=None) -> None:
        """Accept `-`, `.`, or `/` separators; revert to last valid date and flash a red border on error."""
        text = self._var.get().strip().replace("-", "/").replace(".", "/")
        if self._allow_empty and not text:
            self._empty = True
            if self._on_change:
                self._on_change(None)
            return
        try:
            self.set_date(datetime.strptime(text, DISPLAY_FMT).date())
        except ValueError:
            self._var.set(self._date.strftime(DISPLAY_FMT))      # revert to last valid date
            self.entry.configure(border_color=theme.DANGER)
            self.after(700, lambda: self.winfo_exists() and
                       self.entry.configure(border_color=self._border_default))

    def _toggle_popup(self) -> None:
        """Open the calendar popup, or close it if already open."""
        if self._popup is not None and self._popup.winfo_exists():
            self._popup.destroy()
            return
        popup = DatePickerPopup(self, self._date, self.set_date)
        popup.bind("<Destroy>", lambda e, p=popup: self._on_popup_destroy(e, p))
        self._popup = popup

    def _on_popup_destroy(self, event, popup) -> None:
        if event.widget is popup:                              # <Destroy> also bubbles up from child widgets
            self._popup = None
            if self._on_popup_close is not None:
                try:
                    self.after(20, self._on_popup_close)
                except tk.TclError:                            # DateEntry was destroyed together with popup
                    pass
