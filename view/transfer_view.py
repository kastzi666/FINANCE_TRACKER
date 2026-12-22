"""Transfers tab: wallet-to-wallet transfer form and paginated, filterable transfer history."""
from datetime import date
from typing import Optional

import customtkinter as ctk

from services.i18n import t
from view import theme
from view.history_view import HistoryView
from view.widgets import (DateEntry, EuroEntry, FormError, WalletPicker,
                          call_with_confirmation, handle_save_result, notify_result,
                          show_message, show_toast)
from view.widgets.tooltip import Tooltip
from view.widgets.utils import btn_width


class TransferView(HistoryView):
    """View for recording, editing, filtering, and exporting transfers between tracked wallets."""

    title_key = "nav.transfers"
    export_name = "transfers"
    COLUMN_SPECS = [
        ("date",        "common.date",       100, "w", False, 100),
        ("from_wallet", "transfer.col_from", 180, "w", True,  130),
        ("to_wallet",   "transfer.col_to",   180, "w", True,  130),
        ("amount",      "common.amount",     150, "e", False, 150),
        ("comment",     "common.comment",    250, "w", True,  120),
    ]
    SORT_KEY_MAP = {"from_wallet": "from", "to_wallet": "to"}

    def build(self) -> None:
        self._editing_id: Optional[int] = None
        self._init_history_state()
        self.body.grid_columnconfigure(0, weight=1)
        self.body.grid_rowconfigure(1, weight=1)
        self._build_form()
        self._build_history()

    def _build_form(self) -> None:
        card = ctk.CTkFrame(self.body, corner_radius=theme.RADIUS, fg_color=theme.CARD)
        card.grid(row=0, column=0, sticky="ew", pady=(0, 16))
        card.grid_columnconfigure(0, weight=0)
        card.grid_columnconfigure((1, 2), weight=1, uniform="transfer_wallets")
        self.form_title = ctk.CTkLabel(
            card, text=t("transfer.title_new"), anchor="w",
            font=theme.font(16, "bold"), text_color=theme.TEXT,
        )
        self.form_title.grid(row=0, column=0, columnspan=2, sticky="w", padx=20, pady=(12, 4))
        actions = ctk.CTkFrame(card, fg_color="transparent")
        actions.grid(row=0, column=2, sticky="e", padx=20, pady=(12, 4))
        save_w = max(
            btn_width(t("common.save"), min_w=120),
            btn_width(t("common.update"), min_w=120),
        )
        clear_w = max(
            btn_width(t("common.clear"), min_w=104),
            btn_width(t("common.cancel"), min_w=104),
        )
        self.save_btn = ctk.CTkButton(
            actions, text=t("common.save"), width=save_w,
            fg_color=theme.ACCENT, hover_color=theme.ACCENT_HOVER,
            text_color=theme.ON_ACCENT,
            command=self._save,
        )
        self.save_btn.grid(row=0, column=0, padx=(0, 8))
        Tooltip(self.save_btn, t("common.save_shortcut"))
        self.clear_btn = ctk.CTkButton(
            actions, text=t("common.clear"), width=clear_w,
            fg_color=theme.CARD_ALT, hover_color=theme.HOVER,
            text_color=theme.TEXT, command=self._clear,
        )
        self.clear_btn.grid(row=0, column=1)

        ctk.CTkLabel(card, text=t("common.date"), text_color=theme.TEXT_MUTED
                     ).grid(row=1, column=0, sticky="w", padx=20)
        self.date = DateEntry(card)
        self.date.grid(row=2, column=0, sticky="w", padx=20, pady=(2, 12))
        ctk.CTkLabel(card, text=t("transfer.from_wallet"), text_color=theme.TEXT_MUTED
                     ).grid(row=1, column=1, sticky="w", padx=20)
        ctk.CTkLabel(card, text=t("transfer.to_wallet"), text_color=theme.TEXT_MUTED
                     ).grid(row=1, column=2, sticky="w", padx=20)
        info = self.app.transfers.get_form_data()
        self.from_picker = WalletPicker(card, info["wallets"])
        self.from_picker.grid(row=2, column=1, sticky="ew", padx=20, pady=(2, 12))
        self.to_picker = WalletPicker(card, info["wallets"])
        self.to_picker.grid(row=2, column=2, sticky="ew", padx=20, pady=(2, 12))
        ctk.CTkLabel(card, text=t("common.amount"), text_color=theme.TEXT_MUTED
                     ).grid(row=3, column=0, sticky="w", padx=20)
        self.amount = EuroEntry(card)
        self.amount.grid(row=4, column=0, sticky="w", padx=20, pady=(2, 12))
        ctk.CTkLabel(card, text=t("common.comment"), text_color=theme.TEXT_MUTED
                     ).grid(row=3, column=1, sticky="w", padx=20)
        self.comment = ctk.CTkEntry(card, placeholder_text=t("common.optional"))
        self.comment.grid(row=4, column=1, columnspan=2, sticky="ew", padx=20, pady=(2, 12))

        self.form_error = FormError(card)
        self.form_error.grid(row=5, column=0, columnspan=3, sticky="ew", padx=20, pady=(0, 10))
        self.form_error.clear()

    def _build_history(self) -> None:
        all_lbl = t("transfer.all_wallets")
        super()._build_history(
            title=t("transfer.history_title"),
            search_placeholder=t("transfer.search_placeholder"),
            primary_all=all_lbl,
            primary_key="from_wallet_id",
            secondary_all=all_lbl,
            secondary_key="to_wallet_id")

    def _history_filter_options(self) -> tuple:
        wallets = self.app.transfers.get_form_data()["wallets"]
        return wallets, wallets

    def _history_controller(self):
        return self.app.transfers

    def _history_row_values(self, row: dict) -> tuple:
        return row["date"], row["from_wallet"], row["to_wallet"], row["amount"], row["comment"]

    def _history_export_rows(self, rows: list[dict]) -> list[dict]:
        return []

    def _history_export_transfers(self, rows: list[dict]) -> list[dict]:
        return [{
            "date": row["date"],
            "from_wallet": row["from_wallet"],
            "to_wallet": row["to_wallet"],
            "amount": row["amount"] / 100,
            "comment": row["comment"] or "",
        } for row in rows]

    @property
    def _history_empty_messages(self) -> tuple[str, str]:
        return t("transfer.empty_filtered"), t("transfer.empty_all")

    def _save(self) -> None:
        if hasattr(self, "form_error"):
            self.form_error.clear()
        self.date.commit()
        from_id = self.from_picker.get()
        to_id = self.to_picker.get()
        if from_id and from_id == to_id:
            self.form_error.show(t("transfer.same_wallet_msg"))
            return
        res = call_with_confirmation(
            self, lambda **c: self.app.transfers.save(
                self.date.get(), from_id, to_id, self.amount.get(),
                self.comment.get(), transfer_id=self._editing_id, **c))
        if res is not None and handle_save_result(self, res, self.form_error):
            self._clear()

    def _set_editing(self, transfer_id: Optional[int]) -> None:
        self._editing_id = transfer_id
        editing = transfer_id is not None
        self.form_title.configure(
            text=t("transfer.title_edit") if editing else t("transfer.title_new")
        )
        self.save_btn.configure(text=t("common.update") if editing else t("common.save"))
        self.clear_btn.configure(text=t("common.cancel") if editing else t("common.clear"))
        if hasattr(self, "history"):
            self.history.highlight(self._editing_id)

    def _clear(self) -> None:
        if hasattr(self, "form_error"):
            self.form_error.clear()
        self._set_editing(None)
        self.date.reset_today()
        self.amount.clear()
        self.comment.delete(0, "end")

    def _reset_form(self, full: bool = True) -> None:
        """Shared `HistoryView` reset hook (`Esc` or deletion of the record currently being edited)."""
        self._clear()

    def _start_edit(self, transfer_id: int) -> None:
        if hasattr(self, "form_error"):
            self.form_error.clear()
        row = self.app.transfers.get(transfer_id)
        if row is None:
            return
        self._set_editing(transfer_id)
        self.date.set_date(date.fromisoformat(row["date"]))
        self.from_picker.set(row["from_wallet_id"])
        self.to_picker.set(row["to_wallet_id"])
        self.amount.set(row["amount"])
        self.comment.delete(0, "end")
        self.comment.insert(0, row["comment"])

    def _delete(self, transfer_id: int) -> None:
        """Delete `transfer_id` immediately (still confirming negative balance) and offer an 8s Undo toast."""
        res = call_with_confirmation(
            self, lambda **c: self.app.transfers.delete(transfer_id, **c))
        if res is not None and notify_result(self, res):
            snapshot = res.data
            show_toast(self, t("transfer.msg_deleted"), "success", 8000,
                       t("common.undo"),
                       lambda: notify_result(self, self.app.restore_deleted(snapshot)))

    def _repeat(self, transfer_id: int) -> None:
        """Pre-fill a new transfer entry with today's date from `transfer_id` without entering edit mode."""
        row = self.app.transfers.get(transfer_id)
        if row is None:
            show_message(self, t("history.entry_missing_msg"), t("common.warning"), "warning")
            self.refresh_now()
            return
        self._clear()
        self.from_picker.set(row["from_wallet_id"])
        self.to_picker.set(row["to_wallet_id"])
        self.amount.set(row["amount"])
        if row["comment"]:
            self.comment.insert(0, row["comment"])
        self.amount.focus()
