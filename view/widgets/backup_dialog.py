"""Modal backup management dialog: lists SQLite snapshots, creates manual backups, deletes, restores,
and manages the active backup folder."""
from __future__ import annotations

import os
import subprocess
import sys
import tkinter as tk
from pathlib import Path
from tkinter import filedialog
from typing import Callable

import customtkinter as ctk

from controller.common import Result
from services.i18n import t
from view import theme
from view.widgets.popups import _Dialog, ask_confirm, notify_result, show_message
from view.widgets.utils import btn_width


class BackupDialog(_Dialog):
    """Modal dialog listing database backups and exposing create, restore, delete, and folder actions."""

    def __init__(self, parent, app, on_restored: Callable[[Result], None]):
        super().__init__(parent, t("backup.title"))
        self._app = app                              # AppController
        self._on_restored = on_restored              # callback invoked with Result after a successful restore
        self._var = ctk.StringVar(value="")          # selected backup filename

        body = ctk.CTkFrame(self, fg_color="transparent")
        body.pack(padx=24, pady=(20, 8), fill="x")
        ctk.CTkLabel(body, text=t("backup.title"), anchor="w", font=theme.font(16, "bold"),
                     text_color=theme.TEXT).pack(anchor="w")

        policy = self._app.get_backup_policy()
        ctk.CTkLabel(
            body,
            anchor="w",
            justify="left",
            wraplength=560,
            font=theme.font(12),
            text_color=theme.TEXT_MUTED,
            text=t(
                "backup.subtitle",
                keep=policy["auto_keep"],
                manual_keep=policy["manual_keep"],
                safety_keep=policy["safety_keep"],
            ),
        ).pack(anchor="w", pady=(4, 10))

        self._folder_lbl = ctk.CTkLabel(
            body,
            text=t("backup.folder_line", folder=self._app.get_backup_folder()),
            anchor="w",
            justify="left",
            wraplength=560,
            text_color=theme.TEXT_MUTED,
            font=theme.font(11),
        )
        self._folder_lbl.pack(anchor="w", pady=(0, 2))
        ctk.CTkLabel(
            body,
            text=t("backup.folder_move_note"),
            anchor="w",
            justify="left",
            wraplength=560,
            text_color=theme.TEXT_MUTED,
            font=theme.font(11),
        ).pack(anchor="w", pady=(0, 8))

        self._list = ctk.CTkScrollableFrame(body, width=560, height=230, corner_radius=theme.RADIUS,
                                            fg_color=theme.CARD_ALT)
        self._list.pack(fill="x")

        row = ctk.CTkFrame(self, fg_color="transparent")
        row.pack(padx=24, pady=(10, 20))

        create_txt = t("backup.create_now")
        restore_txt = t("backup.restore_selected")
        restore_file_txt = t("backup.restore_from_file")
        delete_txt = t("backup.delete_selected")
        open_txt = t("backup.open_folder")
        change_dir_txt = t("backup.change_folder")
        default_dir_txt = t("backup.use_default_folder")
        close_txt = t("common.close")

        col_w = max(
            btn_width(lbl, min_w=175)
            for lbl in (
                create_txt,
                restore_txt,
                restore_file_txt,
                delete_txt,
                open_txt,
                change_dir_txt,
                default_dir_txt,
            )
        )

        # Row 0: primary snapshot actions
        ctk.CTkButton(row, text=create_txt, width=col_w, height=34, corner_radius=8,
                      fg_color=theme.ACCENT, hover_color=theme.ACCENT_HOVER,
                      text_color=theme.ON_ACCENT,
                      command=self._create).grid(row=0, column=0, padx=6)
        ctk.CTkButton(row, text=restore_txt, width=col_w, height=34, corner_radius=8,
                      fg_color=theme.DANGER_SOLID, hover_color=theme.DANGER_SOLID_HOVER,
                      text_color=theme.ON_DANGER,
                      command=self._restore).grid(row=0, column=1, padx=6)
        ctk.CTkButton(row, text=restore_file_txt, width=col_w, height=34, corner_radius=8,
                      fg_color=theme.CARD_ALT, hover_color=theme.HOVER, text_color=theme.TEXT,
                      command=self._restore_from_file).grid(row=0, column=2, padx=6)

        # Row 1: management & folder actions
        ctk.CTkButton(row, text=delete_txt, width=col_w, height=34, corner_radius=8,
                      fg_color=theme.CARD_ALT, hover_color=theme.HOVER, text_color=theme.TEXT,
                      command=self._delete).grid(row=1, column=0, padx=6, pady=(8, 0))
        ctk.CTkButton(row, text=open_txt, width=col_w, height=34, corner_radius=8,
                      fg_color=theme.CARD_ALT, hover_color=theme.HOVER, text_color=theme.TEXT,
                      command=self._open_folder).grid(row=1, column=1, padx=6, pady=(8, 0))
        ctk.CTkButton(row, text=change_dir_txt, width=col_w, height=34, corner_radius=8,
                      fg_color=theme.CARD_ALT, hover_color=theme.HOVER, text_color=theme.TEXT,
                      command=self._change_folder).grid(row=1, column=2, padx=6, pady=(8, 0))

        # Row 2: reset folder & close
        self._default_folder_btn = ctk.CTkButton(
            row, text=default_dir_txt, width=col_w, height=34, corner_radius=8,
            fg_color=theme.CARD_ALT, hover_color=theme.HOVER, text_color=theme.TEXT,
            command=self._use_default_folder,
        )
        self._default_folder_btn.grid(row=2, column=0, padx=6, pady=(8, 0))
        ctk.CTkButton(row, text=close_txt, width=col_w, height=34, corner_radius=8,
                      fg_color=theme.CARD_ALT, hover_color=theme.HOVER, text_color=theme.TEXT,
                      command=self._cancel).grid(row=2, column=2, padx=6, pady=(8, 0))

        self._sync_folder_display()
        self._reload()

    # ---------- Backup list & folder state ----------
    def _sync_folder_display(self) -> None:
        """Refresh the displayed backup folder label and default-folder reset button state."""
        self._folder_lbl.configure(text=t("backup.folder_line", folder=self._app.get_backup_folder()))
        state = "normal" if self._app.is_custom_backup_folder() else "disabled"
        self._default_folder_btn.configure(state=state)

    def _reload(self) -> None:
        """Populate the backup list from the active folder with no radio button pre-selected."""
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
        self._sync_folder_display()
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
        folder = self._app.get_backup_folder()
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

    def _change_folder(self) -> None:
        """Prompt for a custom backup directory, validate writability, and reload the backup list."""
        current = self._app.get_backup_folder()
        chosen = filedialog.askdirectory(
            parent=self,
            title=t("backup.choose_folder_title"),
            initialdir=str(current if current.is_dir() else current.parent),
        )
        self._regrab()
        if not chosen:
            return
        res = self._app.settings.set_backup_dir(chosen)
        notify_result(self, res)
        self._regrab()
        if res.ok:
            self._sync_folder_display()
            self._reload()

    def _use_default_folder(self) -> None:
        """Reset `backup_dir` back to the default `<data_dir>/backups` folder."""
        res = self._app.settings.set_backup_dir("")
        notify_result(self, res)
        self._regrab()
        if res.ok:
            self._sync_folder_display()
            self._reload()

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

    def _restore_from_file(self) -> None:
        """Pick an arbitrary `.db` backup file from disk, confirm, and restore it."""
        chosen = filedialog.askopenfilename(
            parent=self,
            title=t("backup.restore_file_title"),
            filetypes=[
                (t("backup.filetype_db"), "*.db"),
                (t("csv_dlg.filetype_all"), "*.*"),
            ],
        )
        self._regrab()
        if not chosen:
            return
        name = Path(chosen).name
        confirmed = ask_confirm(
            self, t("backup.restore_confirm", name=name),
            title=t("backup.restore_title"), confirm_text=t("backup.restore_btn"))
        self._regrab()
        if not confirmed:
            return
        res = self._app.restore_backup_from_path(chosen)
        if res.ok:
            self.destroy()
            self._on_restored(res)
        else:
            notify_result(self, res)

    def _regrab(self) -> None:
        """Re-acquire the modal grab after a nested confirmation or file dialog closes."""
        if self.winfo_exists():
            try:
                self.grab_set()
            except tk.TclError:
                pass


def open_backup_dialog(parent, app, on_restored: Callable[[Result], None]) -> None:
    """Present `BackupDialog` non-blockingly and run `on_restored(result)` if a backup is restored."""
    BackupDialog(parent, app, on_restored).present()