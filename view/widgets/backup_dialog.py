"""Modal backup management dialog: lists SQLite snapshots, creates manual backups, deletes, and restores."""
from __future__ import annotations

import tkinter as tk
import os
import sys
import subprocess
from pathlib import Path
from typing import Callable

import customtkinter as ctk

from controller.common import Result
from services.i18n import t
from view import theme
from view.widgets.popups import _Dialog, ask_confirm, notify_result, show_message
from view.widgets.utils import btn_width


class BackupDialog(_Dialog):
    """Modal dialog listing database backups and exposing create, restore, delete, and open-folder actions."""

    def __init__(self, parent, app, on_restored: Callable[[Result], None]):
        super().__init__(parent, t("backup.title"))
        self._app = app                              # AppController
        self._on_restored = on_restored              # callback invoked with Result after a successful restore
        self._var = ctk.StringVar(value="")          # selected backup filename

        body = ctk.CTkFrame(self, fg_color="transparent")
        body.pack(padx=24, pady=(20, 8), fill="x")
        ctk.CTkLabel(body, text=t("backup.title"), anchor="w", font=theme.font(16, "bold"),
                     text_color=theme.TEXT).pack(anchor="w")
        keep = self._app.settings.get_preferences()["backup_retention"]
        ctk.CTkLabel(body, anchor="w", justify="left", wraplength=520, font=theme.font(12),
                     text_color=theme.TEXT_MUTED,
                     text=t("backup.subtitle", keep=keep)
                     ).pack(anchor="w", pady=(4, 12))
        folder = self._app.db.db_path.parent / "backups"
        ctk.CTkLabel(body, text=t("backup.folder_line", folder=folder), anchor="w", wraplength=520,
                     text_color=theme.TEXT_MUTED, font=theme.font(11)).pack(anchor="w", pady=(0, 8))

        self._list = ctk.CTkScrollableFrame(body, width=520, height=260, corner_radius=theme.RADIUS,
                                            fg_color=theme.CARD_ALT)
        self._list.pack(fill="x")

        row = ctk.CTkFrame(self, fg_color="transparent")
        row.pack(pady=(10, 20))
        create_txt = t("backup.create_now")
        restore_txt = t("backup.restore_selected")
        delete_txt = t("backup.delete_selected")
        open_txt = t("backup.open_folder")
        close_txt = t("common.close")
        col_w = max(
            btn_width(create_txt, min_w=190),
            btn_width(restore_txt, min_w=190),
            btn_width(delete_txt, min_w=190),
            btn_width(open_txt, min_w=190),
        )
        ctk.CTkButton(row, text=create_txt, width=col_w, height=34, corner_radius=8,
                      fg_color=theme.ACCENT, hover_color=theme.ACCENT_HOVER,
                      command=self._create).grid(row=0, column=0, padx=6)
        ctk.CTkButton(row, text=restore_txt, width=col_w, height=34, corner_radius=8,
                      fg_color=theme.DANGER, hover_color=theme.DANGER_HOVER,
                      command=self._restore).grid(row=0, column=1, padx=6)
        ctk.CTkButton(row, text=delete_txt, width=col_w, height=34, corner_radius=8,
                      fg_color=theme.CARD_ALT, hover_color=theme.HOVER, text_color=theme.TEXT,
                      command=self._delete).grid(row=1, column=0, padx=6, pady=(8, 0))
        ctk.CTkButton(row, text=open_txt, width=col_w, height=34, corner_radius=8,
                      fg_color=theme.CARD_ALT, hover_color=theme.HOVER, text_color=theme.TEXT,
                      command=self._open_folder).grid(row=1, column=1, padx=6, pady=(8, 0))
        ctk.CTkButton(row, text=close_txt, width=btn_width(close_txt, min_w=110),
                      height=34, corner_radius=8,
                      fg_color=theme.CARD_ALT, hover_color=theme.HOVER, text_color=theme.TEXT,
                      command=self._cancel).grid(row=0, column=2, rowspan=2, padx=6)

        self._reload()

    # ---------- Backup list ----------
    def _reload(self) -> None:
        """Populate the backup list from `backups/` with no radio button pre-selected (prevents accidental restore)."""
        for w in self._list.winfo_children():
            w.destroy()
        self._var.set("")
        backups = self._app.list_backups()
        if not backups:
            ctk.CTkLabel(self._list, text=t("backup.empty"), font=theme.font(14),
                         text_color=theme.TEXT_MUTED).pack(pady=24)
            return
        for b in backups:
            text = f"{b['date_text']}   ·   {b['kind']}   ·   {b['size_text']}"
            ctk.CTkRadioButton(self._list, text=text, variable=self._var, value=b["name"],
                               font=theme.font(14)).pack(anchor="w", padx=12, pady=5)

    # ---------- Actions ----------
    def _create(self) -> None:
        notify_result(self, self._app.create_backup())
        self._reload()

    def _delete(self) -> None:
        name = self._var.get()
        if not name:
            show_message(self, t("backup.select_first_msg"), t("common.warning"), "warning")
            return
        if not ask_confirm(self, t("backup.delete_confirm", name=name),
                           title=t("backup.delete_title")):
            self._regrab()
            return
        self._regrab()
        notify_result(self, self._app.delete_backup(name))
        self._reload()

    def _open_folder(self) -> None:
        folder = self._app.db.db_path.parent / "backups"
        folder.mkdir(parents=True, exist_ok=True)
        try:
            if os.name == "nt":
                os.startfile(str(folder))
            elif sys.platform.startswith("darwin"):
                subprocess.Popen(["open", str(folder)])
            else:
                subprocess.Popen(["xdg-open", str(folder)])
        except Exception as exc:
            show_message(self, t("backup.open_folder_err", error=exc),
                         t("common.error"), "error")

    def _restore(self) -> None:
        name = self._var.get()
        if not name:
            show_message(self, t("backup.select_first_msg"), t("common.warning"), "warning")
            return
        confirmed = ask_confirm(
            self, t("backup.restore_confirm", name=name),
            title=t("backup.restore_title"), confirm_text=t("backup.restore_btn"))
        self._regrab()
        if not confirmed:
            return
        res = self._app.restore_backup(name)
        if res.ok:
            self.destroy()
            self._on_restored(res)                   # MainWindow rebuilds views to reflect restored schema/data
        else:
            notify_result(self, res)

    def _regrab(self) -> None:
        """Re-acquire the modal grab after a nested confirmation dialog closes and releases its own grab."""
        if self.winfo_exists():
            try:
                self.grab_set()
            except tk.TclError:
                pass


def open_backup_dialog(parent, app, on_restored: Callable[[Result], None]) -> None:
    """Present `BackupDialog` non-blockingly and run `on_restored(result)` if a backup is restored."""
    BackupDialog(parent, app, on_restored).present()