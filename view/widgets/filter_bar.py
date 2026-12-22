"""Collapsible search and filter bar for transaction and repayment histories.

The text search box stays visible on row 0; clicking `Filters` reveals dropdowns, date range, and
amount range on row 1. When the window is too narrow for a single row, the advanced controls wrap
automatically into two rows (dropdowns on top, date & amount ranges below). The primary dropdown
is optional (`DebtView` uses only the secondary wallet dropdown).
"""
from __future__ import annotations

from typing import Callable, Optional

import customtkinter as ctk

from services.i18n import t
from view import theme
from view.widgets.utils import btn_width, get_scaling
from view.widgets.datepicker import DateEntry

GROUP_GAP, ITEM_GAP = 16, 8        # logical px gaps between filter groups / within a group
FIT_MARGIN = 24                    # physical px safety margin before wrapping into two rows


class FilterBar(ctk.CTkFrame):
    """Responsive search bar with collapsible dropdown, date-range, and amount-range filters."""

    def __init__(self, master, on_apply: Callable[[], None], on_clear: Callable[[], None], *,
                 search_placeholder: str, secondary_all: str, secondary_key: str,
                 primary_all: Optional[str] = None, primary_key: Optional[str] = None):
        """Initialize `FilterBar`.

        `primary_key` / `secondary_key` name the keyword arguments expected by `controller.search()`.
        Pass `primary_all=None` to omit the primary dropdown. `query()` also emits `date_from_text`,
        `date_to_text`, `amount_from_text`, and `amount_to_text`.
        """
        super().__init__(master, fg_color="transparent")
        self._on_apply, self._on_clear = on_apply, on_clear
        self._primary_all, self._secondary_all = primary_all, secondary_all      # "All ..." sentinel labels
        self._primary_key, self._secondary_key = primary_key, secondary_key
        self._primary_ids: dict[str, int] = {}            # display name -> id (e.g. category_id)
        self._secondary_codes: dict[str, str] = {}        # display label -> wallet_id
        self._expanded = False
        self.grid_columnconfigure(0, weight=1)

        # --- Row 1: always visible text search & action buttons ---
        row1 = ctk.CTkFrame(self, fg_color="transparent")
        row1.grid(row=0, column=0, sticky="ew")
        row1.grid_columnconfigure(0, weight=1)
        self.search = ctk.CTkEntry(row1, height=34, corner_radius=8,
                                   placeholder_text=search_placeholder)
        self.search.grid(row=0, column=0, sticky="ew")
        self.search.bind("<Return>", lambda e: self._do_apply())
        toggle_txt = t("filter.toggle", arrow="▾")
        search_txt = t("common.search")
        clear_txt = t("common.clear")
        self.toggle_btn = self._button(
            row1, toggle_txt, btn_width(t("filter.toggle_count", n=4, arrow="▾"), min_w=120),
            self._toggle_advanced,
        )
        self.toggle_btn.grid(row=0, column=1, padx=(8, 0))
        self._button(row1, search_txt, btn_width(search_txt, min_w=100),
                     self._do_apply, primary=True).grid(row=0, column=2, padx=(8, 0))
        self._button(row1, clear_txt, btn_width(clear_txt, min_w=100),
                     self._do_clear).grid(row=0, column=3, padx=(8, 0))

        # --- Collapsible advanced section: dropdowns | date range | amount range ---
        self.advanced = ctk.CTkFrame(self, fg_color="transparent")
        self.advanced.grid(row=1, column=0, sticky="w", pady=(8, 0))
        self.advanced.grid_remove()

        self.primary_box: Optional[ctk.CTkComboBox] = None
        dropdowns = []
        if primary_all is not None:
            self.primary_box = self._combo(self.advanced, primary_all, 180)
            dropdowns.append(self.primary_box)
        self.secondary_box = self._combo(self.advanced, secondary_all, 150)
        dropdowns.append(self.secondary_box)

        self.date_from = DateEntry(self.advanced, width=135, allow_empty=True)
        self.date_from.grid(row=0, column=0)
        self.date_to = DateEntry(self.advanced, width=135, allow_empty=True)
        self.date_to.grid(row=0, column=1)
        self.amount_from = self._entry(self.advanced, t("filter.amount_from"), 104)
        self.amount_to = self._entry(self.advanced, t("filter.amount_to"), 104)
        self._range_entries = (self.date_from, self.date_to, self.amount_from, self.amount_to)

        # Ordered filter groups: [dropdowns], [dates], [amounts]
        self._groups = [dropdowns, [self.date_from, self.date_to], [self.amount_from, self.amount_to]]
        self._single_row: Optional[bool] = None            # None = initial layout not yet computed
        self._relayout_pending = False
        self.bind("<Configure>", lambda e: self._schedule_relayout(), add="+")

    # ---------- Widget factories ----------
    @staticmethod
    def _button(parent, text: str, width: int, command, primary: bool = False) -> ctk.CTkButton:
        return ctk.CTkButton(
            parent, text=text, width=width, height=34, corner_radius=8,
            fg_color=theme.ACCENT if primary else theme.CARD_ALT,
            hover_color=theme.ACCENT_HOVER if primary else theme.HOVER,
            text_color=theme.ON_ACCENT if primary else theme.TEXT, command=command)

    def _combo(self, parent, all_label: str, width: int) -> ctk.CTkComboBox:
        box = ctk.CTkComboBox(parent, values=[all_label], width=width, height=34,
                              corner_radius=8, state="readonly",
                              command=lambda _: self._do_apply())    # apply immediately on selection
        box.set(all_label)
        return box

    def _entry(self, parent, placeholder: str, width: int) -> ctk.CTkEntry:
        entry = ctk.CTkEntry(parent, width=width, height=34, corner_radius=8,
                             justify="center", placeholder_text=placeholder)
        entry.bind("<Return>", lambda e: self._do_apply())
        return entry

    # ---------- Responsive layout (single row vs. two rows) ----------
    @staticmethod
    def _gap(index_in_group: int, first_in_row: bool) -> int:
        """Return left padding: 0 at row start, `GROUP_GAP` at group boundary, `ITEM_GAP` inside group."""
        return 0 if first_in_row else (GROUP_GAP if index_in_group == 0 else ITEM_GAP)

    def _single_row_width(self) -> int:
        """Compute physical px required to fit all advanced filter controls on a single row."""
        widgets = [w for group in self._groups for w in group]
        gaps, first = 0, True
        for group in self._groups:
            for i, _ in enumerate(group):
                gaps += self._gap(i, first)
                first = False
        return sum(w.winfo_reqwidth() for w in widgets) + round(gaps * get_scaling(self))

    def needs_two_rows(self, available_px: int) -> bool:
        """Return True when `available_px` (physical px) cannot fit all controls in one row
        (defaults to single-row before the window is mapped and `available_px <= 1`)."""
        return available_px > 1 and self._single_row_width() + FIT_MARGIN > available_px

    def _apply_layout(self, single_row: bool) -> None:
        """Arrange advanced controls on one row or two (dropdowns on row 0, dates + amounts on row 1)."""
        self._single_row = single_row
        for group in self._groups:
            for w in group:
                w.grid_forget()
        col = 0
        for g, group in enumerate(self._groups):
            row = 0 if (single_row or g == 0) else 1
            if not single_row and g == 1:
                col = 0                                       # reset column counter at start of row 1
            for i, w in enumerate(group):
                w.grid(row=row, column=col, padx=(self._gap(i, col == 0), 0),
                       pady=(8, 0) if row == 1 else 0)
                col += 1

    def _schedule_relayout(self) -> None:
        """Coalesce multiple `<Configure>` events during resize into one `after_idle` pass."""
        if not self._relayout_pending:
            self._relayout_pending = True
            self.after_idle(self._relayout)

    def _relayout(self) -> None:
        self._relayout_pending = False
        if not self.winfo_exists() or not self._expanded:
            return
        single = not self.needs_two_rows(self.winfo_width())
        if single != self._single_row:                        # re-grid only on state change to avoid flicker
            self._apply_layout(single)

    # ---------- Public API ----------
    def focus_search(self) -> None:
        """`Ctrl+F`: focus and select all text in the search entry."""
        self.search.focus_set()
        self.search.select_range(0, "end")

    def _primary_selected(self) -> Optional[int]:
        return self._primary_ids.get(self.primary_box.get()) if self.primary_box is not None else None

    def query(self) -> dict:
        """Return current widget values keyed for `controller.search()`."""
        q = {"text": self.search.get(),
             self._secondary_key: self._secondary_codes.get(self.secondary_box.get()),
             }
        q.update(date_from_text=self.date_from.get(), date_to_text=self.date_to.get(),
                 amount_from_text=self.amount_from.get(), amount_to_text=self.amount_to.get())
        if self.primary_box is not None:
            q[self._primary_key] = self._primary_selected()
        return q

    @property
    def empty_query(self) -> dict:
        """Return an unfiltered query dict with the exact same keys as `query()`."""
        q = {"text": "", self._secondary_key: None}
        q.update(date_from_text="", date_to_text="", amount_from_text="", amount_to_text="")
        if self.primary_box is not None:
            q[self._primary_key] = None
        return q

    def set_options(self, primary: Optional[list[tuple[int, str]]],
                    secondary: list[tuple[str, str]]) -> bool:
        """Reload dropdown items while preserving the active selection by ID.

        Returns True if a previously selected primary ID no longer exists (resetting the dropdown
        to `'All'` so the caller knows to drop that filter). Always returns False without a primary box.
        """
        lost = False
        if self.primary_box is not None:
            current = self._primary_selected()
            self._primary_ids = {name: pid for pid, name in (primary or [])}
            self.primary_box.configure(values=[self._primary_all, *self._primary_ids])
            name = next((n for n, pid in self._primary_ids.items() if pid == current),
                        self._primary_all)
            self.primary_box.set(name)
            lost = current is not None and name == self._primary_all

        self._secondary_codes = {label: code for code, label in secondary}
        self.secondary_box.configure(values=[self._secondary_all, *self._secondary_codes])
        if self.secondary_box.get() not in self._secondary_codes:
            self.secondary_box.set(self._secondary_all)
        self._refresh_toggle()
        return lost

    # ---------- Internals ----------
    def _do_apply(self) -> None:
        self._refresh_toggle()
        self._on_apply()

    def _do_clear(self) -> None:
        self.search.delete(0, "end")
        for e in (self.date_from, self.date_to):
            e.clear()
        for e in (self.amount_from, self.amount_to):
            e.delete(0, "end")
        if self.primary_box is not None:
            self.primary_box.set(self._primary_all)
        self.secondary_box.set(self._secondary_all)
        self._refresh_toggle()
        self._on_clear()

    def _toggle_advanced(self) -> None:
        self._expanded = not self._expanded
        if self._expanded:
            self.advanced.grid()
            self.update_idletasks()                           # ensure geometry is current before measuring width
            self._relayout()
        else:
            self.advanced.grid_remove()
        self._refresh_toggle()

    def _refresh_toggle(self) -> None:
        """Update the `Filters` button badge with the count of active advanced filter groups
        (date range and amount range count as at most 1 each)."""
        dates = bool(self.date_from.get().strip() or self.date_to.get().strip())
        amounts = bool(self.amount_from.get().strip() or self.amount_to.get().strip())
        n = sum([self._primary_selected() is not None,
                 self._secondary_codes.get(self.secondary_box.get()) is not None, dates, amounts])
        arrow = "▴" if self._expanded else "▾"
        self.toggle_btn.configure(
            text=(t("filter.toggle_count", n=n, arrow=arrow) if n
                  else t("filter.toggle", arrow=arrow))
        )
