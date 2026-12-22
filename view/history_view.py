"""Shared base view for paginated, filterable transaction histories (Income, Expenses, Transfers)."""
from __future__ import annotations

from tkinter import filedialog

import customtkinter as ctk

from services.i18n import t
from view import theme
from view.base_view import BaseView
from view.widgets import FilterBar, HistoryTree, Pager, notify_result, show_message
from view.widgets.utils import btn_width


class HistoryView(BaseView):
    """Template view combining a `FilterBar`, `HistoryTree`, `Pager`, filtered `.xlsx` export, and shortcuts."""

    COLUMN_SPECS: list[tuple] = []
    SORT_KEY_MAP: dict[str, str] = {}

    def _history_columns(self) -> list[tuple]:
        specs = self.COLUMN_SPECS or getattr(self, "COLUMNS", [])
        return [(key, t(heading_key), *rest) for key, heading_key, *rest in specs]

    def _init_history_state(self) -> None:
        self._page, self._pages = 1, 1
        self._applied: dict = {}
        self._sort: dict = {"order_by": "date", "order_dir": "desc"}

    def _build_history(self, *, title: str, search_placeholder: str,
                       primary_all: str, primary_key: str,
                       secondary_all: str, secondary_key: str) -> None:
        self._history_primary_key = primary_key
        card = ctk.CTkFrame(self.body, corner_radius=theme.RADIUS, fg_color=theme.CARD)
        card.grid(row=1, column=0, sticky="nsew")
        card.grid_columnconfigure(0, weight=1)
        card.grid_rowconfigure(3, weight=1)

        top = ctk.CTkFrame(card, fg_color="transparent")
        top.grid(row=0, column=0, sticky="ew", padx=20, pady=(16, 8))
        top.grid_columnconfigure(0, weight=1)
        ctk.CTkLabel(top, text=title, anchor="w", font=theme.font(16, "bold"),
                     text_color=theme.TEXT).grid(row=0, column=0, sticky="w")
        self.count_label = ctk.CTkLabel(top, text="", anchor="e", font=theme.font(12),
                                        text_color=theme.TEXT_MUTED)
        self.count_label.grid(row=0, column=1, sticky="e", padx=(8, 0))
        export_txt = t("common.export")
        ctk.CTkButton(top, text=export_txt, width=btn_width(export_txt, min_w=104), height=32,
                      corner_radius=8, fg_color=theme.CARD_ALT, hover_color=theme.HOVER,
                      text_color=theme.TEXT,
                      command=self._export_filtered).grid(row=0, column=2, padx=(8, 0))

        self.filters = FilterBar(
            card, self._apply_filters, self._clear_filters,
            search_placeholder=search_placeholder,
            primary_all=primary_all, secondary_all=secondary_all,
            primary_key=primary_key, secondary_key=secondary_key)
        self.filters.grid(row=1, column=0, sticky="ew", padx=20, pady=(0, 8))
        self._applied = self.filters.empty_query

        self.history = HistoryTree(card, self._history_columns(), on_edit=self._start_edit,
                                   on_delete=self._delete, on_repeat=self._repeat,
                                   on_sort=self._on_sort)
        self.history.set_sort("date", "desc")
        self.history.grid(row=3, column=0, sticky="nsew", padx=20, pady=(0, 2))

        self.hint_label = ctk.CTkLabel(
            card, text=t("tree.hint"), anchor="w",
            font=theme.font(11), text_color=theme.TEXT_MUTED,
        )
        self.hint_label.grid(row=4, column=0, sticky="w", padx=20, pady=(0, 4))

        self.pager = Pager(card, self._go_to)
        self.pager.grid(row=5, column=0, pady=(0, 8))

    def _history_controller(self):
        raise NotImplementedError

    def _history_filter_options(self) -> tuple:
        raise NotImplementedError

    def _history_row_values(self, row: dict) -> tuple:
        raise NotImplementedError

    @property
    def _history_empty_messages(self) -> tuple[str, str]:
        raise NotImplementedError

    def _history_export_rows(self, rows: list[dict]) -> list[dict]:
        raise NotImplementedError

    def _history_export_transfers(self, rows: list[dict]) -> list[dict] | None:
        return None

    def refresh(self) -> None:
        if self.filters.set_options(*self._history_filter_options()):
            self._applied[self._history_primary_key] = None
        self._load_history()

    def _apply_filters(self) -> None:
        query = self.filters.query()
        sort_kw = getattr(self, "_sort", {})
        res = self._history_controller().search(page=1, **query, **sort_kw)
        if not res.ok:
            show_message(self, res.message, t("filter.invalid_title"), "error")
            return
        self._applied = query
        self._render_history(res.data)

    def _clear_filters(self) -> None:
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
        """Fetch and render the current page using the committed filter and sort state."""
        sort_kw = getattr(self, "_sort", {})
        res = self._history_controller().search(page=self._page, **self._applied, **sort_kw)
        if res.ok:
            self._render_history(res.data)
        else:
            notify_result(self, res)

    def _render_history(self, data: dict) -> None:
        self._page, self._pages = data["page"], data["pages"]

        if self._editing_id is not None and self._history_controller().get(self._editing_id) is None:
            self._reset_form(full=True)

        filtered = t("history.filtered_tag") if data["filtered"] else ""
        self.count_label.configure(
            text=t("history.count_summary", count=data["count"],
                   filtered=filtered, total=data["total_text"]))
        self.pager.update_state(self._page, self._pages)

        filtered_empty, empty = self._history_empty_messages
        empty_text = filtered_empty if data["filtered"] else empty
        rows = [(row["id"], self._history_row_values(row)) for row in data["rows"]]
        self.history.set_rows(rows, empty_text)
        if "has_comments" in data:
            has_comments = data["has_comments"]
        else:
            has_comments = (any(row["comment"] for row in data["rows"])
                            if data["rows"] and "comment" in data["rows"][0]
                            else any(len(values) > 5 and values[5] for _, values in rows))
        self.history.set_comment_visible(has_comments)
        self.history.highlight(self._editing_id)

    def _export_filtered(self) -> None:
        sort_kw = getattr(self, "_sort", {})
        result = self._history_controller().search_all(**self._applied, **sort_kw)
        if not result.ok:
            notify_result(self, result)
            return
        rows = result.data
        if not rows:
            show_message(self, t("history.export_empty_msg"),
                         t("history.export_empty_title"), "info")
            return
        path = filedialog.asksaveasfilename(
            parent=self, title=t("history.export_dialog_title"),
            defaultextension=".xlsx", initialfile=f"finance_{self.export_name}_filtered.xlsx",
            filetypes=[("Excel", "*.xlsx")])
        if path:
            notify_result(self, self.app.export_history_rows(
                path, self._history_export_rows(rows),
                transfers=self._history_export_transfers(rows)))

    # ---------- Keyboard shortcut hooks (dispatched by MainWindow) ----------
    def shortcut_save(self) -> None:
        self._save()

    def shortcut_focus_search(self) -> None:
        self.filters.focus_search()

    def shortcut_export(self) -> None:
        self._export_filtered()

    def shortcut_cancel(self) -> None:
        self._reset_form(full=True)
