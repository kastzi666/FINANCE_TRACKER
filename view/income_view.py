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
from view.widgets import (DateEntry, EuroEntry, IconButton, WalletPicker, ask_confirm,
                          ask_text, call_with_confirmation, notify_result, show_message,
                          show_toast)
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

        # --- Row 1: Date | Source (+ / edit / delete) | Amount ---
        caption(t("common.date"), 0)
        caption(t("income.col_source"), 1)
        caption(t("common.amount"), 2)

        self.date = DateEntry(card)
        self.date.grid(row=2, column=0, sticky="w", padx=16, pady=(2, 12))

        src = ctk.CTkFrame(card, fg_color="transparent")
        src.grid(row=2, column=1, sticky="ew", padx=16, pady=(2, 12))
        src.grid_columnconfigure(0, weight=1)
        self.source_box = ctk.CTkComboBox(src, values=[], width=170, height=36,
                                          corner_radius=8, state="readonly")
        self.source_box.grid(row=0, column=0, sticky="ew")
        ctk.CTkButton(src, text="+", width=36, height=36, corner_radius=8,
                      font=theme.font(18, "bold"), fg_color=theme.ACCENT,
                      hover_color=theme.ACCENT_HOVER,
                      command=self._add_source).grid(row=0, column=1, padx=(6, 0))
        IconButton(src, "✎", self._rename_source).grid(row=0, column=2, padx=(6, 0))
        IconButton(src, "✕", self._delete_source, danger=True).grid(row=0, column=3, padx=(4, 0))

        self.amount = EuroEntry(card)
        self.amount.grid(row=2, column=2, sticky="w", padx=16, pady=(2, 12))
        self.amount.entry.bind("<Return>", lambda e: self._save())

        # --- Row 2: Destination wallet ---
        caption(t("common.wallet"), 0, row=3)

        self.money_picker = WalletPicker(
            card, self._money_types, selected=self._default_money)
        self.money_var = ctk.StringVar(value=self._default_money)
        self.money_picker.grid(row=4, column=0, columnspan=3, sticky="w",
                               padx=16, pady=(4, 18))
        if not self._money_types:
            ctk.CTkLabel(self.money_picker, text=t("income.no_wallets_hint"),
                         text_color=theme.TEXT_MUTED).grid(row=0, column=0, sticky="w")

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

    def _selected_source_id(self) -> Optional[int]:
        return self._source_ids.get(self.source_box.get())

    # ==================================================================
    #  Form actions
    # ==================================================================
    def _save(self) -> None:
        self.date.commit()                                   # flush any unblurred date input
        was_edit = self._editing_id is not None
        date_text, source_id = self.date.get(), self._selected_source_id()
        amount_text, money_type = self.amount.get(), self.money_picker.get()
        res = call_with_confirmation(self, lambda **c: self.app.income.save(
            date_text, source_id, amount_text, money_type, income_id=self._editing_id, **c))
        if res is None:                                      # user declined negative-balance confirmation
            return
        if notify_result(self, res):
            # New income: retain date, source, and wallet for rapid consecutive entry.
            self._reset_form(full=was_edit)
            if not was_edit:
                self.amount.focus()

    def _add_source(self) -> None:
        name = ask_text(self, t("income.add_source_prompt"), title=t("income.add_source_title"),
                        confirm_text=t("common.add"), placeholder=t("income.add_source_placeholder"))
        if not name:
            return
        res = self.app.income.add_source(name)               # add_source skips notify -> reload dropdown directly
        if notify_result(self, res):
            self._load_sources(select_id=res.data)

    def _rename_source(self) -> None:
        sid = self._selected_source_id()
        if sid is None:
            return
        old = self.source_box.get()
        new = ask_text(self, t("income.rename_source_prompt"),
                       title=t("income.rename_source_title"),
                       confirm_text=t("common.save"), initial=old)
        if not new or new == old:
            return
        if notify_result(self, self.app.income.rename_source(sid, new)):
            self._load_sources(select_id=sid)

    def _delete_source(self) -> None:
        sid = self._selected_source_id()
        if sid is None:
            return
        name = self.source_box.get()
        if not ask_confirm(self, t("income.delete_source_confirm", name=name),
                           title=t("income.delete_source_title"),
                           confirm_text=t("common.delete")):
            return
        if notify_result(self, self.app.income.delete_source(sid)):
            self._load_sources()

    def _reset_form(self, full: bool = True) -> None:
        """Reset form state (`full=True` restores remembered defaults; `full=False` clears only the amount)."""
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
        """Prompt for confirmation and delete `income_id`, offering an Undo toast on success."""
        if ask_confirm(self, t("income.delete_confirm"),
                       title=t("income.delete_title"),
                       confirm_text=t("common.delete")):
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
