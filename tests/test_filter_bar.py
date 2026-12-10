"""Tests for FilterBar query keys, responsive single/two-row layout, clearing, and active filter counts."""
from __future__ import annotations

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import customtkinter as ctk                                    # noqa: E402

from view import theme                                         # noqa: E402
from view.widgets.filter_bar import FilterBar                  # noqa: E402

AMOUNT_KEYS = {"amount_from_text", "amount_to_text"}


class FilterBarTestCase(unittest.TestCase):
    root = None

    @classmethod
    def setUpClass(cls) -> None:
        try:
            theme.apply()
            cls.root = ctk.CTk()
            cls.root.withdraw()
        except Exception as e:                                 # headless environment without Tk display
            raise unittest.SkipTest(f"Δεν υπάρχει οθόνη για Tk: {e}")

    @classmethod
    def tearDownClass(cls) -> None:
        if cls.root is not None:
            # Cancel pending CustomTkinter after() callbacks (DPI scaling, titlebar icon) before destroy
            # to avoid "invalid command name" errors on teardown.
            try:
                for after_id in cls.root.tk.eval("after info").split():
                    cls.root.after_cancel(after_id)
            except Exception:
                pass
            cls.root.destroy()

    def make(self, with_primary: bool = True):
        self.applied, self.cleared = [], []
        extra = dict(primary_all="Όλες", primary_key="category_id") if with_primary else {}
        bar = FilterBar(self.root, lambda: self.applied.append(1), lambda: self.cleared.append(1),
                        search_placeholder="…", secondary_all="Όλοι", secondary_key="payment_method", **extra)
        self.addCleanup(bar.destroy)
        bar.set_options([(1, "Category B"), (2, "Μεταφορές")] if with_primary else None,
                        [("CASH", "Μετρητά"), ("CARD", "Κάρτα")])
        return bar


class TestQuery(FilterBarTestCase):
    def test_query_and_empty_query_have_the_same_keys_and_include_amounts(self):
        for with_primary in (True, False):
            with self.subTest(primary=with_primary):
                bar = self.make(with_primary)
                self.assertEqual(set(bar.query()), set(bar.empty_query))
                self.assertTrue(AMOUNT_KEYS <= set(bar.query()))
                self.assertEqual(("category_id" in bar.query()), with_primary)

    def test_a_fresh_bar_equals_the_empty_query(self):
        bar = self.make()
        self.assertEqual(bar.query(), bar.empty_query)

    def test_amount_and_date_texts_are_passed_as_typed(self):
        bar = self.make()
        bar.amount_from.insert(0, "5,5")
        bar.amount_to.insert(0, "€10")
        bar.date_from.insert(0, "01/10/2026")
        q = bar.query()
        self.assertEqual((q["amount_from_text"], q["amount_to_text"], q["date_from_text"], q["date_to_text"]),
                         ("5,5", "€10", "01/10/2026", ""))

    def test_dropdown_selection_maps_to_ids_and_codes(self):
        bar = self.make()
        bar.primary_box.set("Μεταφορές")
        bar.secondary_box.set("Κάρτα")
        q = bar.query()
        self.assertEqual((q["category_id"], q["payment_method"]), (2, "CARD"))

class TestLayout(FilterBarTestCase):
    """Single row when width permits; otherwise two rows (dropdowns above, dates and amounts below)."""

    @staticmethod
    def cells(bar):
        order = [w for group in bar._groups for w in group]
        return [(w.grid_info()["row"], w.grid_info()["column"]) for w in order]

    def test_wide_enough_means_one_row(self):
        bar = self.make()
        self.assertFalse(bar.needs_two_rows(10_000))
        bar._apply_layout(True)
        cells = self.cells(bar)
        self.assertEqual({r for r, _ in cells}, {0})
        self.assertEqual([c for _, c in cells], list(range(6)))      # 2 dropdowns + 2 dates + 2 amounts

    def test_too_narrow_means_two_rows(self):
        bar = self.make()
        self.assertTrue(bar.needs_two_rows(300))
        bar._apply_layout(False)
        self.assertEqual(self.cells(bar), [(0, 0), (0, 1), (1, 0), (1, 1), (1, 2), (1, 3)])

    def test_unknown_width_defaults_to_one_row(self):
        bar = self.make()
        for width in (0, 1):
            self.assertFalse(bar.needs_two_rows(width))

    def test_threshold_is_the_width_the_single_row_needs(self):
        bar = self.make()
        need = bar._single_row_width()
        self.assertFalse(bar.needs_two_rows(need + 24 + 1))
        self.assertTrue(bar.needs_two_rows(need))                    # without safety margin -> two rows

    def test_without_the_primary_dropdown_both_layouts_still_work(self):
        bar = self.make(with_primary=False)
        bar._apply_layout(True)
        self.assertEqual([c for _, c in self.cells(bar)], list(range(5)))
        bar._apply_layout(False)
        self.assertEqual(self.cells(bar), [(0, 0), (1, 0), (1, 1), (1, 2), (1, 3)])

    def test_switching_layouts_back_and_forth_keeps_all_widgets_gridded(self):
        bar = self.make()
        for single in (True, False, True):
            bar._apply_layout(single)
            self.assertTrue(all(w.winfo_manager() == "grid" for g in bar._groups for w in g))

    def test_values_survive_a_layout_change(self):
        bar = self.make()
        bar.amount_from.insert(0, "5")
        bar.secondary_box.set("Κάρτα")
        bar._apply_layout(False)
        bar._apply_layout(True)
        q = bar.query()
        self.assertEqual((q["amount_from_text"], q["payment_method"]), ("5", "CARD"))

    def test_relayout_runs_only_while_the_filters_are_open(self):
        bar = self.make()
        bar._relayout()
        self.assertIsNone(bar._single_row)                           # collapsed: no layout applied yet
        bar._toggle_advanced()
        self.assertTrue(bar._single_row)                             # withdrawn window (width <= 1): single row


class TestClearAndToggle(FilterBarTestCase):
    def test_clear_resets_everything_including_amounts_and_calls_back(self):
        bar = self.make()
        bar.search.insert(0, "καφές")
        for entry in (bar.date_from, bar.date_to, bar.amount_from, bar.amount_to):
            entry.insert(0, "1")
        bar.primary_box.set("Category B")
        bar.secondary_box.set("Μετρητά")
        bar._do_clear()
        self.assertEqual(bar.query(), bar.empty_query)
        self.assertEqual(self.cleared, [1])

    def test_toggle_counts_each_hidden_filter_group_once(self):
        bar = self.make()
        self.assertEqual(bar.toggle_btn.cget("text"), "Φίλτρα ▾")
        bar.amount_from.insert(0, "5")
        bar._refresh_toggle()
        self.assertIn("(1)", bar.toggle_btn.cget("text"))
        bar.amount_to.insert(0, "9")                                  # same group (amount range): counts as 1
        bar._refresh_toggle()
        self.assertIn("(1)", bar.toggle_btn.cget("text"))
        bar.date_to.insert(0, "01/10/2026")
        bar.secondary_box.set("Κάρτα")
        bar._refresh_toggle()
        self.assertIn("(3)", bar.toggle_btn.cget("text"))

    def test_apply_from_the_toggle_refresh_calls_the_callback(self):
        bar = self.make()
        bar._do_apply()
        self.assertEqual(self.applied, [1])

    def test_no_primary_dropdown_means_set_options_never_reports_a_lost_filter(self):
        bar = self.make(with_primary=False)
        self.assertIsNone(bar.primary_box)
        self.assertFalse(bar.set_options(None, [("CASH", "Μετρητά")]))


if __name__ == "__main__":
    unittest.main(verbosity=2)
