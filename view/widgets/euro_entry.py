"""Monetary currency input widget with active currency symbol and live regex keystroke validation."""
from __future__ import annotations

import re
from typing import Optional

import customtkinter as ctk

from services.currency import get_position, get_symbol
from view import theme

# Up to 7 integer digits, optional '.' or ',', and up to 2 decimals (allows intermediate typing like "12,")
_VALID = re.compile(r"^\d{0,7}([.,]\d{0,2})?$")


class EuroEntry(ctk.CTkFrame):
    """Right-aligned numeric entry accepting up to 2 decimal places (dot or comma) with the active currency symbol.

    Places the currency symbol on the left for prefix currencies (USD, GBP) and on the right for
    suffix currencies (EUR). Class name is kept for backwards compatibility (`MoneyEntry` is an alias).
    """

    def __init__(self, master, width: int = 130, placeholder: str = "0,00",
                 allow_negative: bool = False):
        super().__init__(master, fg_color="transparent")
        self.allow_negative = allow_negative
        self._var = ctk.StringVar()
        self._last = ""                                   # last valid text snapshot for instant rollback
        self._var.trace_add("write", self._filter)

        self.entry = ctk.CTkEntry(self, textvariable=self._var, width=width, height=36,
                                  corner_radius=8, justify="right", placeholder_text=placeholder)
        self.symbol_label = ctk.CTkLabel(
            self, text=get_symbol(), font=theme.font(16, "bold"), text_color=theme.TEXT_MUTED
        )
        if get_position() == "prefix":
            self.symbol_label.grid(row=0, column=0, padx=(0, 6))
            self.entry.grid(row=0, column=1)
        else:
            self.entry.grid(row=0, column=0)
            self.symbol_label.grid(row=0, column=1, padx=(8, 0))

    def _filter(self, *_):
        """Validate every keystroke/paste; revert immediately to `_last` on invalid characters."""
        value = self._var.get()
        valid = _VALID if not self.allow_negative else re.compile(r"^-?\d{0,7}([.,]\d{0,2})?$")
        if valid.match(value):
            self._last = value
        else:
            self._var.set(self._last)

    # ---------- Public API ----------
    def get(self) -> str:
        """Return raw input text (e.g. `'7,50'`), ready for `controller.common.parse_amount`."""
        return self._var.get()

    def set(self, value: Optional[float]) -> None:
        self._var.set("" if value is None else f"{value:.2f}".replace(".", ","))

    def clear(self) -> None:
        self._var.set("")

    def set_readonly(self, readonly: bool) -> None:
        """Toggle read-only state (used for computed totals such as quantity × fixed unit price)."""
        self.entry.configure(state="disabled" if readonly else "normal")

    def focus(self) -> None:
        self.entry.focus_set()


MoneyEntry = EuroEntry
