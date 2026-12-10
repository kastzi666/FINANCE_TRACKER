"""Pagination bar (`« ‹ Previous | Page X / N | Next › »`), hidden automatically when `pages <= 1`."""
from __future__ import annotations

from typing import Callable

import customtkinter as ctk

from services.i18n import t
from view import theme
from view.widgets.utils import btn_width


class Pager(ctk.CTkFrame):
    """Compact page-navigation strip clamping page transitions into `[1, pages]`."""

    def __init__(self, master, on_page: Callable[[int], None]):
        super().__init__(master, fg_color="transparent")
        self._on_page = on_page                           # callback(page) notifying the owning view
        self._page = self._pages = 1
        prev_txt = t("pager.prev")
        next_txt = t("pager.next")
        self.first_btn = self._nav_button("«", 0, 36, lambda: self._go(1))
        self.prev_btn = self._nav_button(prev_txt, 1, btn_width(prev_txt, min_w=110),
                                         lambda: self._go(self._page - 1))
        self.label = ctk.CTkLabel(self, text="", width=136, font=theme.font(13),
                                  text_color=theme.TEXT_MUTED)
        self.label.grid(row=0, column=2, padx=6)
        self.next_btn = self._nav_button(next_txt, 3, btn_width(next_txt, min_w=110),
                                         lambda: self._go(self._page + 1))
        self.last_btn = self._nav_button("»", 4, 36, lambda: self._go(self._pages))

    def _nav_button(self, text: str, col: int, width: int, command) -> ctk.CTkButton:
        btn = ctk.CTkButton(self, text=text, width=width, height=28, corner_radius=8,
                            fg_color=theme.CARD_ALT, hover_color=theme.HOVER,
                            text_color=theme.TEXT, command=command)
        btn.grid(row=0, column=col, padx=3)
        return btn

    def _go(self, page: int) -> None:
        """Clamp `page` into `[1, _pages]` and invoke `_on_page`."""
        self._on_page(max(1, min(page, self._pages)))

    def update_state(self, page: int, pages: int) -> None:
        """Refresh page indicator and button enabled states (auto-hides when `pages <= 1`)."""
        self._page, self._pages = page, pages
        if pages <= 1:
            self.grid_remove()                            # single page -> hide pagination controls
            return
        self.grid()
        self.label.configure(text=t("pager.page_of", page=page, pages=pages))
        for b in (self.first_btn, self.prev_btn):
            b.configure(state="disabled" if page <= 1 else "normal")
        for b in (self.next_btn, self.last_btn):
            b.configure(state="disabled" if page >= pages else "normal")
