"""Tests for DebtView header strip, filter bar, and history table grid layout."""
from __future__ import annotations

import unittest

import customtkinter as ctk

from view import theme
from view.debt_view import DebtView
from view.widgets import history_tree


class DebtHistoryLayoutTests(unittest.TestCase):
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
            theme.font.cache_clear()
            history_tree._fonts.clear()

    def setUp(self) -> None:
        self.debt = DebtView(self.root, app=None)
        self.addCleanup(self.debt.destroy)

    def _render_rows(self, row_count: int, comment: str = "") -> None:
        self.debt._render_history({
            "page": 1,
            "pages": 1,
            "count": row_count,
            "filtered": False,
            "total_text": "0,00 €",
            "rows": [{
                "id": index,
                "date": "01/01/2026",
                "amount": "0,00 €",
                "method": "Μετρητά",
                "comment": comment,
            } for index in range(1, row_count + 1)],
        })

    def test_history_height_fits_rows_with_six_row_minimum_and_page_size_cap(self):
        self._render_rows(2)
        self.assertEqual(int(self.debt.history.tree.cget("height")), 6)

        self._render_rows(12)
        self.assertEqual(int(self.debt.history.tree.cget("height")), 12)

        self._render_rows(60)
        self.assertEqual(int(self.debt.history.tree.cget("height")), 50)

    def test_comment_column_is_hidden_until_a_current_page_row_has_a_comment(self):
        self._render_rows(2)
        self.assertNotIn("comment", self.debt.history.tree.cget("displaycolumns"))
        self.assertTrue(self.debt.history.tree.column("method")["stretch"])

        self._render_rows(2, comment="Σημείωση")
        displaycolumns = self.debt.history.tree.cget("displaycolumns")
        self.assertTrue("#all" in displaycolumns or "comment" in displaycolumns)

    def test_count_label_reports_filtered_count_and_total(self):
        self.debt._render_history({
            "page": 1, "pages": 1, "count": 3, "filtered": True,
            "total_text": "12,50 €", "rows": [],
        })

        self.assertEqual(self.debt.count_label.cget("text"),
                         "3 εγγραφές (φιλτραρισμένες) · Σύνολο: 12,50 €")

    def test_debt_history_enables_repeat_button_and_ctrl_r_trigger(self):
        from unittest import mock

        self._render_rows(2, comment="Δόση")
        self.assertIsNotNone(self.debt.history._on_repeat)
        self.assertEqual(len(self.debt.history._actions.winfo_children()), 3)
        self.debt.history.highlight(2)
        with mock.patch("view.debt_view.open_repayment_dialog") as open_dlg:
            self.debt.history.trigger("repeat")
        open_dlg.assert_called_once_with(self.debt, None, repeat_from_id=2)


if __name__ == "__main__":
    unittest.main(verbosity=2)
