"""Modal dialog for creating or editing weekly/monthly recurring income and expense rules."""
from datetime import date

import customtkinter as ctk

from controller.common import parse_date
from services.currency import format_money
from services.i18n import t
from view import theme
from view.widgets.datepicker import DateEntry
from view.widgets.euro_entry import EuroEntry
from view.widgets.expense_amount_fields import ExpenseAmountFields
from view.widgets.popups import _Dialog, show_message
from view.widgets.utils import btn_width, menu_width
from view.widgets.wallet_picker import WalletPicker


class RecurringDialog(_Dialog):
    """Form dialog collecting schedule, wallet, source/subcategory, and amount fields for a recurring rule."""

    def __init__(self, parent, app, rule: dict | None = None):
        super().__init__(parent, t("rec.dialog_title"))
        self.app = app
        self.rule = rule or {}
        self.result = None
        self._source_ids: dict[str, int] = {}
        self._category_ids: dict[str, int] = {}
        self._subcategory_options: dict[str, dict] = {}
        self._kind_income_lbl = t("rec.kind_income")
        self._kind_expense_lbl = t("rec.kind_expense")
        self._freq_weekly_lbl = t("rec.freq_weekly")
        self._freq_monthly_lbl = t("rec.freq_monthly")

        body = ctk.CTkFrame(self, fg_color="transparent")
        body.pack(fill="both", expand=True, padx=24, pady=20)
        body.grid_columnconfigure(1, weight=1)
        ctk.CTkLabel(body, text=t("rec.field_kind"), text_color=theme.TEXT_MUTED
                     ).grid(row=0, column=0, sticky="w", padx=(0, 12), pady=5)
        kind_values = [self._kind_income_lbl, self._kind_expense_lbl]
        self.kind_box = ctk.CTkOptionMenu(
            body, values=kind_values, width=menu_width(kind_values, min_w=170),
            command=self._on_kind)
        self.kind_box.grid(row=0, column=1, sticky="w", pady=5)
        ctk.CTkLabel(body, text=t("rec.field_frequency"), text_color=theme.TEXT_MUTED
                     ).grid(row=1, column=0, sticky="w", padx=(0, 12), pady=5)
        freq_values = [self._freq_weekly_lbl, self._freq_monthly_lbl]
        self.frequency_box = ctk.CTkOptionMenu(
            body, values=freq_values, width=menu_width(freq_values, min_w=170))
        self.frequency_box.grid(row=1, column=1, sticky="w", pady=5)
        ctk.CTkLabel(body, text=t("rec.field_start"), text_color=theme.TEXT_MUTED
                     ).grid(row=2, column=0, sticky="w", padx=(0, 12), pady=5)
        initial_start = (date.fromisoformat(parse_date(str(self.rule["start_date"])))
                         if self.rule.get("start_date") else None)
        self.start = DateEntry(body, initial=initial_start, width=120)
        self.start.grid(row=2, column=1, sticky="w", pady=5)
        ctk.CTkLabel(body, text=t("rec.field_end"), text_color=theme.TEXT_MUTED
                     ).grid(row=3, column=0, sticky="w", padx=(0, 12), pady=5)
        initial_end = (date.fromisoformat(parse_date(str(self.rule["end_date"])))
                       if self.rule.get("end_date") else None)
        self.end = DateEntry(body, initial=initial_end, width=120, allow_empty=True)
        self.end.grid(row=3, column=1, sticky="w", pady=5)

        self.source_frame = ctk.CTkFrame(body, fg_color="transparent")
        self.source_frame.grid(row=4, column=0, columnspan=2, sticky="ew", pady=3)
        self.source_frame.grid_columnconfigure(1, weight=1)
        ctk.CTkLabel(self.source_frame, text=t("income.col_source"), text_color=theme.TEXT_MUTED
                     ).grid(row=0, column=0, sticky="w", padx=(0, 12), pady=5)
        self.source_box = ctk.CTkComboBox(self.source_frame, values=[], state="readonly", width=260)
        self.source_box.grid(row=0, column=1, sticky="w", pady=5)

        self.expense_frame = ctk.CTkFrame(body, fg_color="transparent")
        self.expense_frame.grid(row=4, column=0, columnspan=2, sticky="ew", pady=3)
        self.expense_frame.grid_columnconfigure(1, weight=1)
        ctk.CTkLabel(self.expense_frame, text=t("common.category"), text_color=theme.TEXT_MUTED
                     ).grid(row=0, column=0, sticky="w", padx=(0, 12), pady=5)
        self.category_box = ctk.CTkComboBox(
            self.expense_frame, values=[], state="readonly", width=260,
            command=self._on_category)
        self.category_box.grid(row=0, column=1, sticky="w", pady=5)
        ctk.CTkLabel(self.expense_frame, text=t("common.subcategory"), text_color=theme.TEXT_MUTED
                     ).grid(row=1, column=0, sticky="w", padx=(0, 12), pady=5)
        self.subcategory_box = ctk.CTkComboBox(
            self.expense_frame, values=[], state="readonly", width=260,
            command=self._on_subcategory)
        self.subcategory_box.grid(row=1, column=1, sticky="w", pady=5)

        ctk.CTkLabel(body, text=t("common.wallet"), text_color=theme.TEXT_MUTED
                     ).grid(row=5, column=0, sticky="nw", padx=(0, 12), pady=(8, 3))
        self.wallet_picker = WalletPicker(body, [])
        self.wallet_picker.grid(row=5, column=1, sticky="ew", pady=(8, 3))
        self.income_amount_label = ctk.CTkLabel(body, text=t("common.amount"),
                                                 text_color=theme.TEXT_MUTED)
        self.income_amount = EuroEntry(body)
        self.income_amount_label.grid(row=6, column=0, sticky="w", padx=(0, 12), pady=6)
        self.income_amount.grid(row=6, column=1, sticky="w", pady=6)
        self.expense_amounts = ExpenseAmountFields(body)
        self.expense_amounts.grid(row=6, column=0, columnspan=2, sticky="w", pady=6)

        ctk.CTkLabel(body, text=t("common.comment"), text_color=theme.TEXT_MUTED
                     ).grid(row=7, column=0, sticky="w", padx=(0, 12), pady=5)
        self.comment = ctk.CTkEntry(body, width=350, placeholder_text=t("rec.comment_placeholder"))
        self.comment.grid(row=7, column=1, sticky="ew", pady=5)
        actions = ctk.CTkFrame(body, fg_color="transparent")
        actions.grid(row=8, column=0, columnspan=2, sticky="e", pady=(16, 0))
        cancel_txt = t("common.cancel")
        save_txt = t("common.save")
        ctk.CTkButton(actions, text=cancel_txt, width=btn_width(cancel_txt, min_w=110),
                      fg_color=theme.CARD_ALT, hover_color=theme.HOVER, text_color=theme.TEXT,
                      command=self._cancel).pack(side="right", padx=(8, 0))
        ctk.CTkButton(actions, text=save_txt, width=btn_width(save_txt, min_w=110),
                      command=self._save).pack(side="right")

        self.kind_box.set(self._kind_income_lbl if self.rule.get("kind") == "income" else self._kind_expense_lbl)
        self.frequency_box.set(self._freq_weekly_lbl if self.rule.get("frequency") == "weekly" else self._freq_monthly_lbl)
        if self.rule.get("amount") is not None:
            self.income_amount.set(self.rule["amount"] / 100)
        if self.rule.get("comment"):
            self.comment.insert(0, self.rule["comment"])
        self._on_kind(self.kind_box.get())

    def _on_kind(self, kind: str) -> None:
        if kind == self._kind_income_lbl:
            self.expense_frame.grid_remove()
            self.source_frame.grid()
            self.expense_amounts.grid_remove()
            self.income_amount_label.grid()
            self.income_amount.grid()
            info = self.app.income.get_form_data()
            self._source_ids = {name: source_id for source_id, name in info["sources"]}
            self.source_box.configure(values=list(self._source_ids))
            if self.rule.get("source_id") in self._source_ids.values():
                self.source_box.set(next(name for name, sid in self._source_ids.items()
                                          if sid == self.rule["source_id"]))
            elif self._source_ids:
                self.source_box.set(next(iter(self._source_ids)))
            wallets = info["money_types"]
        else:
            self.source_frame.grid_remove()
            self.expense_frame.grid()
            self.expense_amounts.grid()
            self.income_amount_label.grid_remove()
            self.income_amount.grid_remove()
            info = self.app.expenses.get_form_data()
            self._category_ids = {name: category_id for category_id, name in info["categories"]}
            self.category_box.configure(values=list(self._category_ids))
            category_label = next((name for name, cid in self._category_ids.items()
                                   if cid == self.rule.get("category_id")), "")
            if category_label:
                self.category_box.set(category_label)
                self._load_subcategories(self.rule.get("subcategory_id"))
            elif self._category_ids:
                self.category_box.set(next(iter(self._category_ids)))
                self._load_subcategories()
            else:
                self.subcategory_box.configure(values=[])
            wallets = info["payment_methods"]
        self.wallet_picker.set_wallets(wallets, self.rule.get("wallet_id"))

    def _on_category(self, name: str) -> None:
        category_id = self._category_ids.get(name)
        if category_id is not None:
            self._load_subcategories()

    def _load_subcategories(self, select_id: int | None = None) -> None:
        category_id = self._category_ids.get(self.category_box.get())
        if category_id is None:
            self._subcategory_options = {}
            self.subcategory_box.configure(values=[])
            self.expense_amounts.configure_fields()
            return
        options = self.app.expenses.get_subcategory_options(category_id)
        self._subcategory_options = {option["label"]: option for option in options}
        self.subcategory_box.configure(values=list(self._subcategory_options))
        selected = next((label for label, option in self._subcategory_options.items()
                         if option["subcategory_id"] == select_id), None)
        if selected is None and self._subcategory_options:
            selected = next(iter(self._subcategory_options))
        self.subcategory_box.set(selected or "")
        self._show_amount_fields()

    def _on_subcategory(self, _label: str) -> None:
        self._show_amount_fields()

    def _show_amount_fields(self) -> None:
        option = self._subcategory_options.get(self.subcategory_box.get())
        if not option:
            self.expense_amounts.configure_fields()
            return
        fixed_price = (format_money(option["unit_price"])
                       if option["kind"] == "fixed" else None)
        extra = (t("rec.extra_amount_wallet", wallet=option["additional_wallet"])
                 if option.get("additional_wallet") else None)
        self.expense_amounts.configure_fields(fixed_price, extra)
        if self.rule.get("quantity"):
            self.expense_amounts.quantity.delete(0, "end")
            self.expense_amounts.quantity.insert(0, str(self.rule["quantity"]))
        if self.rule.get("additional_amount"):
            self.expense_amounts.additional.set(self.rule["additional_amount"] / 100)
        if self.rule.get("amount") is not None:
            self.expense_amounts.amount.set(self.rule["amount"] / 100)

    def _save(self) -> None:
        self.start.commit()
        self.end.commit()
        kind = "income" if self.kind_box.get() == self._kind_income_lbl else "expense"
        start_iso = self.start.iso()
        end_iso = self.end.iso() if self.end.get() else None
        existing_next = self.rule.get("next_due_date")
        next_due_iso = parse_date(str(existing_next)) if existing_next else start_iso
        data = {
            "kind": kind,
            "frequency": "weekly" if self.frequency_box.get() == self._freq_weekly_lbl else "monthly",
            "start_date": start_iso,
            "end_date": end_iso,
            "next_due_date": next_due_iso,
            "wallet_id": self.wallet_picker.get(),
            "comment": self.comment.get().strip(),
            "active": True if not self.rule else bool(self.rule.get("active", True)),
        }
        if kind == "income":
            data["source_id"] = self._source_ids.get(self.source_box.get())
            data["amount"] = self.income_amount.get()
        else:
            category_id = self._category_ids.get(self.category_box.get())
            option = self._subcategory_options.get(self.subcategory_box.get())
            if option is None:
                show_message(self, t("rec.err_select_sub"), t("common.warning"), "warning")
                return
            data["category_id"] = category_id
            data["subcategory_id"] = option["subcategory_id"]
            data["additional_wallet_id"] = option.get("additional_wallet_id")
            data["additional_amount"] = self.expense_amounts.additional.get() or "0"
            if option["kind"] == "fixed":
                quantity = self.expense_amounts.quantity.get().strip() or "1"
                try:
                    quantity = int(quantity)
                except ValueError:
                    show_message(self, t("rec.err_qty_int"),
                                 t("rec.err_qty_title"), "warning")
                    return
                if quantity <= 0:
                    show_message(self, t("rec.err_qty_positive"),
                                 t("rec.err_qty_title"), "warning")
                    return
                data["quantity"] = quantity
                data["amount"] = None
            else:
                data["amount"] = self.expense_amounts.amount.get()
                data["quantity"] = None
        if not data["wallet_id"]:
            show_message(self, t("rec.err_select_wallet"), t("common.warning"), "warning")
            return
        if kind == "income" and data["source_id"] is None:
            show_message(self, t("rec.err_select_source"), t("common.warning"), "warning")
            return
        self.result = data
        self.destroy()
