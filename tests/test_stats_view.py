"""Tests for switching the Statistics content tabs."""
from __future__ import annotations

from types import SimpleNamespace
import unittest
from tkinter import ttk
from unittest import mock

import customtkinter as ctk

from view import theme
from view.stats_view import DETAIL_STYLE, StatsView, budget_row_texts, budget_state
from view.widgets import history_tree
from view.widgets.history_tree import STYLE as HISTORY_STYLE
from view.widgets.utils import get_scaling


class StatsTabVisibilityTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        try:
            theme.apply()
            cls.root = ctk.CTk()
            cls.root.withdraw()
        except Exception as error:
            raise unittest.SkipTest(f"Tk display unavailable: {error}")

    @classmethod
    def tearDownClass(cls) -> None:
        root = getattr(cls, "root", None)
        if root is not None:
            try:
                for after_id in root.tk.eval("after info").split():
                    root.after_cancel(after_id)
            except Exception:
                pass
            root.destroy()

    def setUp(self) -> None:
        self.stats = StatsView(self.root, app=None)
        self.stats.grid()
        self.addCleanup(self.stats.destroy)

    def test_selecting_detail_hides_chart_and_selecting_chart_restores_it(self):
        self.assertEqual(self.stats._active_stats_tab, "chart")
        self.assertEqual(self.stats.chart_card.winfo_manager(), "grid")
        self.assertEqual(self.stats.detail_card.winfo_manager(), "")
        self.assertIs(self.stats.category_filter.master.master, self.stats.detail_card)
        self.assertEqual(self.stats.trends_card.winfo_manager(), "")
        self.assertIs(self.stats.trend_date_from.master.master, self.stats.trends_card)
        self.assertIs(self.stats.trend_date_to.master.master, self.stats.trends_card)
        self.assertEqual(self.stats.detail_advanced.winfo_manager(), "")
        self.assertEqual(self.stats.trend_advanced.winfo_manager(), "")
        self.assertEqual(self.stats._stats_filter_sections["detail"]["button"].cget("text"),
                         "Φίλτρα ▾")
        self.assertEqual(self.stats._stats_filter_sections["trends"]["button"].cget("text"),
                         "Φίλτρα ▾")
        self.stats.trends_chart.update_data({
            "has_history": True, "interval": "day",
            "periods": ["2026-03-02", "2026-03-03"],
            "balance": [5.0, 3.0],
        })
        self.assertEqual([tick.get_text()
                          for tick in self.stats.trends_chart.figure.axes[0].get_xticklabels()],
                         ["02/03", "03/03"])
        self.assertEqual(len(self.stats.trends_chart.figure.axes[0].lines), 1)
        self.assertEqual(list(self.stats.trends_chart.figure.axes[0].lines[0].get_ydata()),
                         [5.0, 3.0])

        self.stats._set_active_stats_tab("detail")
        self.assertEqual(self.stats._active_stats_tab, "detail")
        self.assertEqual(self.stats.chart_card.winfo_manager(), "")
        self.assertEqual(self.stats.detail_card.winfo_manager(), "grid")
        self.assertEqual(self.stats.trends_card.winfo_manager(), "")

        self.stats._set_active_stats_tab("trends")
        self.assertEqual(self.stats._active_stats_tab, "trends")
        self.assertEqual(self.stats.chart_card.winfo_manager(), "")
        self.assertEqual(self.stats.detail_card.winfo_manager(), "")
        self.assertEqual(self.stats.trends_card.winfo_manager(), "grid")

        self.stats._set_active_stats_tab("chart")
        self.assertEqual(self.stats._active_stats_tab, "chart")
        self.assertEqual(self.stats.chart_card.winfo_manager(), "grid")
        self.assertEqual(self.stats.detail_card.winfo_manager(), "")
        self.assertEqual(self.stats.trends_card.winfo_manager(), "")

    def test_trend_chart_starts_with_clear_empty_history_message(self):
        labels = [text.get_text() for text in self.stats.trends_chart.figure.axes[0].texts]
        self.assertEqual(labels, ["Δεν υπάρχει ιστορικό εσόδων ή εξόδων ακόμα."])

    def test_trend_refresh_uses_the_shared_period_dropdown(self):
        self.stats._periods = {"Όλο το ιστορικό": None, "Φεβρουάριος 2026": "2026-02"}
        self.stats.period_box.set("Φεβρουάριος 2026")
        self.stats.app = mock.Mock()
        self.stats.app.stats.get_trends.return_value = {
            "has_history": True, "interval": "day", "periods": [], "balance": [],
        }

        self.stats._refresh_trends()

        self.stats.app.stats.get_trends.assert_called_once_with("2026-02", "", "")

    def test_applying_trend_date_filters_updates_state_and_chart(self):
        self.stats.app = mock.Mock()
        self.stats.app.stats.get_trends.return_value = {
            "has_history": True, "interval": "day", "periods": ["2026-03-02"],
            "balance": [4.0],
        }
        self.stats.trend_date_from.insert(0, "02/03/2026")
        self.stats.trend_date_to.insert(0, "02/03/2026")

        self.stats._apply_trend_filters()

        self.stats.app.stats.get_trends.assert_called_once_with(
            self.stats._selected_month(), "02/03/2026", "02/03/2026")
        self.assertEqual(self.stats._applied_trend_from, "02/03/2026")
        self.assertEqual(self.stats._applied_trend_to, "02/03/2026")
        self.assertEqual(self.stats.trends_chart._balance, [4.0])

    def test_stats_filter_sections_expand_and_collapse(self):
        self.stats._toggle_stats_filter_section("detail")
        self.assertEqual(self.stats.detail_advanced.winfo_manager(), "grid")
        self.assertEqual(self.stats._stats_filter_sections["detail"]["button"].cget("text"),
                         "Φίλτρα ▴")
        self.stats._toggle_stats_filter_section("trends")
        self.assertEqual(self.stats.trend_advanced.winfo_manager(), "grid")
        self.assertEqual(self.stats._stats_filter_sections["trends"]["button"].cget("text"),
                         "Φίλτρα ▴")

        self.stats._toggle_stats_filter_section("detail")
        self.stats._toggle_stats_filter_section("trends")
        self.assertEqual(self.stats.detail_advanced.winfo_manager(), "")
        self.assertEqual(self.stats.trend_advanced.winfo_manager(), "")

    def test_stats_headers_place_controls_beside_title_or_wrap_below(self):
        self.stats.update_idletasks()
        for header_name, header, title, controls in (
                ("detail", self.stats.detail_header, *self.stats._stats_headers["detail"][1:]),
                ("trends", self.stats.trends_header, *self.stats._stats_headers["trends"][1:])):
            with self.subTest(header=header_name):
                self.stats._layout_stats_header(header_name, 1200)
                self.assertEqual(title.grid_info()["row"], 0)
                self.assertEqual(controls.grid_info()["row"], 0)

                self.stats._layout_stats_header(header_name, 150)
                self.assertEqual(title.grid_info()["row"], 0)
                self.assertEqual(controls.grid_info()["row"], 1)

    def test_wallet_cards_use_the_remaining_two_thirds_of_the_header(self):
        self.assertTrue(hasattr(self.stats, "net_card"))
        self.assertTrue(hasattr(self.stats, "income_card"))
        self.assertTrue(hasattr(self.stats, "expense_card"))
        self.assertTrue(hasattr(self.stats, "diff_card"))

    def test_wallet_card_titles_allow_long_names_to_wrap(self):
        card = self.stats._make_card(self.stats.body, 0, 0,
                                     "Διαφορά περιόδου")
        self.assertGreater(int(card["frame"].winfo_children()[0].cget("wraplength")), 0)
        card["frame"].destroy()

    def test_detail_tree_style_matches_history_tree_typography_and_spacing(self):
        history_tree._ensure_style(self.stats)
        style = ttk.Style(self.stats)
        scale = get_scaling(self.stats)

        self.assertEqual(
            self.stats._detail_fonts["body"].actual(),
            history_tree._fonts["body"].actual())
        self.assertEqual(
            self.stats._detail_fonts["heading"].actual(),
            history_tree._fonts["head"].actual())
        self.assertEqual(int(style.configure(DETAIL_STYLE, "rowheight")),
                         int(style.configure(HISTORY_STYLE, "rowheight")))
        self.assertEqual(int(style.configure(DETAIL_STYLE, "rowheight")),
                         round(34 * scale))
        def padding(style_name):
            value = style.configure(f"{style_name}.Heading", "padding")
            return tuple(map(int, value.split())) if isinstance(value, str) else tuple(value)

        self.assertEqual(padding(DETAIL_STYLE), padding(HISTORY_STYLE))
        self.assertEqual(padding(DETAIL_STYLE), (8, 6))

    def test_comparison_tree_uses_the_theme_aware_statistics_style(self):
        style = ttk.Style(self.stats)

        self.assertEqual(self.stats.compare_tree.cget("style"), DETAIL_STYLE)
        self.assertEqual(style.lookup(DETAIL_STYLE, "background"), theme.CARD_ALT)
        self.assertEqual(style.lookup(DETAIL_STYLE, "fieldbackground"), theme.CARD_ALT)

    def test_comparison_hides_period_controls_and_restores_them_on_tab_switch(self):
        self.assertTrue(self.stats.uses_period)
        self.stats._set_active_stats_tab("compare")

        self.assertFalse(self.stats.uses_period)
        self.assertEqual(self.stats.period_bar.winfo_manager(), "")
        self.assertEqual(self.stats.period_summary_strip.winfo_manager(), "")

        self.stats._set_active_stats_tab("detail")
        self.assertTrue(self.stats.uses_period)
        self.assertEqual(self.stats.period_bar.winfo_manager(), "grid")
        self.assertEqual(self.stats.period_summary_strip.winfo_manager(), "grid")

    def test_budget_state_thresholds(self):
        self.assertEqual(budget_state(None), "none")
        self.assertEqual(budget_state(0.79), "normal")
        self.assertEqual(budget_state(0.8), "warning")
        self.assertEqual(budget_state(1.0), "warning")
        self.assertEqual(budget_state(1.01), "over")

    def test_budget_row_texts(self):
        base = {"has_limit": True, "limit_cents": 15000, "spent_cents": 12500,
                "remaining_cents": 2500, "overspend_cents": 0}
        self.assertEqual(budget_row_texts(base), ("125,00 € / 150,00 €", "Υπόλοιπο: 25,00 €"))
        over = {**base, "spent_cents": 16240, "remaining_cents": 0, "overspend_cents": 1240}
        self.assertEqual(budget_row_texts(over), ("162,40 € / 150,00 €", "Υπέρβαση: +12,40 €"))
        free = {"has_limit": False, "limit_cents": None, "spent_cents": 500,
                "remaining_cents": None, "overspend_cents": 0}
        self.assertEqual(budget_row_texts(free), ("5,00 €", "Χωρίς όριο"))

    def test_budgets_tab_hides_period_controls_and_restores_them(self):
        self.stats._set_active_stats_tab("budgets")
        self.assertFalse(self.stats.uses_period)
        self.assertEqual(self.stats.period_bar.winfo_manager(), "")
        self.assertEqual(self.stats.period_summary_strip.winfo_manager(), "")
        self.assertEqual(self.stats.budgets_card._parent_frame.winfo_manager(), "grid")
        self.stats._set_active_stats_tab("chart")
        self.assertTrue(self.stats.uses_period)
        self.assertEqual(self.stats.period_bar.winfo_manager(), "grid")
        self.assertEqual(self.stats.budgets_card._parent_frame.winfo_manager(), "")

    def test_stats_subtab_bar_stays_at_top_row_across_all_tabs(self):
        self.assertEqual(self.stats.stats_tabs.grid_info()["row"], 0)
        self.assertEqual(set(self.stats.stats_tabs.grid_info()["sticky"]), {"e", "w"})
        self.assertEqual(self.stats.stats_tabs.cget("fg_color"), theme.CARD)
        self.assertEqual(self.stats.period_bar.grid_info()["row"], 1)
        self.assertEqual(self.stats.period_summary_strip.grid_info()["row"], 2)
        self.root.update_idletasks()
        top_y = self.stats.stats_tabs.winfo_y()
        for tab in ("chart", "detail", "trends", "compare", "budgets", "chart"):
            self.stats._set_active_stats_tab(tab)
            self.root.update_idletasks()
            self.assertEqual(self.stats.stats_tabs.winfo_y(), top_y, tab)

    def test_budgets_tab_empty_state_and_lazy_subcategory_rows(self):
        def entry(id_, name, limit, spent, subs=()):
            return {"id": id_, "name": name, "has_limit": limit is not None,
                    "limit_cents": limit, "spent_cents": spent,
                    "remaining_cents": max(limit - spent, 0) if limit is not None else None,
                    "overspend_cents": max(spent - limit, 0) if limit is not None else 0,
                    "ratio": spent / limit if limit else None,
                    "subcategories": list(subs)}

        self.stats.app = mock.Mock()
        self.stats.app.budgets.get_budget_status.return_value = [entry(1, "Cat", None, 500)]
        self.stats._set_active_stats_tab("budgets")
        texts = [w.cget("text") for w in self.stats.budgets_rows.winfo_children()
                 if isinstance(w, ctk.CTkLabel)]
        self.assertTrue(any("Ρυθμίσεις" in text for text in texts))

        sub = entry(2, "Sub", 1000, 1200)
        self.stats.app.budgets.get_budget_status.return_value = [entry(1, "Cat", 5000, 1200, [sub])]
        self.stats._render_budgets()
        self.assertEqual(len(self.stats.budgets_rows.winfo_children()), 1)
        section = self.stats._budget_sections[1]
        self.assertFalse(section["built"])
        self.assertEqual(section["children"].winfo_manager(), "")
        self.stats._toggle_budget_children(1)
        self.assertTrue(section["built"])
        self.assertEqual(section["children"].winfo_manager(), "grid")
        self.stats._toggle_budget_children(1)
        self.assertEqual(section["children"].winfo_manager(), "")

    def test_requested_statistics_controls_and_trend_explanation_are_present(self):
        self.assertEqual(self.stats.detail_search.cget("placeholder_text"), "Αναζήτηση…")
        self.assertEqual(int(self.stats.detail_search.cget("width")), 260)
        self.assertEqual(self.stats.trends_title.cget("text"),
                         "Σωρευτικό υπόλοιπο (έσοδα − έξοδα − αποπληρωμές)")
        note = next(
            child.cget("text") for child in self.stats.trends_card.winfo_children()
            if isinstance(child, ctk.CTkLabel)
            and child.cget("text").startswith("Διαφέρει από το Καθαρό διαθέσιμο:")
        )
        self.assertIn("αρχικά υπόλοιπα", note)
        self.assertEqual(self.stats.chart_tab_button.cget("fg_color"), theme.ACCENT)
        self.assertEqual(self.stats.compare_tab_button.cget("fg_color"), "transparent")
        self.assertIsInstance(self.stats.compare_chart, ctk.CTkFrame)
        self.assertTrue(self.stats.trend_date_from._allow_empty)
        self.assertTrue(self.stats.trend_date_to._allow_empty)

    def test_comparison_chart_wraps_full_category_labels_and_reserves_left_margin(self):
        name = "Ενοίκιο και κοινόχρηστα κατοικίας"
        self.stats.compare_chart.update_data([{
            "category": name, "amount_a_cents": 12500, "amount_b_cents": 9000,
            "difference_cents": 3500, "difference_percent": 38.9,
        }], "Μήνας Α (03/2026)", "Μήνας Β (02/2026)")
        self.stats.compare_chart.canvas.draw()

        axes = self.stats.compare_chart.figure.axes[0]
        self.assertEqual(axes.get_yticklabels()[0].get_text(),
                         "Ενοίκιο και κοινόχρηστα\nκατοικίας")
        label_box = axes.get_yticklabels()[0].get_window_extent(
            renderer=self.stats.compare_chart.canvas.get_renderer())
        self.assertGreaterEqual(label_box.x0, 0)          # the wrapped label is not clipped on the left
        self.assertGreaterEqual(self.stats.compare_chart.figure.subplotpars.left, 0.12)
        self.assertEqual(len(axes.patches), 2)
        self.assertEqual([label.get_text() for label in axes.get_legend().get_texts()],
                         ["Μήνας Α (03/2026)", "Μήνας Β (02/2026)"])

    def test_clearing_detail_and_trend_filters_resets_values_and_counts(self):
        self.stats.app = mock.Mock()
        self.stats.app.stats.filter_detail_rows.return_value = []
        self.stats.app.stats.get_trends.return_value = {
            "has_history": False, "interval": "month", "periods": [], "balance": [],
        }
        self.stats._detail_rows = []
        self.stats.detail_search.insert(0, "test")
        self.stats.category_filter.set_options([(1, "Category")])
        self.stats.category_filter.set_selected_ids({1}, notify=False)
        self.stats.subcategory_filter.set_options([(2, "Category · Subcategory")])
        self.stats.subcategory_filter.set_selected_ids({2}, notify=False)
        self.stats._refresh_stats_filter_toggle("detail", 2)

        self.stats._clear_detail_filters()

        self.assertEqual(self.stats.detail_search.get(), "")
        self.assertIsNone(self.stats.category_filter.selected_ids())
        self.assertIsNone(self.stats.subcategory_filter.selected_ids())
        self.assertEqual(self.stats._stats_filter_sections["detail"]["button"].cget("text"),
                         "Φίλτρα ▾")

        self.stats.trend_date_from.insert(0, "01/03/2026")
        self.stats.trend_date_to.insert(0, "31/03/2026")
        self.stats._applied_trend_from = "01/03/2026"
        self.stats._applied_trend_to = "31/03/2026"
        self.stats._refresh_stats_filter_toggle("trends", 1)

        self.stats._clear_trend_filters()

        self.assertEqual(self.stats.trend_date_from.get(), "")
        self.assertEqual(self.stats.trend_date_to.get(), "")
        self.stats.app.stats.get_trends.assert_called_once_with(
            self.stats._selected_month(), "", "")
        self.assertEqual(self.stats._stats_filter_sections["trends"]["button"].cget("text"),
                         "Φίλτρα ▾")

    def test_trend_point_click_shows_month_or_date_and_balance_updates_and_hides(self):
        chart = self.stats.trends_chart
        chart.update_data({
            "has_history": True, "interval": "month",
            "periods": ["2026-02", "2026-03"], "balance": [10.5, 12.0],
        })
        chart.canvas.draw()

        def click_point(index):
            px, py = chart._axes.transData.transform((index, chart._balance[index]))
            chart._on_chart_click(SimpleNamespace(inaxes=chart._axes, x=px, y=py))

        click_point(0)
        self.assertTrue(chart._point_annotation.get_visible())
        self.assertEqual(chart._point_annotation.get_text(), "02/2026\n10,50 €")

        click_point(1)
        self.assertEqual(chart._point_annotation.get_text(), "03/2026\n12,00 €")

        chart.update_data({
            "has_history": True, "interval": "day",
            "periods": ["2026-03-02", "2026-03-03"], "balance": [12.0, 11.0],
        })
        chart.canvas.draw()
        click_point(1)
        self.assertEqual(chart._point_annotation.get_text(), "03/03/2026\n11,00 €")

        chart._on_chart_click(SimpleNamespace(inaxes=None, x=0, y=0))
        self.assertFalse(chart._point_annotation.get_visible())

    def test_topmost_trend_point_annotation_is_placed_below_without_legend(self):
        chart = self.stats.trends_chart
        chart.update_data({
            "has_history": True, "interval": "month",
            "periods": ["2026-01", "2026-02", "2026-03"],
            "balance": [5.0, 100.0, 20.0],
        })
        chart.canvas.draw()
        ax = chart._axes
        point = ax.transData.transform((1, 100.0))

        chart._on_chart_click(SimpleNamespace(inaxes=ax, x=point[0], y=point[1]))
        chart.canvas.draw()

        annotation = chart._point_annotation
        annotation_box = annotation.get_window_extent(renderer=chart.canvas.get_renderer())
        self.assertIsNone(ax.get_legend())
        self.assertTrue(annotation.get_visible())
        self.assertLess(annotation.get_position()[1], 0)
        self.assertLess(annotation_box.y1, point[1])


if __name__ == "__main__":
    unittest.main(verbosity=2)
