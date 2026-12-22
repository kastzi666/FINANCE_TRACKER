"""Modal crash/unexpected-error dialog showing a concise error summary and an Open Logs button."""
from __future__ import annotations

from typing import Callable, Optional

import customtkinter as ctk

from services.i18n import t
from view import theme
from view.widgets.popups import _Dialog, show_message
from view.widgets.utils import btn_width

MAX_DETAIL = 300           # max summary characters displayed inline (full traceback is written to app.log)


class ErrorDialog(_Dialog):
    """Modal dialog reporting an unhandled UI exception with quick access to the log directory."""

    def __init__(self, parent, detail: str, open_logs: Callable[[], bool],
                 on_close: Optional[Callable[[], None]] = None):
        super().__init__(parent, t("err_dlg.title"))
        self._open_logs = open_logs
        self._on_close = on_close
        self._header("error", t("err_dlg.message"))

        if len(detail) > MAX_DETAIL:
            detail = detail[:MAX_DETAIL - 1] + "…"
        box = ctk.CTkFrame(self, fg_color=theme.CARD_ALT, corner_radius=8)
        box.pack(padx=24, pady=(0, 12), fill="x")
        ctk.CTkLabel(box, text=detail, wraplength=400, justify="left", anchor="w",
                     font=theme.font(12), text_color=theme.TEXT_MUTED
                     ).pack(padx=12, pady=10, anchor="w")

        row = ctk.CTkFrame(self, fg_color="transparent")
        row.pack(pady=(4, 20))
        open_txt = t("err_dlg.open_logs")
        ctk.CTkButton(row, text=open_txt, width=btn_width(open_txt, min_w=170), height=34,
                      corner_radius=8, fg_color=theme.CARD_ALT, hover_color=theme.HOVER,
                      text_color=theme.TEXT, command=self._open).grid(row=0, column=0, padx=6)
        ctk.CTkButton(row, text="OK", width=btn_width("OK", min_w=110), height=34, corner_radius=8,
                      fg_color=theme.DANGER_SOLID, hover_color=theme.DANGER_SOLID_HOVER,
                      text_color=theme.ON_DANGER,
                      command=self._cancel).grid(row=0, column=1, padx=6)
        self.bind("<Return>", lambda e: self._cancel())

    def _open(self) -> None:
        if not self._open_logs():
            show_message(self, t("err_dlg.open_logs_failed"), t("common.warning"), "warning")

    def _cancel(self) -> None:
        cb, self._on_close = self._on_close, None        # guard so on_close callback runs at most once
        self.destroy()
        if cb:
            cb()


def open_error_dialog(parent, detail: str, open_logs: Callable[[], bool],
                      on_close: Optional[Callable[[], None]] = None) -> None:
    """Present `ErrorDialog` non-blockingly and invoke `on_close()` when dismissed."""
    ErrorDialog(parent, detail, open_logs, on_close).present()