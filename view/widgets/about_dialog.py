"""Modal About & Diagnostics dialog displaying runtime versions, storage info, and copyable report."""
from __future__ import annotations

import customtkinter as ctk

from services import app_logging
from services.diagnostics import (
    build_diagnostics_report,
    format_file_size,
    mask_home_path,
)
from services.i18n import t
from view import theme
from view.widgets.popups import _Dialog, show_message, show_toast
from view.widgets.utils import btn_width


class AboutDialog(_Dialog):
    """Modal dialog showing app version, environment details, storage folders, and diagnostics export."""

    def __init__(self, parent, app):
        super().__init__(parent, t("about.title"))
        self.app = app
        self._info = self.app.get_diagnostics_info()
        self._build_body()

    def _build_body(self) -> None:
        outer = ctk.CTkFrame(self, fg_color="transparent")
        outer.pack(fill="both", expand=True, padx=24, pady=20)
        outer.grid_columnconfigure(0, weight=1)

        ctk.CTkLabel(
            outer, text=self._info["app_name"], anchor="w",
            font=theme.font(18, "bold"), text_color=theme.TEXT,
        ).grid(row=0, column=0, sticky="w")
        ctk.CTkLabel(
            outer,
            text=t("about.version_line", version=self._info["app_version"]),
            anchor="w", font=theme.font(13), text_color=theme.TEXT_MUTED,
        ).grid(row=1, column=0, sticky="w", pady=(2, 12))

        card = ctk.CTkFrame(outer, corner_radius=8, fg_color=theme.CARD_ALT)
        card.grid(row=2, column=0, sticky="ew")
        card.grid_columnconfigure(1, weight=1)

        prefs_txt = (
            f"{self._info['language']}  ·  {self._info['theme']}  ·  {self._info['currency']}"
        )
        rows = (
            (t("about.lbl_python"), self._info["python_version"]),
            (t("about.lbl_os"), self._info["os_platform"]),
            (t("about.lbl_ctk"), self._info["ctk_version"]),
            (t("about.lbl_prefs"), prefs_txt),
            (t("about.lbl_schema"), str(self._info["schema_version"])),
            (t("about.lbl_db_size"), format_file_size(self._info["db_size_bytes"])),
            (t("about.lbl_backups"), str(self._info["backup_count"])),
            (t("about.lbl_data_dir"), mask_home_path(self._info["data_dir"])),
            (t("about.lbl_log_dir"), mask_home_path(self._info["log_dir"])),
        )
        for idx, (label, value) in enumerate(rows):
            pad_top = 10 if idx == 0 else 4
            pad_bot = 10 if idx == len(rows) - 1 else 4
            ctk.CTkLabel(
                card, text=label, anchor="w", font=theme.font(12, "bold"),
                text_color=theme.TEXT_MUTED,
            ).grid(row=idx, column=0, sticky="nw", padx=(14, 16), pady=(pad_top, pad_bot))
            ctk.CTkLabel(
                card, text=value, anchor="w", justify="left", wraplength=360,
                font=theme.font(12), text_color=theme.TEXT,
            ).grid(row=idx, column=1, sticky="w", padx=(0, 14), pady=(pad_top, pad_bot))

        ctk.CTkLabel(
            outer, text=t("about.privacy_note"), anchor="w", justify="left", wraplength=540,
            font=theme.font(11), text_color=theme.TEXT_MUTED,
        ).grid(row=3, column=0, sticky="ew", pady=(10, 12))

        actions = ctk.CTkFrame(outer, fg_color="transparent")
        actions.grid(row=4, column=0, sticky="ew")

        copy_txt = t("about.copy_btn")
        self.copy_btn = ctk.CTkButton(
            actions, text=copy_txt,
            width=btn_width(copy_txt, font=theme.font(13, "bold"), min_w=150),
            height=34, corner_radius=8, font=theme.font(13, "bold"),
            fg_color=theme.ACCENT, hover_color=theme.ACCENT_HOVER,
            text_color=theme.ON_ACCENT, command=self._copy_diagnostics,
        )
        self.copy_btn.grid(row=0, column=0, padx=(0, 8))

        data_txt = t("about.open_data_btn")
        self.open_data_btn = ctk.CTkButton(
            actions, text=data_txt, width=btn_width(data_txt, min_w=135),
            height=34, corner_radius=8, fg_color=theme.CARD_ALT,
            hover_color=theme.HOVER, text_color=theme.TEXT,
            command=self._open_data_folder,
        )
        self.open_data_btn.grid(row=0, column=1, padx=(0, 8))

        logs_txt = t("about.open_logs_btn")
        self.open_logs_btn = ctk.CTkButton(
            actions, text=logs_txt, width=btn_width(logs_txt, min_w=135),
            height=34, corner_radius=8, fg_color=theme.CARD_ALT,
            hover_color=theme.HOVER, text_color=theme.TEXT,
            command=self._open_log_folder,
        )
        self.open_logs_btn.grid(row=0, column=2)

        close_row = ctk.CTkFrame(outer, fg_color="transparent")
        close_row.grid(row=5, column=0, sticky="ew", pady=(10, 0))
        close_row.grid_columnconfigure(0, weight=1)
        close_txt = t("common.close")
        self.close_btn = ctk.CTkButton(
            close_row, text=close_txt, width=btn_width(close_txt, min_w=96),
            height=34, corner_radius=8, fg_color=theme.CARD_ALT,
            hover_color=theme.HOVER, text_color=theme.TEXT,
            command=self._cancel,
        )
        self.close_btn.grid(row=0, column=1, sticky="e")

    def _copy_diagnostics(self) -> None:
        """Copy the privacy-safe plain-text diagnostics report to the system clipboard."""
        report = build_diagnostics_report(self._info)
        self.clipboard_clear()
        self.clipboard_append(report)
        self.update_idletasks()
        show_toast(self._top, t("about.copied_toast"), kind="success", duration_ms=2500)

    def _open_data_folder(self) -> None:
        if not app_logging.open_folder(self._info["data_dir"]):
            show_message(
                self,
                t("backup.open_folder_err", error=self._info["data_dir"]),
                t("common.error"),
                "error",
            )

    def _open_log_folder(self) -> None:
        if not app_logging.open_log_folder():
            show_message(
                self,
                t("backup.open_folder_err", error=self._info["log_dir"]),
                t("common.error"),
                "error",
            )
