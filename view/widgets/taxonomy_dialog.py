"""Modal taxonomy management dialogs for expense categories/subcategories and income sources.

Replaces the inline `+ / ✎ / ✕` buttons on `ExpenseView` and `IncomeView` with dedicated
dialogs that reuse existing controller methods, confirmations, and subcategory editors,
then notify once on close if any change occurred.
"""
from __future__ import annotations

import tkinter as tk
from typing import Callable, Optional

import customtkinter as ctk

from controller.common import format_eur
from services.i18n import t
from view import theme
from view.widgets.popups import (
    _Dialog,
    ask_confirm,
    ask_edit_subcategory,
    ask_new_subcategory,
    ask_text,
    show_message,
)
from view.widgets.utils import btn_width


class _TaxonomyDialogBase(_Dialog):
    """Shared lifecycle for taxonomy dialogs: modal re-grab after child popups and single notify on close."""

    def __init__(self, parent, app, title: str,
                 on_close: Optional[Callable[[bool], None]] = None):
        super().__init__(parent, title)
        self._app = app
        self._on_close = on_close
        self._changed = False
        self._closed = False

    def _regrab(self) -> None:
        """Restore modal grab on this dialog after a nested popup closes."""
        if self.winfo_exists():
            try:
                self.grab_set()
                self.focus_force()
            except tk.TclError:
                pass

    def _show_error(self, message: str) -> None:
        """Display a controller error message modal and restore grab when dismissed."""
        show_message(self, message, t("common.error"), "error", on_close=self._regrab)

    def _show_warning(self, message: str) -> None:
        """Display a warning modal and restore grab when dismissed."""
        show_message(self, message, t("common.warning"), "warning", on_close=self._regrab)

    def _cancel(self) -> None:
        """Close the dialog, notifying observers once if any taxonomy mutation succeeded."""
        if self._closed:
            return
        self._closed = True
        changed = self._changed
        cb, self._on_close = self._on_close, None
        self.destroy()
        if changed:
            self._app.notifier.notify()
        if cb:
            cb(changed)


class ManageCategoriesDialog(_TaxonomyDialogBase):
    """Two-pane modal dialog for managing expense categories and their subcategories."""

    def __init__(
        self,
        parent,
        app,
        *,
        initial_category_id: Optional[int] = None,
        initial_subcategory_id: Optional[int] = None,
        on_close: Optional[Callable[[bool], None]] = None,
    ):
        super().__init__(parent, app, t("taxonomy.categories_title"), on_close=on_close)
        self._categories: list[tuple[int, str]] = []
        self._selected_cat_id: Optional[int] = None
        self._cat_rows: dict[int, ctk.CTkFrame] = {}

        self._sub_options: list[dict] = []
        self._sub_by_id: dict[int, dict] = {}
        self._selected_sub_id: Optional[int] = None
        self._sub_rows: dict[int, ctk.CTkFrame] = {}

        body = ctk.CTkFrame(self, fg_color="transparent")
        body.pack(padx=24, pady=(20, 8), fill="both", expand=True)

        ctk.CTkLabel(
            body, text=t("taxonomy.categories_title"), anchor="w",
            font=theme.font(16, "bold"), text_color=theme.TEXT,
        ).pack(anchor="w")
        ctk.CTkLabel(
            body, text=t("taxonomy.categories_subtitle"), anchor="w", justify="left",
            wraplength=680, font=theme.font(12), text_color=theme.TEXT_MUTED,
        ).pack(anchor="w", pady=(4, 12))

        panes = ctk.CTkFrame(body, fg_color="transparent")
        panes.pack(fill="both", expand=True)
        panes.grid_columnconfigure(0, weight=1)
        panes.grid_columnconfigure(1, weight=1)

        # --- Left pane: Categories ---
        cat_pane = ctk.CTkFrame(panes, fg_color="transparent")
        cat_pane.grid(row=0, column=0, sticky="nsew", padx=(0, 14))
        ctk.CTkLabel(
            cat_pane, text=t("taxonomy.categories_heading"), anchor="w",
            font=theme.font(13, "bold"), text_color=theme.TEXT,
        ).pack(anchor="w", pady=(0, 6))
        self.cat_list = ctk.CTkScrollableFrame(
            cat_pane, width=320, height=250, corner_radius=theme.RADIUS,
            fg_color=theme.CARD_ALT,
        )
        self.cat_list.pack(fill="both", expand=True)

        cat_btns = ctk.CTkFrame(cat_pane, fg_color="transparent")
        cat_btns.pack(anchor="w", pady=(10, 0))
        add_txt = t("common.add")
        rename_txt = t("taxonomy.rename")
        del_txt = t("common.delete")
        edit_txt = t("common.edit")

        self.add_cat_btn = ctk.CTkButton(
            cat_btns, text=add_txt, width=btn_width(add_txt, min_w=88), height=32,
            corner_radius=8, fg_color=theme.ACCENT, hover_color=theme.ACCENT_HOVER,
            text_color=theme.ON_ACCENT,
            command=self._add_category,
        )
        self.add_cat_btn.grid(row=0, column=0, padx=(0, 6))
        self.rename_cat_btn = ctk.CTkButton(
            cat_btns, text=rename_txt, width=btn_width(rename_txt, min_w=100), height=32,
            corner_radius=8, fg_color=theme.CARD_ALT, hover_color=theme.HOVER,
            text_color=theme.TEXT, command=self._rename_category,
        )
        self.rename_cat_btn.grid(row=0, column=1, padx=(0, 6))
        self.delete_cat_btn = ctk.CTkButton(
            cat_btns, text=del_txt, width=btn_width(del_txt, min_w=88), height=32,
            corner_radius=8, fg_color=theme.DANGER_SOLID, hover_color=theme.DANGER_SOLID_HOVER,
            text_color=theme.ON_DANGER,
            command=self._delete_category,
        )
        self.delete_cat_btn.grid(row=0, column=2)

        # --- Right pane: Subcategories ---
        sub_pane = ctk.CTkFrame(panes, fg_color="transparent")
        sub_pane.grid(row=0, column=1, sticky="nsew")
        self.sub_heading = ctk.CTkLabel(
            sub_pane, text=t("taxonomy.subcategories_heading"), anchor="w",
            font=theme.font(13, "bold"), text_color=theme.TEXT,
        )
        self.sub_heading.pack(anchor="w", pady=(0, 6))
        self.sub_list = ctk.CTkScrollableFrame(
            sub_pane, width=340, height=250, corner_radius=theme.RADIUS,
            fg_color=theme.CARD_ALT,
        )
        self.sub_list.pack(fill="both", expand=True)

        sub_btns = ctk.CTkFrame(sub_pane, fg_color="transparent")
        sub_btns.pack(anchor="w", pady=(10, 0))
        self.add_sub_btn = ctk.CTkButton(
            sub_btns, text=add_txt, width=btn_width(add_txt, min_w=88), height=32,
            corner_radius=8, fg_color=theme.ACCENT, hover_color=theme.ACCENT_HOVER,
            text_color=theme.ON_ACCENT,
            command=self._add_subcategory,
        )
        self.add_sub_btn.grid(row=0, column=0, padx=(0, 6))
        self.edit_sub_btn = ctk.CTkButton(
            sub_btns, text=edit_txt, width=btn_width(edit_txt, min_w=100), height=32,
            corner_radius=8, fg_color=theme.CARD_ALT, hover_color=theme.HOVER,
            text_color=theme.TEXT, command=self._edit_subcategory,
        )
        self.edit_sub_btn.grid(row=0, column=1, padx=(0, 6))
        self.delete_sub_btn = ctk.CTkButton(
            sub_btns, text=del_txt, width=btn_width(del_txt, min_w=88), height=32,
            corner_radius=8, fg_color=theme.DANGER_SOLID, hover_color=theme.DANGER_SOLID_HOVER,
            text_color=theme.ON_DANGER,
            command=self._delete_subcategory,
        )
        self.delete_sub_btn.grid(row=0, column=2)

        # --- Footer ---
        footer = ctk.CTkFrame(self, fg_color="transparent")
        footer.pack(fill="x", padx=24, pady=(8, 20))
        close_txt = t("common.close")
        self.close_btn = ctk.CTkButton(
            footer, text=close_txt, width=btn_width(close_txt, min_w=110), height=34,
            corner_radius=8, fg_color=theme.CARD_ALT, hover_color=theme.HOVER,
            text_color=theme.TEXT, command=self._cancel,
        )
        self.close_btn.pack(side="right")

        self._reload_categories(
            select_cat_id=initial_category_id,
            select_sub_id=initial_subcategory_id,
        )

    # ---------- List loading & selection ----------
    def _reload_categories(
        self,
        select_cat_id: Optional[int] = None,
        select_sub_id: Optional[int] = None,
    ) -> None:
        """Reload all expense categories from the controller and select a valid row."""
        for child in self.cat_list.winfo_children():
            child.destroy()
        self._cat_rows.clear()
        self._categories = self._app.expenses.get_form_data()["categories"]
        if not self._categories:
            self._selected_cat_id = None
            ctk.CTkLabel(
                self.cat_list, text=t("taxonomy.no_categories"),
                font=theme.font(12), text_color=theme.TEXT_MUTED,
            ).pack(anchor="w", padx=10, pady=10)
            self._reload_subcategories(None)
            self._sync_button_states()
            return

        for cat_id, name in self._categories:
            row = ctk.CTkFrame(self.cat_list, corner_radius=6, fg_color=theme.CARD_ALT)
            row.pack(fill="x", padx=4, pady=2)
            lbl = ctk.CTkLabel(
                row, text=name, anchor="w", font=theme.font(13), text_color=theme.TEXT,
            )
            lbl.pack(fill="x", padx=10, pady=6)
            select = lambda _e=None, cid=cat_id: self._select_category(cid)
            row.bind("<Button-1>", select, add="+")
            lbl.bind("<Button-1>", select, add="+")
            self._cat_rows[cat_id] = row

        valid_ids = {cid for cid, _ in self._categories}
        target_id = select_cat_id if select_cat_id in valid_ids else self._categories[0][0]
        self._select_category(target_id, select_sub_id=select_sub_id)

    def _select_category(
        self, category_id: int, *, select_sub_id: Optional[int] = None
    ) -> None:
        """Highlight `category_id` and load its subcategories in the right pane."""
        self._selected_cat_id = category_id
        for cid, row in self._cat_rows.items():
            row.configure(fg_color=theme.NAV_ACTIVE if cid == category_id else theme.CARD_ALT)
        cat_name = next((n for cid, n in self._categories if cid == category_id), "")
        self.sub_heading.configure(
            text=t("taxonomy.subcategories_for", name=cat_name)
            if cat_name else t("taxonomy.subcategories_heading")
        )
        self._reload_subcategories(category_id, select_sub_id=select_sub_id)
        self._sync_button_states()

    def _reload_subcategories(
        self, category_id: Optional[int], *, select_sub_id: Optional[int] = None
    ) -> None:
        """Populate the subcategories pane for `category_id`."""
        for child in self.sub_list.winfo_children():
            child.destroy()
        self._sub_rows.clear()
        self._sub_by_id.clear()
        self._sub_options = []
        self._selected_sub_id = None

        if category_id is None:
            self.sub_heading.configure(text=t("taxonomy.subcategories_heading"))
            ctk.CTkLabel(
                self.sub_list, text=t("taxonomy.select_category_hint"),
                font=theme.font(12), text_color=theme.TEXT_MUTED,
            ).pack(anchor="w", padx=10, pady=10)
            self._sync_button_states()
            return

        self._sub_options = self._app.expenses.get_subcategory_options(category_id)
        if not self._sub_options:
            ctk.CTkLabel(
                self.sub_list, text=t("taxonomy.no_subcategories"),
                font=theme.font(12), text_color=theme.TEXT_MUTED,
            ).pack(anchor="w", padx=10, pady=10)
            self._sync_button_states()
            return

        first_id: Optional[int] = None
        for opt in self._sub_options:
            sid = opt.get("subcategory_id")
            if sid is None:
                continue
            self._sub_by_id[sid] = opt
            if first_id is None:
                first_id = sid
            row = ctk.CTkFrame(self.sub_list, corner_radius=6, fg_color=theme.CARD_ALT)
            row.pack(fill="x", padx=4, pady=2)
            row.grid_columnconfigure(0, weight=1)
            name_lbl = ctk.CTkLabel(
                row, text=opt["label"], anchor="w", font=theme.font(13), text_color=theme.TEXT,
            )
            name_lbl.grid(row=0, column=0, sticky="ew", padx=(10, 6), pady=6)
            targets = [row, name_lbl]
            if opt.get("kind") == "fixed" and opt.get("unit_price") is not None:
                price_lbl = ctk.CTkLabel(
                    row, text=format_eur(opt["unit_price"]), anchor="e",
                    font=theme.font(12), text_color=theme.TEXT_MUTED,
                )
                price_lbl.grid(row=0, column=1, sticky="e", padx=(0, 10), pady=6)
                targets.append(price_lbl)
            select = lambda _e=None, sub_id=sid: self._select_subcategory(sub_id)
            for w in targets:
                w.bind("<Button-1>", select, add="+")
            self._sub_rows[sid] = row

        target_sub = select_sub_id if select_sub_id in self._sub_by_id else first_id
        if target_sub is not None:
            self._select_subcategory(target_sub)
        self._sync_button_states()

    def _select_subcategory(self, sub_id: int) -> None:
        """Highlight `sub_id` in the subcategory list."""
        self._selected_sub_id = sub_id
        for sid, row in self._sub_rows.items():
            row.configure(fg_color=theme.NAV_ACTIVE if sid == sub_id else theme.CARD_ALT)
        self._sync_button_states()

    def _sync_button_states(self) -> None:
        has_cat = self._selected_cat_id is not None
        has_sub = self._selected_sub_id is not None
        cat_state = "normal" if has_cat else "disabled"
        sub_state = "normal" if has_sub else "disabled"
        self.rename_cat_btn.configure(state=cat_state)
        self.delete_cat_btn.configure(state=cat_state)
        self.add_sub_btn.configure(state=cat_state)
        self.edit_sub_btn.configure(state=sub_state)
        self.delete_sub_btn.configure(state=sub_state)

    def _current_category_name(self) -> str:
        return next((n for cid, n in self._categories if cid == self._selected_cat_id), "")

    # ---------- Category actions ----------
    def _add_category(self) -> None:
        """Prompt for a new category name, persist it, and immediately offer to add its first subcategory."""
        name = ask_text(
            self, t("expense.add_cat_prompt"), title=t("expense.add_cat_title"),
            confirm_text=t("common.add"), placeholder=t("expense.add_cat_placeholder"),
        )
        self._regrab()
        if not name:
            return
        res = self._app.expenses.add_category(name)
        if not res.ok:
            self._show_error(res.message)
            return
        self._changed = True
        self._reload_categories(select_cat_id=res.data)
        self._add_subcategory()

    def _rename_category(self) -> None:
        """Rename the currently selected category."""
        cat_id = self._selected_cat_id
        if cat_id is None:
            return
        old = self._current_category_name()
        new = ask_text(
            self, t("expense.rename_cat_prompt"), title=t("expense.rename_cat_title"),
            confirm_text=t("common.save"), initial=old,
        )
        self._regrab()
        if not new or new == old:
            return
        prev_sub = self._selected_sub_id
        res = self._app.expenses.rename_category(cat_id, new)
        if not res.ok:
            self._show_error(res.message)
            return
        self._changed = True
        self._reload_categories(select_cat_id=cat_id, select_sub_id=prev_sub)

    def _delete_category(self) -> None:
        """Confirm and delete the currently selected category."""
        cat_id = self._selected_cat_id
        if cat_id is None:
            return
        name = self._current_category_name()
        confirmed = ask_confirm(
            self, t("expense.delete_cat_confirm", name=name),
            title=t("expense.delete_cat_title"), confirm_text=t("common.delete"),
        )
        self._regrab()
        if not confirmed:
            return
        res = self._app.expenses.delete_category(cat_id)
        if not res.ok:
            self._show_error(res.message)
            return
        self._changed = True
        self._reload_categories()

    # ---------- Subcategory actions ----------
    def _add_subcategory(self) -> None:
        """Open `NewSubcategoryDialog` and create a subcategory under the selected category."""
        cat_id = self._selected_cat_id
        if cat_id is None:
            self._show_warning(t("expense.select_cat_first_msg"))
            return
        choice = ask_new_subcategory(self, self._current_category_name())
        self._regrab()
        if choice is None:
            return
        name, price_text = choice
        res = self._app.expenses.add_subcategory(cat_id, name, price_text)
        if not res.ok:
            self._show_error(res.message)
            return
        self._changed = True
        self._reload_subcategories(cat_id, select_sub_id=res.data)

    def _edit_subcategory(self) -> None:
        """Open `EditSubcategoryDialog` for the selected subcategory and save changes."""
        cat_id = self._selected_cat_id
        sid = self._selected_sub_id
        if cat_id is None or sid is None or sid not in self._sub_by_id:
            self._show_warning(t("expense.no_sub_selected_msg"))
            return
        member = self._sub_by_id[sid]
        fixed = member["kind"] == "fixed"
        prices = [(sid, t("expense.unit_price_label"), member["unit_price"])] if fixed else []
        properties = {
            "additional_wallet_id": member.get("additional_wallet_id"),
            "comment_hint": member.get("comment_hint") or None,
        }
        choice = ask_edit_subcategory(
            self, t("expense.edit_sub_title"), member["label"],
            member["label"], prices,
            properties=properties,
            wallet_options=[
                (w["id"], w["name"])
                for w in self._app.settings.get_wallets()
                if w["can_pay_expenses"]
            ],
        )
        self._regrab()
        if choice is None:
            return
        res = self._app.expenses.edit_subcategory(
            sid, choice["name"], choice["prices"].get(sid), choice.get("properties"),
        )
        if not res.ok:
            self._show_error(res.message)
            return
        self._changed = True
        self._reload_subcategories(cat_id, select_sub_id=sid)

    def _delete_subcategory(self) -> None:
        """Confirm and delete the currently selected subcategory."""
        cat_id = self._selected_cat_id
        sid = self._selected_sub_id
        if cat_id is None or sid is None or sid not in self._sub_by_id:
            self._show_warning(t("expense.no_sub_selected_msg"))
            return
        label = self._sub_by_id[sid]["label"]
        confirmed = ask_confirm(
            self, t("expense.delete_sub_confirm", name=label),
            title=t("expense.delete_sub_title"), confirm_text=t("common.delete"),
        )
        self._regrab()
        if not confirmed:
            return
        res = self._app.expenses.delete_subcategory(sid)
        if not res.ok:
            self._show_error(res.message)
            return
        self._changed = True
        self._reload_subcategories(cat_id)


class ManageSourcesDialog(_TaxonomyDialogBase):
    """Modal dialog for adding, renaming, and deleting income sources."""

    def __init__(
        self,
        parent,
        app,
        *,
        initial_source_id: Optional[int] = None,
        on_close: Optional[Callable[[bool], None]] = None,
    ):
        super().__init__(parent, app, t("taxonomy.sources_title"), on_close=on_close)
        self._sources: list[tuple[int, str]] = []
        self._selected_source_id: Optional[int] = None
        self._source_rows: dict[int, ctk.CTkFrame] = {}

        body = ctk.CTkFrame(self, fg_color="transparent")
        body.pack(padx=24, pady=(20, 8), fill="both", expand=True)

        ctk.CTkLabel(
            body, text=t("taxonomy.sources_title"), anchor="w",
            font=theme.font(16, "bold"), text_color=theme.TEXT,
        ).pack(anchor="w")
        ctk.CTkLabel(
            body, text=t("taxonomy.sources_subtitle"), anchor="w", justify="left",
            wraplength=420, font=theme.font(12), text_color=theme.TEXT_MUTED,
        ).pack(anchor="w", pady=(4, 12))

        self.source_list = ctk.CTkScrollableFrame(
            body, width=420, height=240, corner_radius=theme.RADIUS,
            fg_color=theme.CARD_ALT,
        )
        self.source_list.pack(fill="both", expand=True)

        btns = ctk.CTkFrame(body, fg_color="transparent")
        btns.pack(anchor="w", pady=(10, 0))
        add_txt = t("common.add")
        rename_txt = t("taxonomy.rename")
        del_txt = t("common.delete")

        self.add_btn = ctk.CTkButton(
            btns, text=add_txt, width=btn_width(add_txt, min_w=96), height=34,
            corner_radius=8, fg_color=theme.ACCENT, hover_color=theme.ACCENT_HOVER,
            text_color=theme.ON_ACCENT,
            command=self._add_source,
        )
        self.add_btn.grid(row=0, column=0, padx=(0, 8))
        self.rename_btn = ctk.CTkButton(
            btns, text=rename_txt, width=btn_width(rename_txt, min_w=110), height=34,
            corner_radius=8, fg_color=theme.CARD_ALT, hover_color=theme.HOVER,
            text_color=theme.TEXT, command=self._rename_source,
        )
        self.rename_btn.grid(row=0, column=1, padx=(0, 8))
        self.delete_btn = ctk.CTkButton(
            btns, text=del_txt, width=btn_width(del_txt, min_w=96), height=34,
            corner_radius=8, fg_color=theme.DANGER_SOLID, hover_color=theme.DANGER_SOLID_HOVER,
            text_color=theme.ON_DANGER,
            command=self._delete_source,
        )
        self.delete_btn.grid(row=0, column=2)

        footer = ctk.CTkFrame(self, fg_color="transparent")
        footer.pack(fill="x", padx=24, pady=(8, 20))
        close_txt = t("common.close")
        self.close_btn = ctk.CTkButton(
            footer, text=close_txt, width=btn_width(close_txt, min_w=110), height=34,
            corner_radius=8, fg_color=theme.CARD_ALT, hover_color=theme.HOVER,
            text_color=theme.TEXT, command=self._cancel,
        )
        self.close_btn.pack(side="right")

        self._reload_sources(select_id=initial_source_id)

    def _reload_sources(self, select_id: Optional[int] = None) -> None:
        """Reload all income sources from the controller and select a valid row."""
        for child in self.source_list.winfo_children():
            child.destroy()
        self._source_rows.clear()
        self._sources = self._app.income.get_form_data()["sources"]
        if not self._sources:
            self._selected_source_id = None
            ctk.CTkLabel(
                self.source_list, text=t("taxonomy.no_sources"),
                font=theme.font(12), text_color=theme.TEXT_MUTED,
            ).pack(anchor="w", padx=10, pady=10)
            self._sync_button_states()
            return

        for sid, name in self._sources:
            row = ctk.CTkFrame(self.source_list, corner_radius=6, fg_color=theme.CARD_ALT)
            row.pack(fill="x", padx=4, pady=2)
            lbl = ctk.CTkLabel(
                row, text=name, anchor="w", font=theme.font(13), text_color=theme.TEXT,
            )
            lbl.pack(fill="x", padx=10, pady=6)
            select = lambda _e=None, source_id=sid: self._select_source(source_id)
            row.bind("<Button-1>", select, add="+")
            lbl.bind("<Button-1>", select, add="+")
            self._source_rows[sid] = row

        valid_ids = {sid for sid, _ in self._sources}
        target_id = select_id if select_id in valid_ids else self._sources[0][0]
        self._select_source(target_id)

    def _select_source(self, source_id: int) -> None:
        self._selected_source_id = source_id
        for sid, row in self._source_rows.items():
            row.configure(fg_color=theme.NAV_ACTIVE if sid == source_id else theme.CARD_ALT)
        self._sync_button_states()

    def _sync_button_states(self) -> None:
        state = "normal" if self._selected_source_id is not None else "disabled"
        self.rename_btn.configure(state=state)
        self.delete_btn.configure(state=state)

    def _current_source_name(self) -> str:
        return next((n for sid, n in self._sources if sid == self._selected_source_id), "")

    def _add_source(self) -> None:
        """Prompt for a new income source name and persist it."""
        name = ask_text(
            self, t("income.add_source_prompt"), title=t("income.add_source_title"),
            confirm_text=t("common.add"), placeholder=t("income.add_source_placeholder"),
        )
        self._regrab()
        if not name:
            return
        res = self._app.income.add_source(name)
        if not res.ok:
            self._show_error(res.message)
            return
        self._changed = True
        self._reload_sources(select_id=res.data)

    def _rename_source(self) -> None:
        """Rename the currently selected income source."""
        sid = self._selected_source_id
        if sid is None:
            self._show_warning(t("taxonomy.select_source_msg"))
            return
        old = self._current_source_name()
        new = ask_text(
            self, t("income.rename_source_prompt"), title=t("income.rename_source_title"),
            confirm_text=t("common.save"), initial=old,
        )
        self._regrab()
        if not new or new == old:
            return
        res = self._app.income.rename_source(sid, new)
        if not res.ok:
            self._show_error(res.message)
            return
        self._changed = True
        self._reload_sources(select_id=sid)

    def _delete_source(self) -> None:
        """Confirm and delete the currently selected income source."""
        sid = self._selected_source_id
        if sid is None:
            self._show_warning(t("taxonomy.select_source_msg"))
            return
        name = self._current_source_name()
        confirmed = ask_confirm(
            self, t("income.delete_source_confirm", name=name),
            title=t("income.delete_source_title"), confirm_text=t("common.delete"),
        )
        self._regrab()
        if not confirmed:
            return
        res = self._app.income.delete_source(sid)
        if not res.ok:
            self._show_error(res.message)
            return
        self._changed = True
        self._reload_sources()
