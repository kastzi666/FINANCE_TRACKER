"""Expenses tab: dynamic entry form adapting to subcategory `kind` plus filtered history Treeview.

Selecting a history row reveals inline edit/repeat/delete actions (`Enter` = edit, `Delete` = delete,
`Ctrl+R` = repeat).

Subcategory amount modes (`kind`) supplied by `ExpenseController`:
  - `free`:   single euro amount field
  - `fixed`:  quantity × fixed unit price (with live computed total and optional secondary split)
  - `double`: split payment across a secondary allocation wallet and the primary wallet
"""
from __future__ import annotations

from datetime import date
from typing import Optional

import customtkinter as ctk

from controller.common import parse_amount
from services.i18n import t
from view import theme
from view.history_view import HistoryView
from view.widgets import (DateEntry, EuroEntry, IconButton, WalletPicker, ask_confirm,
                          ask_edit_subcategory, ask_new_subcategory, ask_text,
                          call_with_confirmation, notify_result, show_message, show_toast)
from view.widgets.tooltip import Tooltip
from view.widgets.utils import btn_width


class ExpenseView(HistoryView):
    title_key = "nav.expenses"
    export_name = "expenses"

    # (key, i18n heading key, width, anchor, stretch, minwidth)
    COLUMN_SPECS = [
        ("date",     "common.date",      95,  "w", False, 95),
        ("item",     "expense.col_item", 170, "w", True,  130),
        ("category", "common.category",  235, "w", True,  200),
        ("amount",   "common.amount",    150, "e", True,  130),
        ("method",   "common.wallet",    150, "w", False, 150),
        ("comment",  "common.comment",   250, "w", True,  120),
    ]

    # ==================================================================
    #  Build
    # ==================================================================
    def _last_defaults(self) -> dict:
        defaults = self.app.expenses.get_last_defaults()
        if isinstance(defaults, dict):
            return defaults
        fallback = getattr(self, "_default_method", "") or (
            self._methods[0][0] if getattr(self, "_methods", None) else ""
        )
        return {"payment_method": fallback, "category_id": None, "subcategory_id": None}

    def build(self) -> None:
        self._editing_id: Optional[int] = None
        self._cat_ids: dict[str, int] = {}               # category display name -> category_id
        self._opts: dict[str, dict] = {}                 # subcategory label -> controller option descriptor
        self._opt: Optional[dict] = None                 # active subcategory option descriptor
        self._qty_vars: dict[int, ctk.StringVar] = {}    # subcategory_id -> quantity StringVar
        self._qty_entries: dict[int, ctk.CTkEntry] = {}
        self._unit_prices: dict[int, float] = {}
        self._total_label: Optional[ctk.CTkLabel] = None
        self._amount: Optional[EuroEntry] = None
        self._additional: Optional[EuroEntry] = None

        self._init_history_state()

        form_data = self.app.expenses.get_form_data()
        self._cats: list[tuple[int, str]] = form_data["categories"]
        self._methods: list[tuple[str, str]] = form_data["payment_methods"]   # [(wallet_id, label)]
        defaults = self._last_defaults()
        self._default_method = defaults["payment_method"]

        self.body.grid_columnconfigure(0, weight=1)
        self.body.grid_rowconfigure(1, weight=1)
        self._build_form()
        self._build_history()
        self._load_categories(
            select_id=defaults["category_id"],
            select_sub_id=defaults["subcategory_id"],
        )

    def _build_form(self) -> None:
        card = ctk.CTkFrame(self.body, corner_radius=theme.RADIUS, fg_color=theme.CARD)
        card.grid(row=0, column=0, sticky="ew", pady=(0, 16))
        card.grid_columnconfigure((1, 2), weight=1)

        self.form_title = ctk.CTkLabel(card, text=t("expense.title_new"), anchor="w",
                                       font=theme.font(16, "bold"), text_color=theme.TEXT)
        self.form_title.grid(row=0, column=0, columnspan=2, sticky="w", padx=16, pady=(12, 4))

        def caption(text: str, col: int, row: int, span: int = 1) -> ctk.CTkLabel:
            lbl = ctk.CTkLabel(card, text=text, anchor="w", font=theme.font(12),
                               text_color=theme.TEXT_MUTED)
            lbl.grid(row=row, column=col, columnspan=span, sticky="w", padx=16)
            return lbl

        # --- Row 1: Date | Category (+ / edit / delete) | Subcategory (+ / edit / delete) ---
        caption(t("common.date"), 0, 1)
        caption(t("common.category"), 1, 1)
        caption(t("common.subcategory"), 2, 1)

        self.date = DateEntry(card)
        self.date.grid(row=2, column=0, sticky="w", padx=16, pady=(2, 12))

        cat_frame = ctk.CTkFrame(card, fg_color="transparent")
        cat_frame.grid(row=2, column=1, sticky="ew", padx=12, pady=(2, 12))
        cat_frame.grid_columnconfigure(0, weight=1)
        self.cat_box = ctk.CTkComboBox(cat_frame, values=[], width=130, height=36, corner_radius=8,
                                       state="readonly", command=self._on_category)
        self.cat_box.grid(row=0, column=0, sticky="ew")
        self._plus_button(cat_frame, self._add_category).grid(row=0, column=1, padx=(6, 0))
        IconButton(cat_frame, "✎", self._rename_category).grid(row=0, column=2, padx=(6, 0))
        IconButton(cat_frame, "✕", self._delete_category, danger=True).grid(row=0, column=3, padx=(4, 0))

        sub_frame = ctk.CTkFrame(card, fg_color="transparent")
        sub_frame.grid(row=2, column=2, sticky="ew", padx=(12, 16), pady=(2, 12))
        sub_frame.grid_columnconfigure(0, weight=1)
        self.sub_box = ctk.CTkComboBox(sub_frame, values=[], width=130, height=36, corner_radius=8,
                                       state="readonly", command=self._on_sub)
        self.sub_box.grid(row=0, column=0, sticky="ew")
        self._plus_button(sub_frame, self._add_subcategory).grid(row=0, column=1, padx=(6, 0))
        IconButton(sub_frame, "✎", self._edit_subcategory).grid(row=0, column=2, padx=(6, 0))
        IconButton(sub_frame, "✕", self._delete_subcategory, danger=True).grid(row=0, column=3, padx=(4, 0))

        # --- Row 2: dynamic amount/quantity section (rebuilt per subcategory kind) ---
        self.dyn = ctk.CTkFrame(card, fg_color="transparent")
        self.dyn.grid(row=3, column=0, columnspan=3, sticky="w")

        # --- Row 3: Wallet | Comments ---
        caption(t("common.wallet"), 0, 4, span=2)
        self.comment_caption = caption(t("common.comments_notes"), 2, 4)

        self.method_picker = WalletPicker(
            card, self._methods, selected=self._default_method)
        self.method_var = ctk.StringVar(value=self._default_method)
        self.method_picker.grid(row=5, column=0, columnspan=2, sticky="w",
                                padx=16, pady=(4, 12))
        if not self._methods:
            ctk.CTkLabel(self.method_picker,
                         text=t("expense.no_wallets_hint"),
                         text_color=theme.TEXT_MUTED).grid(row=0, column=0, sticky="w")

        self.comment = ctk.CTkEntry(card, height=36, corner_radius=8,
                                    placeholder_text=t("common.optional"))
        self.comment.grid(row=5, column=2, sticky="new", padx=(12, 16), pady=(2, 12))
        self.comment.bind("<Return>", lambda e: self._save())

        # --- Header action buttons ---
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

    @staticmethod
    def _plus_button(parent, command) -> ctk.CTkButton:
        """Create a compact `+` button for inline category/subcategory creation."""
        return ctk.CTkButton(parent, text="+", width=36, height=36, corner_radius=8,
                             font=theme.font(18, "bold"), fg_color=theme.ACCENT,
                             hover_color=theme.ACCENT_HOVER, command=command)

    def _build_history(self) -> None:
        super()._build_history(
            title=t("expense.history_title"),
            search_placeholder=t("expense.search_placeholder"),
            primary_all=t("expense.all_categories"), primary_key="category_id",
            secondary_all=t("expense.all_wallets"), secondary_key="payment_method")

    # ==================================================================
    #  Categories & subcategories
    # ==================================================================
    def _load_categories(self, select_id: Optional[int] = None,
                         select_sub_id: Optional[int] = None) -> None:
        """Reload the category dropdown and optionally select `select_id` / `select_sub_id`."""
        self._cats = self.app.expenses.get_form_data()["categories"]
        self._cat_ids = {name: cid for cid, name in self._cats}
        names = [name for _, name in self._cats]
        self.cat_box.configure(values=names)
        chosen = next((n for cid, n in self._cats if cid == select_id),
                      names[0] if names else "")
        self.cat_box.set(chosen)
        if chosen:
            self._load_subs(self._cat_ids[chosen], select_sub_id)
        else:                                            # no categories exist in the database
            self.sub_box.configure(values=[])
            self.sub_box.set("")
            self._clear_dyn()

    def _selected_category_id(self) -> Optional[int]:
        return self._cat_ids.get(self.cat_box.get())

    def _on_category(self, name: str) -> None:
        cat_id = self._cat_ids.get(name)
        if cat_id is not None:
            self._load_subs(cat_id)

    def _load_subs(self, category_id: int, select_sub_id: Optional[int] = None,
                   prefill: Optional[dict] = None) -> None:
        """Load subcategories for `category_id` and render the matching dynamic input fields."""
        options = self.app.expenses.get_subcategory_options(category_id)
        self._opts = {o["label"]: o for o in options}
        self.sub_box.configure(values=list(self._opts))

        if not options:                                   # newly created category with no subcategories yet
            self.sub_box.set("")
            self._clear_dyn()
            return

        chosen = options[0]
        if select_sub_id is not None:
            for o in options:
                if (o.get("subcategory_id") == select_sub_id or
                        any(i["subcategory_id"] == select_sub_id for i in o.get("items", []))):
                    chosen = o
                    break
        self.sub_box.set(chosen["label"])
        self._show_kind(chosen, prefill)

    def _on_sub(self, label: str) -> None:
        opt = self._opts.get(label)
        if opt is not None:
            self._show_kind(opt)

    # ---------- Add category / subcategory ----------
    def _add_category(self) -> None:
        name = ask_text(self, t("expense.add_cat_prompt"), title=t("expense.add_cat_title"),
                        confirm_text=t("common.add"), placeholder=t("expense.add_cat_placeholder"))
        if not name:
            return
        res = self.app.expenses.add_category(name)       # add_category skips notify -> reload dropdown directly
        if notify_result(self, res):
            self._load_categories(select_id=res.data)
            self._add_subcategory()                       # immediately prompt for the first subcategory

    def _add_subcategory(self) -> None:
        cat_id = self._selected_category_id()
        if cat_id is None:
            show_message(self, t("expense.select_cat_first_msg"), t("common.warning"), "warning")
            return
        choice = ask_new_subcategory(self, self.cat_box.get())
        if choice is None:
            return
        name, price_text = choice
        res = self.app.expenses.add_subcategory(cat_id, name, price_text)
        if notify_result(self, res):
            self._load_subs(cat_id, select_sub_id=res.data)

    # ---------- Rename / edit / delete taxonomy ----------
    def _selected_sub_id(self) -> Optional[int]:
        opt = self._opt
        if opt is None:
            show_message(self, t("expense.no_sub_selected_msg"), t("common.warning"), "warning")
            return None
        return opt.get("subcategory_id") or (
            opt.get("items", [{}])[0].get("subcategory_id") if opt.get("items") else None)

    def _rename_category(self) -> None:
        cat_id = self._selected_category_id()
        if cat_id is None:
            return
        old = self.cat_box.get()
        new = ask_text(self, t("expense.rename_cat_prompt"),
                       title=t("expense.rename_cat_title"),
                       confirm_text=t("common.save"), initial=old)
        if not new or new == old:
            return
        sub_id = self._opt.get("subcategory_id") if self._opt else None
        if notify_result(self, self.app.expenses.rename_category(cat_id, new)):
            self._load_categories(select_id=cat_id, select_sub_id=sub_id)

    def _delete_category(self) -> None:
        cat_id = self._selected_category_id()
        if cat_id is None:
            return
        name = self.cat_box.get()
        if not ask_confirm(self, t("expense.delete_cat_confirm", name=name),
                           title=t("expense.delete_cat_title"),
                           confirm_text=t("common.delete")):
            return
        if notify_result(self, self.app.expenses.delete_category(cat_id)):
            self._load_categories()

    def _edit_subcategory(self) -> None:
        """Open the edit dialog for the currently selected subcategory."""
        opt = self._opt
        if opt is None:
            show_message(self, t("expense.no_sub_selected_msg"), t("common.warning"), "warning")
            return
        cat_id = self._selected_category_id()
        sid = self._selected_sub_id()
        if sid is None:
            return
        member = opt
        fixed = member["kind"] == "fixed"
        prices = [(sid, t("expense.unit_price_label"), member["unit_price"])] if fixed else []
        properties = {
            "additional_wallet_id": member.get("additional_wallet_id"),
            "group_name": member.get("group_name") or None,
            "comment_hint": member.get("comment_hint") or None,
        }
        choice = ask_edit_subcategory(
            self, t("expense.edit_sub_title"), opt["label"],
            member["label"], prices,
            properties=properties,
            wallet_options=[(w["id"], w["name"])
                            for w in self.app.settings.get_wallets()
                            if w["can_pay_expenses"]],
        )
        if choice is None:
            return
        res = self.app.expenses.edit_subcategory(
            sid, choice["name"], choice["prices"].get(sid), choice.get("properties"))
        select_id = sid
        if notify_result(self, res, duration_ms=6500):
            self._load_subs(cat_id, select_sub_id=select_id)

    def _delete_subcategory(self) -> None:
        sid = self._selected_sub_id()
        if sid is None:
            return
        label = self.sub_box.get()
        if not ask_confirm(self, t("expense.delete_sub_confirm", name=label),
                           title=t("expense.delete_sub_title"),
                           confirm_text=t("common.delete")):
            return
        if notify_result(self, self.app.expenses.delete_subcategory(sid)):
            self._load_subs(self._selected_category_id())

    # ==================================================================
    #  Dynamic amount/quantity form section
    # ==================================================================
    def _clear_dyn(self) -> None:
        """Destroy dynamic input widgets and clear `_opt` when no subcategory is active."""
        for w in self.dyn.winfo_children():
            w.destroy()
        self._opt = None
        self._qty_vars, self._qty_entries, self._unit_prices = {}, {}, {}
        self._amount = self._additional = self._total_label = None

    def _show_kind(self, opt: dict, prefill: Optional[dict] = None) -> None:
        """Rebuild amount/quantity fields for `opt['kind']`, optionally pre-filled for edit/repeat."""
        self._clear_dyn()
        self._opt = opt

        hint = opt.get("comment_hint", "")
        self.comment_caption.configure(text=t("common.comments_notes"))
        self.comment.configure(placeholder_text=hint or t("common.optional"))

        {"free": self._build_free, "fixed": self._build_fixed,
         "double": self._build_double}[opt["kind"]](opt, prefill)

    def _dyn_caption(self, text: str, col: int) -> None:
        ctk.CTkLabel(self.dyn, text=text, anchor="w", font=theme.font(12),
                     text_color=theme.TEXT_MUTED).grid(row=0, column=col, sticky="w", padx=16)

    def _eur(self, value: float) -> str:
        return self.app.expenses.preview_total(value, "1")        # format euro string via controller

    def _build_free(self, opt: dict, prefill: Optional[dict]) -> None:
        """Render a single free-form euro amount entry."""
        self._dyn_caption(t("common.amount"), 0)
        self._amount = EuroEntry(self.dyn)
        self._amount.grid(row=1, column=0, sticky="w", padx=16, pady=(2, 12))
        self._amount.entry.bind("<Return>", lambda e: self._save())
        if prefill and prefill["amount"] > 0:
            self._amount.set(prefill["amount"])

    def _build_double(self, opt: dict, prefill: Optional[dict]) -> None:
        """Render dual euro fields splitting an expense across the secondary and primary wallets."""
        self._dyn_caption(opt.get("additional_wallet") or t("common.additional_amount"), 0)
        self._dyn_caption(t("common.remaining_amount"), 1)
        self._additional = EuroEntry(self.dyn)
        self._additional.grid(row=1, column=0, sticky="w", padx=16, pady=(2, 12))
        self._amount = EuroEntry(self.dyn)
        self._amount.grid(row=1, column=1, sticky="w", padx=16, pady=(2, 12))
        self._additional.entry.bind("<Return>", lambda e: self._amount.focus())
        self._amount.entry.bind("<Return>", lambda e: self._save())
        if prefill:
            if prefill["additional_amount"] > 0:
                self._additional.set(prefill["additional_amount"])
            if prefill["amount"] > 0:
                self._amount.set(prefill["amount"])

    def _build_fixed(self, opt: dict, prefill: Optional[dict]) -> None:
        """Render a quantity input multiplied by the fixed unit price with a live computed total."""
        sid, unit = opt["subcategory_id"], opt["unit_price"]
        self._unit_prices[sid] = unit
        self._dyn_caption(t("common.quantity"), 0)
        self._dyn_caption(t("common.total"), 2)

        self._total_label = ctk.CTkLabel(self.dyn, text=self._eur(0), width=120, anchor="w",
                                         font=theme.font(16, "bold"), text_color=theme.ACCENT_SOFT)
        self._total_label.grid(row=1, column=2, sticky="w", padx=16, pady=(2, 12))

        initial = str(prefill["quantity"]) if prefill and prefill.get("quantity") else ""
        self._make_qty(sid, row=1, col=0, value=initial)
        ctk.CTkLabel(self.dyn, text=f"× {self._eur(unit)}", anchor="w",
                     font=theme.font(13), text_color=theme.TEXT_MUTED
                     ).grid(row=1, column=1, sticky="w", padx=(0, 12), pady=(2, 12))
        if opt.get("additional_wallet_id"):
            self._dyn_caption(
                t("expense.additional_with_wallet", wallet=opt["additional_wallet"]), 3
            )
            self._additional = EuroEntry(self.dyn)
            self._additional.grid(row=1, column=3, sticky="w", padx=16, pady=(2, 12))
            self._additional.entry.bind("<KeyRelease>", lambda e: self._update_total())
            self._additional.entry.bind("<Return>", lambda e: self._save())
            if prefill and prefill["additional_amount"] > 0:
                self._additional.set(prefill["additional_amount"])

    def _make_qty(self, sid: int, *, row: int, col: int, value: str = "",
                  pady=(2, 12)) -> ctk.CTkEntry:
        """Create a digits-only quantity entry (max 3 digits) updating the live total on change."""
        var = ctk.StringVar()

        def on_write(*_):
            text = var.get()
            clean = "".join(c for c in text if c.isdigit())[:3]
            if clean != text:
                var.set(clean)
            self._update_total()

        var.trace_add("write", on_write)
        entry = ctk.CTkEntry(self.dyn, textvariable=var, width=90, height=36, corner_radius=8,
                             justify="center", placeholder_text="0")
        entry.grid(row=row, column=col, sticky="w", padx=16, pady=pady)
        entry.bind("<Return>", lambda e: self._save())
        self._qty_vars[sid], self._qty_entries[sid] = var, entry
        if value:
            var.set(value)
        return entry

    def _update_total(self) -> None:
        if self._total_label is None:
            return
        total = sum(self._unit_prices[sid] * int(v.get())
                    for sid, v in self._qty_vars.items() if v.get().isdigit())
        if self._additional is not None:
            try:
                total += parse_amount(self._additional.get(), allow_empty=True)
            except ValueError:
                self._total_label.configure(text="—")
                return
        self._total_label.configure(text=self._eur(total))

    def _focus_first(self) -> None:
        """Focus the primary amount or quantity input for rapid consecutive entry."""
        if self._additional is not None:
            self._additional.focus()
        elif self._amount is not None:
            self._amount.focus()
        elif self._qty_entries:
            for e in self._qty_entries.values():
                if str(e.cget("state")) != "disabled":
                    e.focus_set()
                    break

    # ==================================================================
    #  History hooks
    # ==================================================================
    def _history_filter_options(self) -> tuple:
        data = self.app.expenses.get_form_data()
        return data["categories"], data["payment_methods"]

    def _history_controller(self):
        return self.app.expenses

    def _history_row_values(self, row: dict) -> tuple:
        return self._row_values(row)

    def _history_export_rows(self, rows: list[dict]) -> list[dict]:
        return [{
            "date": row["date"],
            "type": "expense",
            "category": row["category"],
            "subcategory": row["subcategory"],
            "amount": (row["amount"] + row["additional_amount"]) / 100,
            "wallet": row["wallet_name"],
            "comment": row["comment"],
        } for row in rows]

    @property
    def _history_empty_messages(self) -> tuple[str, str]:
        return t("expense.empty_filtered"), t("expense.empty_all")

    @staticmethod
    def _row_values(r: dict) -> tuple:
        """Format a row tuple matching `COLUMN_SPECS` column order."""
        item = r["subcategory"] + (f"  ×{r['quantity']}" if r["quantity"] else "")
        additional = r.get("additional", "")
        amount = r["amount"] + (f"  +  {additional}" if additional else "")
        return (r["date"], item, r["category"], amount, r["method"], r["comment"])

    # ==================================================================
    #  Save, edit, repeat & delete
    # ==================================================================
    def _save(self) -> None:
        if self._opt is None:
            show_message(self, t("expense.select_or_add_sub_msg"), t("common.warning"), "warning")
            return
        self.date.commit()
        was_edit = self._editing_id is not None
        date_text = self.date.get()
        method = self.method_picker.get() if hasattr(self, "method_picker") else self._default_method
        category_id, comment = self._selected_category_id(), self.comment.get()
        opt = self._opt

        sid = opt["subcategory_id"]
        quantity_text = self._qty_vars[sid].get() if sid in self._qty_vars else ""
        amount_text = self._amount.get() if self._amount else ""
        additional_text = self._additional.get() if self._additional else ""
        res = call_with_confirmation(self, lambda **c: self.app.expenses.save_expense(
            date_text, category_id, sid, method, quantity_text=quantity_text,
            amount_text=amount_text, additional_text=additional_text, comment=comment,
            expense_id=self._editing_id, check_budgets=True, **c))

        if res is None:                                   # user declined confirmation -> keep form state
            return
        if notify_result(self, res):
            # New expense: retain date/category/subcategory/wallet for rapid back-to-back entry.
            self._reset_form(full=was_edit)
            if not was_edit:
                self._focus_first()
            self._show_overspend_notice(res)

    def _show_overspend_notice(self, res) -> None:
        """Non-blocking budget info, shown after the save toast; never affects the saved expense."""
        info = getattr(res, "info", None)
        if not info:
            return
        text = info["text"].replace("\n", "  ·  ")
        self.after(700, lambda: show_toast(self, text, "info", 7000)
                   if self.winfo_exists() else None)

    def shortcut_quick_add(self) -> None:
        """`Ctrl+N`: focus the primary amount/quantity input (or dropdown) without cancelling edit mode."""
        if self._amount is not None:
            self._amount.focus()
            return
        if self._qty_entries:
            for entry in self._qty_entries.values():
                if str(entry.cget("state")) != "disabled":
                    entry.focus_set()
                    return
        if self._additional is not None:
            self._additional.focus()
            return
        target = self.sub_box if self._cats else self.cat_box
        target.focus_set()

    def _reset_form(self, full: bool = True) -> None:
        """Reset form state (`full=True` restores remembered defaults; `full=False` clears only amount/comment)."""
        self._set_editing(None)
        self.comment.delete(0, "end")
        if full:
            defaults = self._last_defaults()
            self._default_method = defaults["payment_method"]
            self.date.reset_today()
            if hasattr(self, "method_picker"):
                self.method_picker.set(self._default_method)
            if hasattr(self, "method_var"):
                self.method_var.set(self._default_method)
            if defaults["category_id"] is not None or defaults["subcategory_id"] is not None:
                self._load_categories(
                    select_id=defaults["category_id"],
                    select_sub_id=defaults["subcategory_id"],
                )
            elif self._opt is not None:
                self._show_kind(self._opt)
        elif self._opt is not None:
            self._show_kind(self._opt)

    # ==================================================================
    #  Edit / Delete
    # ==================================================================
    def _start_edit(self, expense_id: int) -> None:
        """Populate the form for editing `expense_id` (triggered by Treeview `✎` button or `Enter`)."""
        data = self.app.expenses.get(expense_id)
        if data is None:
            show_message(self, t("history.entry_missing_msg"), t("common.warning"), "warning")
            self.refresh_now()
            return
        cat_name = next((n for cid, n in self._cats if cid == data["category_id"]), None)
        if cat_name is None:
            self._load_categories(select_id=data["category_id"],
                                  select_sub_id=data["subcategory_id"])
            cat_name = next((n for cid, n in self._cats if cid == data["category_id"]), None)
            if cat_name is None:
                show_message(self, t("history.entry_missing_msg"), t("common.warning"), "warning")
                self.refresh_now()
                return
        self._set_editing(expense_id)
        self.date.set_date(date.fromisoformat(data["date"]))
        self.cat_box.set(cat_name)
        self._load_subs(data["category_id"], data["subcategory_id"], prefill=data)
        if hasattr(self, "method_picker"):
            self.method_picker.set(data["payment_method"])
        if hasattr(self, "method_var"):
            self.method_var.set(data["payment_method"])
        self.comment.delete(0, "end")
        if data["comment"]:
            self.comment.insert(0, data["comment"])
        self._focus_first()

    def _repeat(self, expense_id: int) -> None:
        """Pre-fill a new expense entry with today's date from `expense_id` without entering edit mode."""
        data = self.app.expenses.get(expense_id)
        if data is None:
            show_message(self, t("history.entry_missing_msg"), t("common.warning"), "warning")
            self.refresh_now()
            return

        self._reset_form(full=True)
        if hasattr(self, "method_picker"):
            self.method_picker.set(data["payment_method"])
        if hasattr(self, "method_var"):
            self.method_var.set(data["payment_method"])
        if data["comment"]:
            self.comment.insert(0, data["comment"])

        self._load_categories(select_id=data["category_id"],
                              select_sub_id=data["subcategory_id"])
        if self._selected_category_id() != data["category_id"]:
            self.cat_box.set("")
            self.sub_box.configure(values=[])
            self.sub_box.set("")
            self._clear_dyn()
            show_message(self, t("expense.repeat_missing_cat"),
                         t("common.warning"), "warning")
            return

        option = next((o for o in self._opts.values()
                       if o.get("subcategory_id") == data["subcategory_id"] or
                       any(i["subcategory_id"] == data["subcategory_id"]
                           for i in o.get("items", []))), None)
        if option is None:
            self.sub_box.set("")
            self._clear_dyn()
            show_message(self, t("expense.repeat_missing_sub"),
                         t("common.warning"), "warning")
            return

        self.sub_box.set(option["label"])
        self._show_kind(option, prefill=data)
        self._focus_first()

    def _delete(self, expense_id: int) -> None:
        """Prompt for confirmation and delete `expense_id`, offering an Undo toast on success."""
        if ask_confirm(self, t("expense.delete_confirm"),
                       title=t("expense.delete_title"),
                       confirm_text=t("common.delete")):
            res = call_with_confirmation(
                self, lambda **c: self.app.expenses.delete(expense_id, **c))
            if res is not None:
                if notify_result(self, res):
                    snapshot = res.data
                    show_toast(self, t("history.entry_deleted_toast"), "success", 8000,
                               t("common.undo"),
                               lambda: notify_result(self, self.app.restore_deleted(snapshot)))

    def _set_editing(self, expense_id: Optional[int]) -> None:
        self._editing_id = expense_id
        editing = expense_id is not None
        self.form_title.configure(
            text=t("expense.title_edit") if editing else t("expense.title_new")
        )
        self.save_btn.configure(text=t("common.update") if editing else t("common.save"))
        self.clear_btn.configure(text=t("common.cancel") if editing else t("common.clear"))
        self._highlight_editing()

    def _highlight_editing(self) -> None:
        self.history.highlight(self._editing_id)
