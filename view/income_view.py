"""Income tab: entry/edit form (top) and paginated, filterable history Treeview (bottom).

Selecting a row reveals inline edit/repeat/delete actions (`Enter` = edit, `Delete` = delete,
`Ctrl+R` = repeat).
"""
from __future__ import annotations

from datetime import date
from typing import Optional

import customtkinter as ctk

from services.i18n import t
from view import theme
from view.history_view import HistoryView
from view.widgets import (DateEntry, EuroEntry, FormError, ManageSourcesDialog, WalletPicker,
                          call_with_confirmation, handle_save_result, notify_result,
                          show_message, show_toast)
from view.widgets.tooltip import Tooltip
from view.widgets.utils import btn_width


class IncomeView(HistoryView):
    title_key = "nav.income"
    export_name = "income"

    # (key, i18n heading key, width, anchor, stretch, minwidth) -> source stretches to fill extra width
    COLUMN_SPECS = [
        ("date",       "common.date",       100, "w", False, 100),
        ("source",     "income.col_source", 320, "w", True,  160),
        ("amount",     "common.amount",     150, "e", False, 150),
        ("money_type", "common.wallet",     160, "w", False, 160),
    ]
    SORT_KEY_MAP = {"money_type": "wallet"}

    # ==================================================================
    #  Build
    # ==================================================================
    def _last_defaults(self) -> dict:
        defaults = self.app.income.get_last_defaults()
        if isinstance(defaults, dict):
            return defaults
        fallback = getattr(self, "_default_money", "") or (
            self._money_types[0][0] if getattr(self, "_money_types", None) else ""
        )
        return {"money_type": fallback, "source_id": None}

    def build(self) -> None:
        self._editing_id: Optional[int] = None       # None = new-entry mode
        self._source_ids: dict[str, int] = {}        # source display name -> source_id

        form_data = self.app.income.get_form_data()
        self._money_types: list[tuple[str, str]] = form_data["money_types"]   # [(wallet_id, label)]
        defaults = self._last_defaults()
        self._default_money = defaults["money_type"]

        self._init_history_state()

        self.body.grid_columnconfigure(0, weight=1)
        self.body.grid_rowconfigure(1, weight=1)
        self._build_form()
        self._build_history()
        self._load_sources(select_id=defaults["source_id"])

    def _build_form(self) -> None:
        card = ctk.CTkFrame(self.body, corner_radius=theme.RADIUS, fg_color=theme.CARD)
        card.grid(row=0, column=0, sticky="ew", pady=(0, 16))
        card.grid_columnconfigure(1, weight=1)

        self.form_title = ctk.CTkLabel(card, text=t("income.title_new"), anchor="w",
                                       font=theme.font(16, "bold"), text_color=theme.TEXT)
        self.form_title.grid(row=0, column=0, columnspan=2, sticky="w", padx=16, pady=(16, 8))

        def caption(text: str, col: int, row: int = 1) -> None:
            ctk.CTkLabel(card, text=text, anchor="w", font=theme.font(12),
                         text_color=theme.TEXT_MUTED).grid(row=row, column=col, sticky="w", padx=16)

        # --- Row 1: Date | Source + Manage… | Amount ---
        caption(t("common.date"), 0)
        caption(t("income.col_source"), 1)
        caption(t("common.amount"), 2)

        self.date = DateEntry(card)
        self.date.grid(row=2, column=0, sticky="w", padx=16, pady=(2, 12))

        self.source_frame = ctk.CTkFrame(card, fg_color="transparent")
        self.source_frame.grid(row=2, column=1, sticky="ew", padx=16, pady=(2, 12))
        self.source_frame.grid_columnconfigure(0, weight=1)
        self.source_box = ctk.CTkComboBox(self.source_frame, values=[], width=170, height=36,
                                          corner_radius=8, state="readonly")
        self.source_box.grid(row=0, column=0, sticky="ew")
        manage_txt = t("taxonomy.manage_btn")
        self.manage_sources_btn = ctk.CTkButton(
            self.source_frame, text=manage_txt, width=btn_width(manage_txt, min_w=108),
            height=36, corner_radius=8, fg_color=theme.CARD_ALT,
            hover_color=theme.HOVER, text_color=theme.TEXT,
            command=self._open_manage_sources,
        )
        self.manage_sources_btn.grid(row=0, column=1, padx=(8, 0))

        self.amount = EuroEntry(card)
        self.amount.grid(row=2, column=2, sticky="w", padx=16, pady=(2, 12))
        self.amount.entry.bind("<Return>", lambda e: self._save())

        self.no_sources_bar = ctk.CTkFrame(card, fg_color="transparent")
        ctk.CTkLabel(
            self.no_sources_bar, text=t("income.no_sources_hint"), anchor="w",
            font=theme.font(12), text_color=theme.TEXT_MUTED,
        ).grid(row=0, column=0, sticky="w", padx=(0, 10))
        add_src_txt = t("income.add_source_cta_btn")
        self.add_source_cta_btn = ctk.CTkButton(
            self.no_sources_bar, text=add_src_txt,
            width=btn_width(add_src_txt, min_w=120), height=28, corner_radius=8,
            fg_color=theme.ACCENT, hover_color=theme.ACCENT_HOVER,
            text_color=theme.ON_ACCENT, command=self._open_manage_sources,
        )
        self.add_source_cta_btn.grid(row=0, column=1, sticky="w")

        # --- Row 2: Destination wallet ---
        caption(t("common.wallet"), 0, row=4)

        self.money_picker = WalletPicker(
            card, self._money_types, selected=self._default_money)
        self.money_var = ctk.StringVar(value=self._default_money)
        self.money_picker.grid(row=5, column=0, columnspan=3, sticky="w",
                               padx=16, pady=(4, 14))
        if not self._money_types:
            ctk.CTkLabel(self.money_picker, text=t("income.no_wallets_hint"),
                         text_color=theme.TEXT_MUTED).grid(row=0, column=0, sticky="w", padx=(0, 10))
            settings_txt = t("form.go_to_settings_accounts_btn")
            ctk.CTkButton(
                self.money_picker, text=settings_txt,
                width=btn_width(settings_txt, min_w=120), height=28, corner_radius=8,
                fg_color=theme.CARD_ALT, hover_color=theme.HOVER, text_color=theme.TEXT,
                command=self._open_new_wallet,
            ).grid(row=0, column=1, sticky="w")

        self.form_error = FormError(card)
        self.form_error.grid(row=6, column=0, columnspan=3, sticky="ew", padx=16, pady=(0, 10))
        self.form_error.clear()

        actions = ctk.CTkFrame(card, fg_color="transparent")
        actions.grid(row=0, column=2, sticky="e", padx=16, pady=(12, 4))
        save_w = max(
            btn_width(t("common.save"), font=theme.font(14, "bold"), min_w=120),
            btn_width(t("common.update"), font=theme.font(14, "bold"), min_w=120),
        )
        clear_w = max(
            btn_width(t("common.clear"), min_w=104),
            btn_width(t("common.cancel"), min_w=104),
        )
        self.save_btn = ctk.CTkButton(actions, text=t("common.save"), width=save_w, height=38,
                                      corner_radius=10, font=theme.font(14, "bold"),
                                      fg_color=theme.ACCENT, hover_color=theme.ACCENT_HOVER,
                                      text_color=theme.ON_ACCENT,
                                      command=self._save)
        self.save_btn.grid(row=0, column=0, padx=(0, 8))
        Tooltip(self.save_btn, t("common.save_shortcut"))
        self.clear_btn = ctk.CTkButton(actions, text=t("common.clear"), width=clear_w, height=38,
                                       corner_radius=10, fg_color=theme.CARD_ALT,
                                       hover_color=theme.HOVER, text_color=theme.TEXT,
                                       command=lambda: self._reset_form(full=True))
        self.clear_btn.grid(row=0, column=1)

    def _build_history(self) -> None:
        super()._build_history(
            title=t("income.history_title"),
            search_placeholder=t("income.search_placeholder"),
            primary_all=t("income.all_sources"), primary_key="source_id",
            secondary_all=t("income.all_wallets"), secondary_key="money_type")

    # ==================================================================
    #  Data loading
    # ==================================================================
    def _history_filter_options(self) -> tuple:
        self._load_sources()
        data = self.app.income.get_form_data()
        return data["sources"], data["money_types"]

    def _history_controller(self):
        return self.app.income

    def _history_row_values(self, row: dict) -> tuple:
        return row["date"], row["source"], row["amount"], row["money_type"]

    def _history_export_rows(self, rows: list[dict]) -> list[dict]:
        return [{
            "date": row["date"],
            "type": "income",
            "category": None,
            "subcategory": row["source"],
            "amount": row["amount"] / 100,
            "wallet": row["wallet_name"],
            "comment": None,
        } for row in rows]

    @property
    def _history_empty_messages(self) -> tuple[str, str]:
        return t("income.empty_filtered"), t("income.empty_all")

    def _load_sources(self, select_id: Optional[int] = None) -> None:
        sources = self.app.income.get_form_data()["sources"]            # [(id, name)]
        self._source_ids = {name: sid for sid, name in sources}
        names = [name for _, name in sources]
        self.source_box.configure(values=names)

        wanted_id = select_id if select_id is not None else self._selected_source_id()
        if wanted_id is None:
            wanted_id = self._last_defaults()["source_id"]
        chosen = next((n for sid, n in sources if sid == wanted_id), None)
        self.source_box.set(chosen or (names[0] if names else ""))
        if hasattr(self, "no_sources_bar"):
            if sources:
                self.no_sources_bar.grid_remove()
            else:
                self.no_sources_bar.grid(row=3, column=0, columnspan=3, sticky="w", padx=16, pady=(0, 10))

    def _open_new_wallet(self) -> None:
        """Navigate to Settings with the new-account form ready."""
        top = self.winfo_toplevel()
        if hasattr(top, "open_new_wallet"):
            top.open_new_wallet()

    def _selected_source_id(self) -> Optional[int]:
        return self._source_ids.get(self.source_box.get())

    # ==================================================================
    #  Form actions
    # ==================================================================
    def _save(self) -> None:
        if hasattr(self, "form_error"):
            self.form_error.clear()
        self.date.commit()                                   # flush any unblurred date input
        was_edit = self._editing_id is not None
        date_text, source_id = self.date.get(), self._selected_source_id()
        amount_text, money_type = self.amount.get(), self.money_picker.get()
        res = call_with_confirmation(self, lambda **c: self.app.income.save(
            date_text, source_id, amount_text, money_type, income_id=self._editing_id, **c))
        if res is None:                                      # user declined negative-balance confirmation
            return
        if handle_save_result(self, res, self.form_error):
            # New income: retain date, source, and wallet for rapid consecutive entry.
            self._reset_form(full=was_edit)
            if not was_edit:
                self.amount.focus()

    def _open_manage_sources(self) -> None:
        """Open the modal income-source manager and reload the dropdown if anything changed."""
        prev_src = self._selected_source_id()

        def on_close(changed: bool) -> None:
            if changed and self.winfo_exists():
                self._load_sources(select_id=prev_src)

        ManageSourcesDialog(
            self, self.app,
            initial_source_id=prev_src,
            on_close=on_close,
        ).present()

    def _reset_form(self, full: bool = True) -> None:
        """Reset form state (`full=True` restores remembered defaults; `full=False` clears only the amount)."""
        if hasattr(self, "form_error"):
            self.form_error.clear()
        self._set_editing(None)
        self.amount.clear()
        if full:
            defaults = self._last_defaults()
            self._default_money = defaults["money_type"]
            self.date.reset_today()
            if hasattr(self, "money_picker"):
                self.money_picker.set(self._default_money)
            if hasattr(self, "money_var"):
                self.money_var.set(self._default_money)
            if defaults["source_id"] is not None:
                self._load_sources(select_id=defaults["source_id"])

    # ==================================================================
    #  Edit / Delete
    # ==================================================================
    def _start_edit(self, income_id: int) -> None:
        """Populate the form for editing `income_id` (triggered by Treeview `✎` button or `Enter`)."""
        if hasattr(self, "form_error"):
            self.form_error.clear()
        data = self.app.income.get(income_id)
        if data is None:
            show_message(self, t("history.entry_missing_msg"), t("common.warning"), "warning")
            self.refresh_now()
            return
        self.date.set_date(date.fromisoformat(data["date"]))
        self._load_sources(select_id=data["source_id"])
        self.amount.set(data["amount"])
        if hasattr(self, "money_picker"):
            self.money_picker.set(data["money_type"])
        if hasattr(self, "money_var"):
            self.money_var.set(data["money_type"])
        self._set_editing(income_id)
        self.amount.focus()

    def _repeat(self, income_id: int) -> None:
        """Pre-fill a new income entry with today's date from `income_id` without entering edit mode."""
        data = self.app.income.get(income_id)
        if data is None:
            show_message(self, t("history.entry_missing_msg"), t("common.warning"), "warning")
            self.refresh_now()
            return

        self._reset_form(full=True)
        self.amount.set(data["amount"])
        if hasattr(self, "money_picker"):
            self.money_picker.set(data["money_type"])
        if hasattr(self, "money_var"):
            self.money_var.set(data["money_type"])
        self._load_sources(select_id=data["source_id"])
        if self._selected_source_id() != data["source_id"]:
            self.source_box.set("")
            show_message(self, t("income.repeat_missing_source"),
                         t("common.warning"), "warning")
        self.amount.focus()

    def _delete(self, income_id: int) -> None:
        """Delete `income_id` immediately (still confirming negative balance) and offer an 8s Undo toast."""
        res = call_with_confirmation(
            self, lambda **c: self.app.income.delete(income_id, **c))
        if res is not None:
            if notify_result(self, res):
                snapshot = res.data
                show_toast(self, t("history.entry_deleted_toast"), "success", 8000,
                           t("common.undo"),
                           lambda: notify_result(self, self.app.restore_deleted(snapshot)))

    def _set_editing(self, income_id: Optional[int]) -> None:
        self._editing_id = income_id
        editing = expense_editing = income_id is not None
        self.form_title.configure(
            text=t("income.title_edit") if expense_editing else t("income.title_new")
        )
        self.save_btn.configure(text=t("common.update") if editing else t("common.save"))
        self.clear_btn.configure(text=t("common.cancel") if editing else t("common.clear"))
        self._highlight_editing()

    def _highlight_editing(self) -> None:
        self.history.highlight(self._editing_id)
