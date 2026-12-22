"""Debt management tab: debt/surplus status strip, filtered repayment history, and pagination.

Selecting a row reveals inline edit/repeat/delete actions; `Enter` edits and `Delete` deletes.
"""
from __future__ import annotations

import customtkinter as ctk
from tkinter import filedialog

from services.i18n import t
from view import theme
from view.base_view import BaseView
from controller.debt_controller import PAGE_SIZE
from view.debt_actions import open_repayment_dialog
from view.widgets import (FilterBar, HistoryTree, DebtStrip, Pager, notify_result,
                          show_message, show_toast)
from view.widgets.utils import btn_width


class DebtView(BaseView):
    """View for tracking outstanding debt/surplus and managing repayment history."""

    title_key = "nav.debt"

    COLUMN_SPECS = [
        ("date",    "common.date",    100, "w", False, 100),
        ("amount",  "common.amount",  150, "e", False, 150),
        ("method",  "debt.col_from",  160, "w", True,  160),
        ("comment", "common.comment", 400, "w", True,  160),
    ]
    SORT_KEY_MAP = {"method": "wallet"}

    def _history_columns(self) -> list[tuple[str, str, int, str, bool, int]]:
        return [
            (key, t(label_key), width, anchor, stretch, minwidth)
            for key, label_key, width, anchor, stretch, minwidth in self.COLUMN_SPECS
        ]

    # ==================================================================
    #  Build
    # ==================================================================
    def build(self) -> None:
        self._page, self._pages = 1, 1
        self._applied: dict = {}                     # active filter kwargs (initialized in _build_history)
        self._sort: dict = {"order_by": "date", "order_dir": "desc"}

        self.body.grid_columnconfigure(0, weight=1)
        self.body.grid_rowconfigure(1, weight=0)
        self.strip = DebtStrip(self.body, self._add)
        self.strip.grid(row=0, column=0, sticky="ew", pady=(0, 16))
        self._build_history()

    def _build_history(self) -> None:
        card = ctk.CTkFrame(self.body, corner_radius=theme.RADIUS, fg_color=theme.CARD)
        card.grid(row=1, column=0, sticky="nsew")
        card.grid_columnconfigure(0, weight=1)
        card.grid_rowconfigure(3, weight=0)

        top = ctk.CTkFrame(card, fg_color="transparent")
        top.grid(row=0, column=0, sticky="ew", padx=20, pady=(16, 8))
        top.grid_columnconfigure(0, weight=1)
        ctk.CTkLabel(top, text=t("debt.history_title"), anchor="w",
                     font=theme.font(16, "bold"), text_color=theme.TEXT).grid(row=0, column=0, sticky="w")
        self.count_label = ctk.CTkLabel(top, text="", anchor="e", font=theme.font(12),
                                        text_color=theme.TEXT_MUTED)
        self.count_label.grid(row=0, column=1, sticky="e")
        export_txt = t("common.export")
        ctk.CTkButton(top, text=export_txt, width=btn_width(export_txt, min_w=110), height=32,
                      corner_radius=8, fg_color=theme.CARD_ALT, hover_color=theme.HOVER,
                      text_color=theme.TEXT, command=self._export_filtered
                      ).grid(row=0, column=2, padx=(8, 0))

        self.filters = FilterBar(
            card, self._apply_filters, self._clear_filters,
            search_placeholder=t("debt.search_placeholder"),
            secondary_all=t("debt.all_wallets"), secondary_key="money_type")
        self.filters.grid(row=1, column=0, sticky="ew", padx=20, pady=(0, 8))
        self._applied = self.filters.empty_query

        self.history = HistoryTree(
            card, self._history_columns(),
            on_edit=self._edit, on_delete=self._delete, on_repeat=self._repeat,
            on_sort=self._on_sort,
        )
        self.history.set_sort("date", "desc")
        self.history.grid(row=3, column=0, sticky="nsew", padx=20, pady=(0, 2))

        self.hint_label = ctk.CTkLabel(
            card, text=t("tree.hint"), anchor="w",
            font=theme.font(11), text_color=theme.TEXT_MUTED,
        )
        self.hint_label.grid(row=4, column=0, sticky="w", padx=20, pady=(0, 4))

        self.pager = Pager(card, self._go_to)
        self.pager.grid(row=5, column=0, pady=(0, 8))

    # ==================================================================
    #  Data loading
    # ==================================================================
    def refresh(self) -> None:
        self.strip.update_status(self.app.debt.get_status())
        self.filters.set_options(None, self.app.debt.get_filter_options()["money_types"])
        self._load_history()

    def _apply_filters(self) -> None:
        query = self.filters.query()
        res = self.app.debt.search(page=1, **query, **self._sort)
        if not res.ok:                                  # e.g. malformed date or amount range
            show_message(self, res.message, t("filter.invalid_title"), "error")
            return
        self._applied = query
        self._render_history(res.data)

    def _clear_filters(self) -> None:                   # FilterBar has already cleared its entry widgets
        self._applied = self.filters.empty_query
        self._page = 1
        self._load_history()

    def _on_sort(self, col_key: str, direction: str) -> None:
        """Persist the active column sort across pagination/filters and reload from page 1."""
        sort_key = self.SORT_KEY_MAP.get(col_key, col_key)
        self._sort = {"order_by": sort_key, "order_dir": direction}
        self._page = 1
        self._load_history()

    def _go_to(self, page: int) -> None:
        self._page = page
        self._load_history()
        self.history.scroll_top()

    def _load_history(self) -> None:
        """Query the current page using the committed filter and sort state (also invoked on notifier refreshes)."""
        res = self.app.debt.search(page=self._page, **self._applied, **self._sort)
        if res.ok:
            self._render_history(res.data)
        else:
            notify_result(self, res)

    def _render_history(self, d: dict) -> None:
        self._page, self._pages = d["page"], d["pages"]
        self.history.tree.configure(height=min(max(len(d["rows"]), 6), PAGE_SIZE))
        filtered = t("history.filtered_tag") if d["filtered"] else ""
        self.count_label.configure(
            text=t("history.count_summary", count=d["count"], filtered=filtered, total=d["total_text"])
        )
        self.pager.update_state(self._page, self._pages)
        empty = (t("debt.empty_filtered") if d["filtered"] else t("debt.empty_all"))
        self.history.set_rows([(r["id"], (r["date"], r["amount"], r["method"], r["comment"]))
                               for r in d["rows"]], empty)
        has_comments = d["has_comments"] if "has_comments" in d else any(row["comment"] for row in d["rows"])
        self.history.set_comment_visible(has_comments)

    def _export_filtered(self) -> None:
        path = filedialog.asksaveasfilename(
            parent=self, title=t("history.export_dialog_title"),
            defaultextension=".xlsx", initialfile="finance_debt_filtered.xlsx",
            filetypes=[("Excel", "*.xlsx")])
        if not path:
            return
        result = self.app.debt.search_all(**self._applied, **self._sort)
        if not result.ok:
            notify_result(self, result)
            return
        rows = result.data
        export_rows = [{
            "date": row["date"],
            "type": "repayment",
            "category": None,
            "subcategory": None,
            "amount": row["amount"] / 100,
            "wallet": row["wallet_name"],
            "comment": row["comment"],
        } for row in rows]
        notify_result(self, self.app.export_history_rows(path, export_rows))

    # ==================================================================
    #  Row actions & shortcut hooks (notifier refreshes views after mutations)
    # ==================================================================
    # ---------- Keyboard shortcut hooks ----------
    def shortcut_export(self) -> None:
        self._export_filtered()

    def shortcut_focus_search(self) -> None:
        self.filters.focus_search()

    def _add(self) -> None:
        open_repayment_dialog(self, self.app)

    def _edit(self, repayment_id: int) -> None:
        open_repayment_dialog(self, self.app, repayment_id)

    def _repeat(self, repayment_id: int) -> None:
        open_repayment_dialog(self, self.app, repeat_from_id=repayment_id)

    def _delete(self, repayment_id: int) -> None:
        """Delete `repayment_id` immediately and offer an 8s Undo toast."""
        res = self.app.debt.delete_repayment(repayment_id)
        if notify_result(self, res):
            snapshot = res.data
            show_toast(self, t("debt.msg_deleted"), "success", 8000,
                       t("common.undo"),
                       lambda: notify_result(self, self.app.restore_deleted(snapshot)))
