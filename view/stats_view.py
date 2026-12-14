"""Statistics tab: period summary KPIs, category donut chart, subcategory breakdown table,
closing-balance trends, two-month comparison, and monthly budget progress."""
from __future__ import annotations

import customtkinter as ctk
from tkinter import filedialog, font as tkfont, ttk
from datetime import date, timedelta

from services.i18n import t
from view import theme
from view.base_view import BaseView
from view.debt_actions import open_repayment_dialog
from view.widgets import DateEntry, DebtStrip, MultiSelectDropdown
from view.widgets.charts import BalanceTrendLineChart, CategoryDonut, MonthComparisonChart
from view.widgets.popups import notify_result, show_message
from view.widgets.utils import btn_width, get_scaling
from controller.common import format_eur

DETAIL_STYLE = "StatsBreakdown.Treeview"
PERIOD_FREE_TABS = frozenset({"compare", "budgets"})   # tabs that hide the period selector + summary strip


def _all_label() -> str:
    return t("stats.all_history")


def stats_header_is_inline(available_width: int, title_width: int,
                           controls_width: int, gap: int = 16) -> bool:
    """Whether a Statistics title and its controls fit on one row."""
    return available_width >= title_width + controls_width + gap


def month_label(year_month: str) -> str:
    """Format `'2026-10'` into a localized month-year heading (e.g. `'October 2026'`)."""
    year, month = year_month.split("-")
    return f"{t(f'calendar.month_{int(month)}')} {year}"


def comparison_month_label(year_month: str) -> str:
    """'2026-10' -> '10/2026'."""
    year, month = year_month.split("-")
    return f"{month}/{year}"

def budget_state(ratio: float | None) -> str:
    """'none' (no limit) | 'normal' (<80 %) | 'warning' (80-100 %) | 'over' (>100 %)."""
    if ratio is None:
        return "none"
    if ratio > 1:
        return "over"
    return "warning" if ratio >= 0.8 else "normal"


def budget_state_color(state: str) -> str:
    return {"normal": theme.ACCENT, "warning": theme.WARNING,
            "over": theme.DANGER}.get(state, theme.TEXT_MUTED)


def budget_row_texts(item: dict) -> tuple[str, str]:
    """Return `('spent / limit', localized_remaining_or_overspend_or_no_limit)` for a budget status dict."""
    spent = format_eur(item["spent_cents"] / 100)
    if not item["has_limit"]:
        return spent, t("stats.budget_no_limit")
    main = f"{spent} / {format_eur(item['limit_cents'] / 100)}"
    if item["overspend_cents"] > 0:
        return main, t("stats.budget_over", amount=format_eur(item["overspend_cents"] / 100))
    return main, t("stats.budget_remaining", amount=format_eur(item["remaining_cents"] / 100))


def default_comparison_months(months: list[str], today: date | None = None) -> tuple[str, str]:
    """Choose completed calendar months, falling back to the latest months with data."""
    today = today or date.today()
    last_completed = (today.replace(day=1) - timedelta(days=1)).strftime("%Y-%m")
    before_last = (date.fromisoformat(f"{last_completed}-01").replace(day=1)
                   - timedelta(days=1)).strftime("%Y-%m")
    available = sorted(set(months), reverse=True)
    if last_completed in available and before_last in available:
        return last_completed, before_last
    if len(available) >= 2:
        return available[0], available[1]
    if available:
        return available[0], available[0]
    return last_completed, before_last


class StatsView(BaseView):
    """Multi-tab analytics screen covering charts, detailed breakdowns, trends, comparisons, and budgets."""

    title_key = "nav.stats"

    # ==================================================================
    #  Build
    # ==================================================================
    def build(self) -> None:
        self._periods: dict[str, str | None] = {_all_label(): None}   # label -> 'YYYY-MM' | None
        self._debt_text = ""
        self._stats_filter_sections = {}
        self._stats_headers = {}
        self._stats_header_layout_pending = set()

        self.body.grid_columnconfigure((0, 1), weight=1, uniform="stats-details")
        self.body.grid_rowconfigure(3, weight=1)
        self._build_tabs()
        self._build_period_bar()
        self._build_cards()
        self._build_chart()
        self._build_detail_table()
        self._build_detail_filters()
        self._build_trends()
        self._build_compare()
        self._build_budgets_tab()
        self._set_active_stats_tab("chart")

    def _build_period_bar(self) -> None:
        bar = ctk.CTkFrame(self.body, fg_color="transparent")
        bar.grid(row=1, column=0, columnspan=2, sticky="ew", pady=(0, 14))
        self.period_bar = bar
        bar.grid_columnconfigure(2, weight=1)

        all_lbl = _all_label()
        ctk.CTkLabel(bar, text=t("stats.period_label"), font=theme.font(13),
                     text_color=theme.TEXT_MUTED).grid(row=0, column=0, padx=(0, 10))
        self.period_box = ctk.CTkComboBox(bar, values=[all_lbl], width=220, height=36,
                                          corner_radius=8, state="readonly",
                                          command=lambda _: self._load_dashboard())
        self.period_box.set(all_lbl)
        self.period_box.grid(row=0, column=1)
        exp_txt = t("stats.export_period")
        ctk.CTkButton(bar, text=exp_txt, width=btn_width(exp_txt, min_w=150), height=36,
                      corner_radius=8, fg_color=theme.CARD_ALT, hover_color=theme.HOVER,
                      text_color=theme.TEXT, command=self._export_period
                      ).grid(row=0, column=2, sticky="e")

    def _export_period(self) -> None:
        path = filedialog.asksaveasfilename(
            parent=self, title=t("stats.export_period"), defaultextension=".xlsx",
            initialfile=self.app.default_export_name(),
            filetypes=[("Excel", "*.xlsx")])
        if not path:
            return
        selected_month = self._selected_month()
        rows = self.app.db.get_full_history()
        if selected_month:
            rows = [row for row in rows
                    if row["date"].startswith(f"{selected_month}-")]
        notify_result(self, self.app.export_history_rows(path, rows))

    # ---------- Keyboard shortcut hooks ----------
    def shortcut_export(self) -> bool | None:
        if not self.uses_period:          # Compare / Budgets tabs don't use the period selector
            return False                  # -> fall back to MainWindow's full workbook export
        self._export_period()
        return None

    def shortcut_focus_search(self) -> None:
        if self._active_stats_tab == "detail":
            self.detail_search.focus_set()

    def _build_cards(self) -> None:
        grid = ctk.CTkFrame(self.body, fg_color="transparent")
        grid.grid(row=2, column=0, columnspan=2, sticky="ew", pady=(0, 16))
        self.period_summary_strip = grid
        grid.grid_columnconfigure((0, 1, 2, 3), weight=1, uniform="cards")
        self.wallet_cards_frame = ctk.CTkFrame(grid, fg_color="transparent")
        self.wallet_cards_frame.grid_remove()
        self.net_card = self._make_card(grid, 0, 0, t("stats.card_net"))
        self.income_card = self._make_card(grid, 0, 1, t("stats.card_income"))
        self.expense_card = self._make_card(grid, 0, 2, t("stats.card_expenses"))
        self.diff_card = self._make_card(grid, 0, 3, t("stats.card_diff"))

    @staticmethod
    def _make_card(parent, row: int, col: int, title: str) -> dict:
        """Create a uniform-height KPI summary card (title on row 0, value on row 1, subtitle on row 2)."""
        frame = ctk.CTkFrame(parent, corner_radius=theme.RADIUS, fg_color=theme.CARD)
        frame.grid(row=row, column=col, sticky="nsew",
                   padx=(0 if col == 0 else 6, 0 if col == 2 else 6),
                   pady=(0, 6) if row == 0 else (6, 0))
        frame.grid_columnconfigure(0, weight=1)
        ctk.CTkLabel(frame, text=title, anchor="w", justify="left",
                     wraplength=220, font=theme.font(13),
                     text_color=theme.TEXT_MUTED).grid(row=0, column=0, sticky="ew", padx=14, pady=(14, 0))
        value = ctk.CTkLabel(frame, text="–", anchor="w", font=theme.font(21, "bold"),
                             text_color=theme.TEXT)
        value.grid(row=1, column=0, sticky="ew", padx=14, pady=(2, 0))
        sub = ctk.CTkLabel(frame, text="", anchor="w", justify="left", wraplength=200,
                           font=theme.font(12), text_color=theme.TEXT_MUTED)
        sub.grid(row=2, column=0, sticky="ew", padx=14, pady=(0, 12))
        return {"frame": frame, "value": value, "sub": sub}

    @staticmethod
    def _set_balance(card: dict, amount: float, text: str, color: str, sub: str) -> None:
        """Populate a KPI summary card, coloring negative values with `theme.DANGER`."""
        card["value"].configure(text=text, text_color=theme.DANGER if amount < 0 else color)
        card["sub"].configure(text=sub)

    def _build_tabs(self) -> None:
        tabs = ctk.CTkFrame(self.body, fg_color=theme.CARD, corner_radius=10)
        tabs.grid(row=0, column=0, columnspan=2, sticky="ew", pady=(0, 14))
        tabs.grid_columnconfigure((0, 1, 2, 3, 4), weight=1, uniform="stats_tabs")
        self.stats_tabs = tabs
        specs = (
            ("chart", "chart_tab_button", t("stats.tab_chart")),
            ("detail", "detail_tab_button", t("stats.tab_detail")),
            ("trends", "trends_tab_button", t("stats.tab_trends")),
            ("compare", "compare_tab_button", t("stats.tab_compare")),
            ("budgets", "budgets_tab_button", t("stats.tab_budgets")),
        )
        for col, (tab_key, attr, label) in enumerate(specs):
            pad_x = (4, 2) if col == 0 else ((2, 4) if col == len(specs) - 1 else (2, 2))
            btn = ctk.CTkButton(
                tabs, text=label, width=80, height=34, corner_radius=8,
                fg_color="transparent", hover_color=theme.HOVER, text_color=theme.TEXT,
                command=lambda k=tab_key: self._set_active_stats_tab(k),
            )
            btn.grid(row=0, column=col, sticky="ew", padx=pad_x, pady=4)
            setattr(self, attr, btn)
        self.stats_content = ctk.CTkFrame(self.body, fg_color="transparent")
        self.stats_content.grid(row=3, column=0, columnspan=2, sticky="nsew")
        self.stats_content.grid_columnconfigure(0, weight=1)
        self.stats_content.grid_rowconfigure(0, weight=1)

    def _build_compare(self) -> None:
        card = ctk.CTkScrollableFrame(
            self.stats_content, corner_radius=theme.RADIUS, fg_color=theme.CARD)
        card.grid(row=0, column=0, sticky="nsew")
        card.grid_remove()
        card.grid_columnconfigure((0, 1, 2), weight=1, uniform="comparison")
        ctk.CTkLabel(card, text=t("stats.compare_title"), anchor="w",
                     font=theme.font(16, "bold"), text_color=theme.TEXT
                     ).grid(row=0, column=0, columnspan=3, sticky="w", padx=20, pady=(16, 8))
        available = self.app.stats.get_months() if self.app is not None else []
        month_a, month_b = default_comparison_months(available)
        months = list(dict.fromkeys([month_a, month_b, *sorted(available, reverse=True)]))
        display_months = [comparison_month_label(month) for month in months]
        self._compare_month_by_label = dict(zip(display_months, months))
        selectors = ctk.CTkFrame(card, fg_color="transparent")
        selectors.grid(row=1, column=0, columnspan=3, sticky="w", padx=20, pady=(0, 10))
        ctk.CTkLabel(selectors, text=t("charts.compare_month_a"), text_color=theme.TEXT_MUTED
                     ).grid(row=0, column=0, sticky="w", padx=(0, 8))
        self.compare_month_a = ctk.CTkComboBox(
            selectors, values=display_months, width=140, state="readonly")
        self.compare_month_a.set(comparison_month_label(month_a))
        self.compare_month_a.grid(row=0, column=1, sticky="w", padx=(0, 20))
        ctk.CTkLabel(selectors, text=t("charts.compare_month_b"), text_color=theme.TEXT_MUTED
                     ).grid(row=0, column=2, sticky="w", padx=(0, 8))
        self.compare_month_b = ctk.CTkComboBox(
            selectors, values=display_months, width=140, state="readonly")
        self.compare_month_b.set(comparison_month_label(month_b))
        self.compare_month_b.grid(row=0, column=3, sticky="w")
        self.compare_summaries = {}
        summary_titles = {
            "income": t("stats.compare_income"),
            "expense": t("stats.compare_expenses"),
            "result": t("stats.compare_result"),
        }
        for index, key in enumerate(("income", "expense", "result")):
            title = summary_titles[key]
            block = ctk.CTkFrame(card, corner_radius=theme.RADIUS, fg_color=theme.CARD_ALT)
            block.grid(row=2, column=index, sticky="ew", padx=(20 if index == 0 else 6,
                                                               20 if index == 2 else 6),
                       pady=(0, 12))
            ctk.CTkLabel(block, text=title, anchor="w", font=theme.font(13, "bold"),
                         text_color=theme.TEXT).pack(anchor="w", padx=14, pady=(10, 4))
            values = ctk.CTkLabel(block, text="", anchor="w", justify="left", wraplength=210,
                                  font=theme.font(12), text_color=theme.TEXT_MUTED)
            values.pack(anchor="w", padx=14)
            delta = ctk.CTkLabel(block, text="", anchor="w", font=theme.font(12, "bold"))
            delta.pack(anchor="w", padx=14, pady=(2, 10))
            self.compare_summaries[key] = {"values": values, "delta": delta}
        self.compare_tree = ttk.Treeview(card, columns=("category", "a", "b", "diff", "pct"),
                                         show="headings", height=1, style=DETAIL_STYLE)
        headings = (
            t("common.category"),
            t("charts.compare_month_a"),
            t("charts.compare_month_b"),
            t("stats.compare_col_diff_eur"),
            t("stats.compare_col_diff_pct"),
        )
        for key, text in zip(("category", "a", "b", "diff", "pct"), headings):
            anchor = "w" if key == "category" else "e"
            self.compare_tree.heading(key, text=text, anchor=anchor)
            self.compare_tree.column(key, width=220 if key == "category" else 140,
                                     anchor=anchor, stretch=key == "category")
        self.compare_tree.grid(row=3, column=0, columnspan=3, sticky="ew", padx=20, pady=(0, 12))
        self.compare_chart = MonthComparisonChart(card)
        self.compare_chart.grid(row=4, column=0, columnspan=3, sticky="ew",
                                padx=12, pady=(0, 16))
        self.compare_card = card
        self.compare_month_a.configure(command=lambda _: self._refresh_compare())
        self.compare_month_b.configure(command=lambda _: self._refresh_compare())

    def _build_budgets_tab(self) -> None:
        card = ctk.CTkScrollableFrame(
            self.stats_content, corner_radius=theme.RADIUS, fg_color=theme.CARD)
        card.grid(row=0, column=0, sticky="nsew")
        card.grid_remove()
        card.grid_columnconfigure(0, weight=1)
        self.budgets_card = card
        self._budgets_expanded: set[int] = set()
        self._budget_sections: dict[int, dict] = {}
        self._budget_month_by_label: dict[str, str] = {}
        header = ctk.CTkFrame(card, fg_color="transparent")
        header.grid(row=0, column=0, sticky="ew", padx=20, pady=(16, 8))
        ctk.CTkLabel(header, text=t("stats.tab_budgets"), anchor="w", font=theme.font(16, "bold"),
                     text_color=theme.TEXT).grid(row=0, column=0, sticky="w", padx=(0, 20))
        ctk.CTkLabel(header, text=t("stats.budgets_month"), text_color=theme.TEXT_MUTED
                     ).grid(row=0, column=1, sticky="w", padx=(0, 8))
        self.budget_month_box = ctk.CTkComboBox(
            header, values=[], width=140, state="readonly",
            command=lambda _: self._render_budgets())
        self.budget_month_box.grid(row=0, column=2, sticky="w")
        self.budgets_rows = ctk.CTkFrame(card, fg_color="transparent")
        self.budgets_rows.grid(row=1, column=0, sticky="ew", padx=20, pady=(0, 16))
        self.budgets_rows.grid_columnconfigure(0, weight=1)
        self._load_budget_months()

    def _load_budget_months(self) -> None:
        current = date.today().strftime("%Y-%m")
        months = self.app.stats.get_months() if self.app is not None else []
        ordered = sorted({*months, current}, reverse=True)
        self._budget_month_by_label = {comparison_month_label(m): m for m in ordered}
        previous = self.budget_month_box.get()
        self.budget_month_box.configure(values=list(self._budget_month_by_label))
        self.budget_month_box.set(previous if previous in self._budget_month_by_label
                                  else comparison_month_label(current))

    def _selected_budget_month(self) -> str:
        return self._budget_month_by_label.get(
            self.budget_month_box.get(), date.today().strftime("%Y-%m"))

    def _render_budgets(self) -> None:
        if self.app is None or not hasattr(self, "budgets_rows"):
            return
        for child in self.budgets_rows.winfo_children():
            child.destroy()
        self._budget_sections.clear()
        status = self.app.budgets.get_budget_status(self._selected_budget_month())
        if not any(c["has_limit"] or any(s["has_limit"] for s in c["subcategories"])
                   for c in status):
            ctk.CTkLabel(
                self.budgets_rows, anchor="w", justify="left", wraplength=600,
                text_color=theme.TEXT_MUTED, text=t("stats.budgets_empty")
            ).grid(row=0, column=0, sticky="w", pady=12)
            return
        self._budgets_expanded &= {c["id"] for c in status}
        for index, item in enumerate(status):
            self._build_budget_item(index, item)

    def _build_budget_item(self, index: int, item: dict) -> None:
        category_id = item["id"]
        box = ctk.CTkFrame(self.budgets_rows, corner_radius=8, fg_color=theme.CARD_ALT)
        box.grid(row=index, column=0, sticky="ew", pady=3)
        box.grid_columnconfigure(0, weight=1)
        line = ctk.CTkFrame(box, fg_color="transparent")
        line.grid(row=0, column=0, sticky="ew", padx=8, pady=4)
        children = ctk.CTkFrame(box, fg_color="transparent")
        children.grid(row=1, column=0, sticky="ew", padx=8, pady=(0, 6))
        children.grid_columnconfigure(0, weight=1)
        arrow = None
        if item["subcategories"]:
            arrow = ctk.CTkButton(
                line, text="▾", width=28, height=28, fg_color="transparent",
                hover_color=theme.HOVER, text_color=theme.TEXT,
                command=lambda: self._toggle_budget_children(category_id))
        self._budget_line(line, item, arrow=arrow)
        self._budget_sections[category_id] = {
            "arrow": arrow, "children": children, "item": item, "built": False}
        self._set_budget_children(category_id, category_id in self._budgets_expanded)

    def _toggle_budget_children(self, category_id: int) -> None:
        self._set_budget_children(category_id, category_id not in self._budgets_expanded)

    def _set_budget_children(self, category_id: int, expanded: bool) -> None:
        section = self._budget_sections[category_id]
        if section["arrow"] is not None:
            section["arrow"].configure(text="▴" if expanded else "▾")
        if expanded:
            if not section["built"]:                      # lazy: subcategory lines on first expand
                for index, sub in enumerate(section["item"]["subcategories"]):
                    row = ctk.CTkFrame(section["children"], fg_color="transparent")
                    row.grid(row=index, column=0, sticky="ew")
                    self._budget_line(row, sub, indent=18)
                section["built"] = True
            section["children"].grid()
            self._budgets_expanded.add(category_id)
        else:
            section["children"].grid_remove()
            self._budgets_expanded.discard(category_id)

    @staticmethod
    def _budget_line(parent, item: dict, *, arrow=None, indent: int = 0) -> None:
        """One category/subcategory line: [arrow] name | progress bar | spent / limit | remaining or overspend."""
        parent.grid_columnconfigure(0, minsize=28)
        parent.grid_columnconfigure(2, weight=1)
        parent.grid_columnconfigure(3, minsize=175)
        parent.grid_columnconfigure(4, minsize=155)
        state = budget_state(item["ratio"])
        if arrow is not None:
            arrow.grid(row=0, column=0, sticky="w")
        ctk.CTkLabel(parent, text=item["name"], anchor="w", justify="left",
                     width=185 - indent, wraplength=175 - indent,
                     font=theme.font(13, "bold" if arrow is not None else "normal"),
                     text_color=theme.TEXT
                     ).grid(row=0, column=1, sticky="w", padx=(max(indent, 6), 8), pady=4)
        if item["has_limit"]:
            bar = ctk.CTkProgressBar(parent, height=10, progress_color=budget_state_color(state))
            bar.set(min(item["ratio"], 1.0))              # visually capped at 100 %
            bar.grid(row=0, column=2, sticky="ew", padx=(0, 12))
        amount, status = budget_row_texts(item)
        ctk.CTkLabel(parent, text=amount, anchor="e", text_color=theme.TEXT_MUTED
                     ).grid(row=0, column=3, sticky="e")
        ctk.CTkLabel(parent, text=status, anchor="e",
                     font=theme.font(13, "bold" if state == "over" else "normal"),
                     text_color=theme.DANGER if state == "over" else theme.TEXT_MUTED
                     ).grid(row=0, column=4, sticky="e", padx=(8, 0))


    def _refresh_compare(self) -> None:
        if not hasattr(self, "compare_month_a") or self.app is None:
            return
        month_a = self._compare_month_by_label[self.compare_month_a.get()]
        month_b = self._compare_month_by_label[self.compare_month_b.get()]
        data = self.app.stats.get_month_comparison(month_a, month_b)
        totals = data["totals"]
        income_delta = totals["income_a"] - totals["income_b"]
        expense_delta = totals["expense_a"] - totals["expense_b"]
        result_delta = totals["a"] - totals["b"]

        def signed_eur(cents: int) -> str:
            sign = "+" if cents >= 0 else "−"
            return f"{sign}{format_eur(abs(cents) / 100)}"

        for key, amount_a, amount_b, delta in (
                ("income", totals["income_a"], totals["income_b"], income_delta),
                ("expense", totals["expense_a"], totals["expense_b"], expense_delta),
                ("result", totals["a"], totals["b"], result_delta)):
            block = self.compare_summaries[key]
            block["values"].configure(
                text=t("stats.compare_values",
                       a=format_eur(amount_a / 100),
                       b=format_eur(amount_b / 100)))
            block["delta"].configure(
                text=t("stats.compare_delta", delta=signed_eur(delta)),
                text_color=theme.SUCCESS if delta >= 0 else theme.DANGER)
        self.compare_tree.delete(*self.compare_tree.get_children())
        self.compare_tree.configure(height=max(1, len(data["categories"])))
        self.compare_chart.update_data(
            data["categories"],
            t("stats.compare_legend_a", month=comparison_month_label(month_a)),
            t("stats.compare_legend_b", month=comparison_month_label(month_b)))
        self.compare_chart.configure(height=max(260, 46 * max(len(data["categories"]), 1)))
        if not data["categories"]:
            self.compare_tree.insert("", "end", values=(t("stats.compare_no_data"), "", "", "", ""))
            return
        for row in data["categories"]:
            pct = "—" if row["difference_percent"] is None else f"{row['difference_percent']:.1f}%".replace(".", ",")
            self.compare_tree.insert("", "end", values=(
                row["category"], f"{row['amount_a_cents']/100:.2f} €".replace(".", ","),
                f"{row['amount_b_cents']/100:.2f} €".replace(".", ","),
                f"{row['difference_cents']/100:+.2f} €".replace(".", ","), pct))

    def _set_active_stats_tab(self, tab: str) -> None:
        cards = {
            "chart": self.chart_card,
            "detail": self.detail_card,
            "trends": self.trends_card,
            "compare": self.compare_card,
            "budgets": self.budgets_card,
        }
        if tab not in cards:
            raise ValueError(f"Unknown statistics tab: {tab}")
        self._active_stats_tab = tab
        self.uses_period = tab not in PERIOD_FREE_TABS
        if hasattr(self, "period_bar"):
            (self.period_bar.grid if self.uses_period else self.period_bar.grid_remove)()
            (self.period_summary_strip.grid if self.uses_period
             else self.period_summary_strip.grid_remove)()
            self.period_box.configure(state="readonly")
        if tab == "compare":
            self._refresh_compare()
        elif tab == "budgets":
            self._render_budgets()
        for key, card in cards.items():
            if key == tab:
                card.grid()
            else:
                card.grid_remove()
        buttons = {
            "chart": self.chart_tab_button,
            "detail": self.detail_tab_button,
            "trends": self.trends_tab_button,
            "compare": self.compare_tab_button,
            "budgets": self.budgets_tab_button,
        }
        for key, button in buttons.items():
            selected = key == tab
            button.configure(
                fg_color=theme.ACCENT if selected else "transparent",
                hover_color=theme.ACCENT_HOVER if selected else theme.HOVER,
                text_color="#ffffff" if selected else theme.TEXT)

    def _build_chart(self) -> None:
        card = ctk.CTkFrame(self.stats_content, corner_radius=theme.RADIUS, fg_color=theme.CARD)
        card.grid(row=0, column=0, sticky="nsew")
        self.chart_card = card
        card.grid_columnconfigure(0, weight=1)
        card.grid_rowconfigure(1, weight=1)

        self.chart_title = ctk.CTkLabel(card, text=t("stats.chart_title"), anchor="w",
                                        font=theme.font(16, "bold"), text_color=theme.TEXT)
        self.chart_title.grid(row=0, column=0, sticky="ew", padx=20, pady=(16, 0))
        self.chart = CategoryDonut(card)                  # Matplotlib FigureCanvas initialized here
        self.chart.grid(row=1, column=0, sticky="nsew", padx=12, pady=(4, 12))

    def _build_trends(self) -> None:
        card = ctk.CTkFrame(self.stats_content, corner_radius=theme.RADIUS, fg_color=theme.CARD)
        card.grid(row=0, column=0, sticky="nsew")
        self.trends_card = card
        card.grid_columnconfigure(0, weight=1)
        card.grid_rowconfigure(2, weight=1)
        self.trends_header = ctk.CTkFrame(card, fg_color="transparent")
        self.trends_header.grid(row=0, column=0, sticky="ew", padx=20, pady=(16, 8))
        self.trends_header.grid_columnconfigure(0, weight=1)
        self.trends_title = ctk.CTkLabel(
            self.trends_header,
            text=t("stats.trends_title"),
            anchor="w", font=theme.font(16, "bold"), text_color=theme.TEXT)
        self.trends_title.grid(row=0, column=0, sticky="w")
        trend_toggle, trend_advanced = self._create_stats_filter_section(
            "trends", self.trends_header, card)
        trend_toggle.grid(row=0, column=1, sticky="e")
        trend_advanced.grid(row=1, column=0, columnspan=2, sticky="w", padx=20, pady=(0, 8))
        trend_advanced.grid_remove()
        self.trend_date_from = DateEntry(trend_advanced, width=110, allow_empty=True)
        self.trend_date_from.grid(row=0, column=0, padx=(0, 8))
        self.trend_date_from.entry.bind("<Return>", lambda _: self._apply_trend_filters())
        self.trend_date_to = DateEntry(trend_advanced, width=110, allow_empty=True)
        self.trend_date_to.grid(row=0, column=1, padx=(0, 8))
        self.trend_date_to.entry.bind("<Return>", lambda _: self._apply_trend_filters())
        apply_txt = t("common.apply")
        ctk.CTkButton(
            trend_advanced, text=apply_txt, width=btn_width(apply_txt, min_w=100), height=34,
            corner_radius=8, fg_color=theme.ACCENT, hover_color=theme.ACCENT_HOVER,
            command=self._apply_trend_filters).grid(row=0, column=2, padx=(0, 8))
        clear_txt = t("common.clear")
        ctk.CTkButton(
            trend_advanced, text=clear_txt, width=btn_width(clear_txt, min_w=100), height=34,
            corner_radius=8, fg_color=theme.CARD_ALT, hover_color=theme.HOVER, text_color=theme.TEXT,
            command=self._clear_trend_filters).grid(row=0, column=3)
        self.trend_advanced = trend_advanced
        self._stats_headers["trends"] = (self.trends_header, self.trends_title, trend_toggle)
        self.trends_header.bind(
            "<Configure>", lambda _: self._schedule_stats_header_layout("trends"), add="+")
        self._applied_trend_from = ""
        self._applied_trend_to = ""
        self.trends_chart = BalanceTrendLineChart(card)
        self.trends_chart.grid(row=2, column=0, sticky="nsew", padx=12, pady=(4, 12))
        ctk.CTkLabel(
            card, text=t("stats.trends_note"),
            anchor="w", justify="left", wraplength=660,
            font=theme.font(11), text_color=theme.TEXT_MUTED
        ).grid(row=3, column=0, sticky="ew", padx=16, pady=(0, 12))

    def _apply_trend_filters(self) -> None:
        date_from = self.trend_date_from.get().strip()
        date_to = self.trend_date_to.get().strip()
        try:
            trends = self.app.stats.get_trends(
                self._selected_month(), date_from, date_to)
        except ValueError as error:
            show_message(self, str(error), title=t("stats.invalid_date_range_title"),
                         kind="warning")
            return
        self._applied_trend_from = date_from
        self._applied_trend_to = date_to
        self._refresh_stats_filter_toggle(
            "trends", int(bool(date_from or date_to)))
        self.trends_chart.update_data(trends)
        self._set_trend_title(trends)

    def _clear_trend_filters(self) -> None:
        self.trend_date_from.clear()
        self.trend_date_to.clear()
        self._apply_trend_filters()

    def _selected_month(self) -> str | None:
        return self._periods.get(self.period_box.get())

    def _set_trend_title(self, trends: dict) -> None:
        self.trends_title.configure(text=t("stats.trends_title"))

    def _refresh_trends(self) -> None:
        trends = self.app.stats.get_trends(
            self._selected_month(), self._applied_trend_from, self._applied_trend_to)
        self._refresh_stats_filter_toggle(
            "trends", int(bool(self._applied_trend_from or self._applied_trend_to)))
        self.trends_chart.update_data(trends)
        self._set_trend_title(trends)

    def _create_stats_filter_section(self, name: str, parent,
                                     advanced_parent=None) -> tuple[ctk.CTkButton, ctk.CTkFrame]:
        init_txt = t("filter.toggle", arrow="▾")
        button = ctk.CTkButton(
            parent, text=init_txt, width=btn_width(init_txt, min_w=120), height=34, corner_radius=8,
            fg_color=theme.CARD_ALT, hover_color=theme.HOVER, text_color=theme.TEXT,
            command=lambda: self._toggle_stats_filter_section(name))
        advanced = ctk.CTkFrame(advanced_parent or parent, fg_color="transparent")
        self._stats_filter_sections[name] = {
            "button": button, "advanced": advanced, "expanded": False,
        }
        return button, advanced

    def _schedule_stats_header_layout(self, name: str) -> None:
        if name in self._stats_header_layout_pending:
            return
        self._stats_header_layout_pending.add(name)
        self.after_idle(lambda: self._layout_stats_header(name))

    def _layout_stats_header(self, name: str, available_width: int | None = None) -> None:
        self._stats_header_layout_pending.discard(name)
        if not self.winfo_exists():
            return
        header, title, controls = self._stats_headers[name]
        if not header.winfo_exists():
            return
        width = available_width if available_width is not None else header.winfo_width()
        if width <= 1:
            return
        header.update_idletasks()
        inline = stats_header_is_inline(
            width, title.winfo_reqwidth(), controls.winfo_reqwidth())
        if inline:
            title.grid_configure(row=0, column=0, columnspan=1, sticky="w")
            controls.grid_configure(row=0, column=1, sticky="e")
        else:
            title.grid_configure(row=0, column=0, columnspan=2, sticky="w")
            controls.grid_configure(row=1, column=0, columnspan=2, sticky="w", pady=(6, 0))

    def _toggle_stats_filter_section(self, name: str) -> None:
        section = self._stats_filter_sections[name]
        section["expanded"] = not section["expanded"]
        if section["expanded"]:
            section["advanced"].grid()
        else:
            section["advanced"].grid_remove()
        self._refresh_stats_filter_toggle(name)

    def _refresh_stats_filter_toggle(self, name: str, active_count: int = 0) -> None:
        section = self._stats_filter_sections[name]
        arrow = "▴" if section["expanded"] else "▾"
        txt = (t("filter.toggle_count", n=active_count, arrow=arrow)
               if active_count else t("filter.toggle", arrow=arrow))
        section["button"].configure(text=txt, width=btn_width(txt, min_w=120))

    def _build_detail_filters(self) -> None:
        self.detail_header = ctk.CTkFrame(self.detail_card, fg_color="transparent")
        self.detail_header.grid(row=0, column=0, columnspan=2,
                                sticky="ew", padx=16, pady=(14, 8))
        self.detail_header.grid_columnconfigure(0, weight=1)
        title = ctk.CTkLabel(
            self.detail_header, text=t("stats.detail_title"), anchor="w",
            font=theme.font(16, "bold"), text_color=theme.TEXT)
        title.grid(row=0, column=0, sticky="w")
        filters = ctk.CTkFrame(self.detail_header, fg_color="transparent")
        filters.grid(row=0, column=1, sticky="e")
        filters.grid_columnconfigure(0, weight=1)
        self.detail_search = ctk.CTkEntry(
            filters, width=260, height=34, corner_radius=8,
            placeholder_text=t("stats.search_placeholder"))
        self.detail_search.grid(row=0, column=0, sticky="ew")
        self.detail_search.bind("<Return>", lambda _: self._render_detail_table())
        search_txt = t("common.search")
        ctk.CTkButton(
            filters, text=search_txt, width=btn_width(search_txt, min_w=100), height=34,
            corner_radius=8, fg_color=theme.ACCENT, hover_color=theme.ACCENT_HOVER,
            command=self._render_detail_table).grid(row=0, column=1, padx=(8, 0))
        detail_toggle, detail_advanced = self._create_stats_filter_section(
            "detail", filters, self.detail_card)
        detail_toggle.grid(row=0, column=2, padx=(8, 0))
        detail_advanced.grid(row=1, column=0, columnspan=2,
                             sticky="w", padx=16, pady=(0, 8))
        detail_advanced.grid_remove()
        self.category_filter = MultiSelectDropdown(
            detail_advanced, t("stats.filter_categories"), self._render_detail_table, width=190)
        self.category_filter.grid(row=0, column=0, padx=(0, 8))
        self.subcategory_filter = MultiSelectDropdown(
            detail_advanced, t("stats.filter_subcategories"), self._render_detail_table, width=220)
        self.subcategory_filter.grid(row=0, column=1, padx=(0, 8))
        clear_txt = t("common.clear")
        ctk.CTkButton(
            detail_advanced, text=clear_txt, width=btn_width(clear_txt, min_w=100), height=34,
            corner_radius=8, fg_color=theme.CARD_ALT, hover_color=theme.HOVER, text_color=theme.TEXT,
            command=self._clear_detail_filters).grid(row=0, column=2)
        self.detail_advanced = detail_advanced
        self._stats_headers["detail"] = (self.detail_header, title, filters)
        self.detail_header.bind(
            "<Configure>", lambda _: self._schedule_stats_header_layout("detail"), add="+")

    def _clear_detail_filters(self) -> None:
        self.detail_search.delete(0, "end")
        self.category_filter.clear(notify=False)
        self.subcategory_filter.clear(notify=False)
        self._render_detail_table()

    def _build_detail_table(self) -> None:
        card = ctk.CTkFrame(self.stats_content, corner_radius=theme.RADIUS, fg_color=theme.CARD)
        card.grid(row=0, column=0, sticky="nsew")
        self.detail_card = card
        card.grid_columnconfigure(0, weight=1)
        card.grid_rowconfigure(2, weight=1)

        scaling = get_scaling(self)
        family = theme.font().cget("family")
        self._detail_fonts = {
            "body": tkfont.Font(family=family, size=-round(14 * scaling)),
            "heading": tkfont.Font(family=family, size=-round(12 * scaling), weight="bold"),
        }
        style = ttk.Style(self)
        style.theme_use("clam")
        style.configure(DETAIL_STYLE, background=theme.CARD_ALT, fieldbackground=theme.CARD_ALT,
                        foreground=theme.TEXT, borderwidth=0, relief="flat",
                        rowheight=round(34 * scaling), font=self._detail_fonts["body"])
        style.map(DETAIL_STYLE, background=[("selected", theme.NAV_ACTIVE)],
                  foreground=[("selected", theme.TEXT)])
        style.layout(DETAIL_STYLE, [("Treeview.treearea", {"sticky": "nswe"})])
        style.configure(f"{DETAIL_STYLE}.Heading", background=theme.CARD,
                        foreground=theme.TEXT_MUTED, font=self._detail_fonts["heading"],
                        relief="flat", borderwidth=0, padding=(8, 6))
        style.map(f"{DETAIL_STYLE}.Heading", background=[("active", theme.CARD)])

        self.detail_tree = ttk.Treeview(
            card, columns=("item", "amount", "expenses"),
            show="headings", selectmode="browse", style=DETAIL_STYLE)
        self.detail_tree.heading("item", text=t("stats.detail_col_item"), anchor="w")
        self.detail_tree.heading("amount", text=t("common.amount"), anchor="e")
        self.detail_tree.heading("expenses", text=t("stats.detail_col_pct"), anchor="e")
        self.detail_tree.column("item", width=185, minwidth=115, anchor="w", stretch=True)
        self.detail_tree.column("amount", width=88, minwidth=78, anchor="e", stretch=False)
        self.detail_tree.column("expenses", width=96, minwidth=84, anchor="e", stretch=False)
        self.detail_tree.tag_configure("odd", background=theme.CARD)
        self.detail_tree.grid(row=2, column=0, sticky="nsew", padx=(12, 0), pady=(0, 2))
        self.detail_scroll = ctk.CTkScrollbar(card, command=self.detail_tree.yview)
        self.detail_tree.configure(yscrollcommand=self.detail_scroll.set)
        self.detail_scroll.grid(row=2, column=1, sticky="ns", padx=(4, 12), pady=(0, 2))
        ctk.CTkLabel(card, text=t("stats.detail_note"),
                     anchor="w", justify="left", wraplength=660,
                     font=theme.font(11), text_color=theme.TEXT_MUTED
                     ).grid(row=3, column=0, columnspan=2, sticky="w", padx=14, pady=(4, 10))
        self._detail_rows: list[dict] = []

    # ==================================================================
    #  Data loading
    # ==================================================================
    def refresh(self) -> None:
        self._load_periods()
        self._load_dashboard()
        self._load_budget_months()
        if self._active_stats_tab == "budgets":
            self._render_budgets()
            
    def _load_periods(self) -> None:
        months = self.app.stats.get_months()                       # newest first
        all_lbl = _all_label()
        self._periods = {all_lbl: None, **{month_label(m): m for m in months}}
        self.period_box.configure(values=list(self._periods))
        if self.period_box.get() not in self._periods:             # e.g. selected month's last entry was deleted
            self.period_box.set(all_lbl)

    def _load_dashboard(self) -> None:
        label = self.period_box.get()
        d = self.app.stats.get_dashboard(self._periods.get(label))
        net_sub = self.app.get_net_available_explanation()
        self._set_balance(self.net_card, d["net"], d["net_text"], theme.TEXT, net_sub)
        self._set_balance(self.income_card, d["total_income"], d["total_income_text"],
                          theme.SUCCESS, "")
        self._set_balance(self.expense_card, d["total_expenses"], d["total_text"],
                          theme.DANGER, "")
        difference = d["total_income"] - d["total_expenses"]
        difference_text = f"{difference:+,.2f} €".replace(",", "X").replace(".", ",").replace("X", ".")
        self._set_balance(self.diff_card, difference, difference_text,
                          theme.TEXT, "")

        # --- Charts & detail breakdown ---
        self.chart_title.configure(text=t("stats.chart_title_period", period=label))
        self.chart.update_data(d["breakdown"], d["total_text"])
        self._refresh_trends()
        self._set_detail_options(d["detail_breakdown"])
        self._detail_rows = d["detail_breakdown"]
        self._render_detail_table()

    def _set_detail_options(self, rows: list[dict]) -> None:
        """Update multi-select filter options while retaining any previously selected IDs that still exist."""
        categories = {row["category_id"]: row["category"] for row in rows}
        subcategories = {row["subcategory_id"]: f"{row['category']} · {row['subcategory']}"
                         for row in rows if row["subcategory_id"] is not None}
        self.category_filter.set_options(sorted(categories.items(), key=lambda item: item[1]))
        self.subcategory_filter.set_options(sorted(subcategories.items(), key=lambda item: item[1]))

    def _render_detail_table(self) -> None:
        if not hasattr(self, "detail_tree"):
            return
        self._refresh_stats_filter_toggle(
            "detail", int(self.category_filter.selected_ids() is not None)
            + int(self.subcategory_filter.selected_ids() is not None))
        rows = self.app.stats.filter_detail_rows(
            self._detail_rows, self.category_filter.selected_ids(),
            self.subcategory_filter.selected_ids())
        terms = self.detail_search.get().casefold().split()
        if terms:
            rows = [row for row in rows
                    if all(term in f"{row['category']} {row['subcategory']}".casefold()
                           for term in terms)]
        self.detail_tree.delete(*self.detail_tree.get_children())
        if not rows:
            self.detail_tree.insert("", "end", iid="empty",
                                    values=(t("stats.detail_empty"), "", ""))
            return
        for index, row in enumerate(rows):
            item = row["category"]
            if row["subcategory"]:
                item += f" · {row['subcategory']}"
            self.detail_tree.insert(
                "", "end", iid=f"{row['category_id']}:{row['subcategory_id'] or 0}",
                values=(item, row["amount_text"], row["expense_percent_text"]),
                tags=("odd",) if index % 2 else ())

    # ==================================================================
    #  Debt repayment helper
    # ==================================================================
    def _repay(self) -> None:
        """Open the debt repayment/deposit dialog (subscribed views refresh automatically via `notifier`)."""
        open_repayment_dialog(self, self.app)
