"""Responsive wallet selector displaying radio buttons (up to 8 wallets) or a readonly combobox (> 8 wallets)."""
from typing import Callable, Optional

import customtkinter as ctk

from view import theme


class WalletPicker(ctk.CTkFrame):
    """Wallet radio/combobox picker that reflows and switches to a combobox after 8 choices."""

    def __init__(self, master, wallets: list[tuple[str, str]], *,
                 on_change: Optional[Callable[[str], None]] = None,
                 selected: Optional[str] = None,
                 columns: int = 3):
        super().__init__(master, fg_color="transparent")
        self._wallets = wallets
        self._on_change = on_change
        self._max_columns = max(1, columns)
        self._active_cols: Optional[int] = None
        self._var = ctk.StringVar()
        self._radios: list[ctk.CTkRadioButton] = []
        self._combo: Optional[ctk.CTkComboBox] = None
        self.bind("<Configure>", self._on_configure, add="+")
        self.set_wallets(wallets, selected)

    def set_wallets(self, wallets: list[tuple[str, str]],
                    selected: Optional[str] = None) -> None:
        self._wallets = wallets
        for child in self.winfo_children():
            child.destroy()
        self._radios = []
        self._active_cols = None
        ids = [wallet_id for wallet_id, _ in wallets]
        labels = {wallet_id: name for wallet_id, name in wallets}
        value = selected if selected in ids else (ids[0] if ids else "")
        self._var.set(value)
        if len(wallets) > 8:
            self._combo = ctk.CTkComboBox(
                self, values=[labels[i] for i in ids], width=220, height=36,
                state="readonly",
                command=lambda name: self._select_name(name))
            self._combo.grid(row=0, column=0, sticky="w")
            if value:
                self._combo.set(labels[value])
            return
        self._combo = None
        for wallet_id, name in wallets:
            radio = ctk.CTkRadioButton(
                self, text=name, variable=self._var, value=wallet_id,
                command=self._changed, font=theme.font(13))
            self._radios.append(radio)
        self._grid_radios(self._choose_columns(self.winfo_width()))

    def _choose_columns(self, avail_w: int) -> int:
        if not self._radios:
            return self._max_columns
        upper = min(self._max_columns, len(self._radios))
        if avail_w <= 1:
            return upper
        req_widths = [max(r.winfo_reqwidth(), 60) for r in self._radios]
        for cols in range(upper, 1, -1):
            col_widths = [0] * cols
            for idx, rw in enumerate(req_widths):
                col = idx % cols
                col_widths[col] = max(col_widths[col], rw)
            needed = sum(col_widths) + 16 * (cols - 1)
            if needed <= avail_w:
                return cols
        return 1

    def _grid_radios(self, cols: int) -> None:
        if self._active_cols == cols:
            return
        self._active_cols = cols
        for index, radio in enumerate(self._radios):
            col = index % cols
            pad_right = 16 if col < cols - 1 else 0
            radio.grid(row=index // cols, column=col, sticky="w",
                       padx=(0, pad_right), pady=2)

    def _on_configure(self, event=None) -> None:
        if self._combo is not None or not self._radios:
            return
        width = event.width if event is not None else self.winfo_width()
        if width > 1:
            self._grid_radios(self._choose_columns(width))

    def _select_name(self, name: str) -> None:
        for wallet_id, label in self._wallets:
            if label == name:
                self._var.set(wallet_id)
                self._changed()
                return

    def _changed(self) -> None:
        if self._on_change:
            self._on_change(self._var.get())

    def get(self) -> str:
        return self._var.get()

    def set(self, wallet_id: str) -> None:
        if wallet_id in {i for i, _ in self._wallets}:
            self._var.set(wallet_id)
            if self._combo is not None:
                label = next(name for i, name in self._wallets if i == wallet_id)
                self._combo.set(label)
