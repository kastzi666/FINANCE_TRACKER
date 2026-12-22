"""Inline form validation error label hidden via `grid_remove()` until an error is shown."""
from __future__ import annotations

import customtkinter as ctk

from view import theme


class FormError(ctk.CTkLabel):
    """Single-line muted-red validation label that occupies zero height when cleared.

    Callers grid this widget once in a dedicated bottom row of a form card, then immediately
    call `clear()` (which invokes `grid_remove()`, remembering the grid placement without
    causing a layout shift while hidden). Calling `show(message)` restores the grid placement.
    """

    def __init__(self, master, **kwargs):
        kwargs.setdefault("text", "")
        kwargs.setdefault("anchor", "w")
        kwargs.setdefault("justify", "left")
        kwargs.setdefault("font", theme.font(12))
        kwargs.setdefault("text_color", theme.DANGER)
        super().__init__(master, **kwargs)
        self._visible = False

    def show(self, message: str) -> None:
        """Display `message` inline (or hide if blank)."""
        text = (message or "").strip()
        if not text:
            self.clear()
            return
        self.configure(text=text)
        self.grid()
        self._visible = True

    def clear(self) -> None:
        """Hide the label via `grid_remove()` so no empty space remains."""
        self.configure(text="")
        self.grid_remove()
        self._visible = False

    @property
    def is_visible(self) -> bool:
        """Return True when an inline error message is currently displayed."""
        return self._visible
