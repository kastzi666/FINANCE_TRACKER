"""Delayed hover tooltip widget clamped within visible screen boundaries."""
import tkinter as tk
from typing import Optional

import customtkinter as ctk

from view import theme


class Tooltip:
    """Borderless `tk.Toplevel` tooltip appearing after `delay_ms` below or to the right of `widget`."""

    def __init__(self, widget, text: str, delay_ms: int = 500, side: str = "bottom"):
        if side not in ("bottom", "right"):
            raise ValueError(f"Unsupported tooltip side: {side!r}")
        self.widget = widget
        self.text = text
        self.delay_ms = delay_ms
        self.side = side
        self.tip: Optional[tk.Toplevel] = None
        self._label: Optional[ctk.CTkLabel] = None
        self.after_id: Optional[str] = None
        widget.bind("<Enter>", lambda e: self.schedule(), add="+")
        widget.bind("<Leave>", lambda e: self.hide(), add="+")
        widget.bind("<ButtonPress>", lambda e: self.hide(), add="+")

    def set_text(self, text: str) -> None:
        self.text = text
        if self._label is not None and self.tip is not None and self.tip.winfo_exists():
            self._label.configure(text=text)

    def schedule(self) -> None:
        self.hide()
        if self.text:
            self.after_id = self.widget.after(self.delay_ms, self.show)

    def show(self) -> None:
        if self.tip is not None or not self.text or not self.widget.winfo_exists():
            return
        self.tip = tk.Toplevel(self.widget)
        self.tip.wm_overrideredirect(True)
        self._label = ctk.CTkLabel(self.tip, text=self.text, corner_radius=6,
                                   fg_color=theme.CARD_ALT, text_color=theme.TEXT,
                                   font=theme.font(12))
        self._label.pack(ipadx=8, ipady=5)
        self.tip.update_idletasks()
        tw, th = self.tip.winfo_reqwidth(), self.tip.winfo_reqheight()
        sw, sh = self.tip.winfo_screenwidth(), self.tip.winfo_screenheight()
        if self.side == "right":
            x = self.widget.winfo_rootx() + self.widget.winfo_width() + 8
            y = self.widget.winfo_rooty() + max(0, (self.widget.winfo_height() - th) // 2)
        else:
            x = self.widget.winfo_rootx() + 12
            y = self.widget.winfo_rooty() + self.widget.winfo_height() + 6
        x = max(0, min(x, sw - tw - 4))
        y = max(0, min(y, sh - th - 4))
        self.tip.wm_geometry(f"+{x}+{y}")

    def hide(self) -> None:
        if self.after_id is not None:
            try:
                self.widget.after_cancel(self.after_id)
            except tk.TclError:
                pass
            self.after_id = None
        if self.tip is not None:
            self.tip.destroy()
            self.tip = None
            self._label = None
