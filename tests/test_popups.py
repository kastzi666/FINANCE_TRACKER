"""Tests for EditSubcategoryDialog change detection and validation in view/widgets/popups.py."""
from __future__ import annotations

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import customtkinter as ctk                                    # noqa: E402

from view import theme                                         # noqa: E402
from view.widgets.popups import EditSubcategoryDialog           # noqa: E402


class DialogTestCase(unittest.TestCase):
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
            try:                                               # cancel pending CustomTkinter timers
                for after_id in cls.root.tk.eval("after info").split():
                    cls.root.after_cancel(after_id)
            except Exception:
                pass
            cls.root.destroy()

    def dialog(self, name, prices):
        dlg = EditSubcategoryDialog(self.root, "Επεξεργασία", "Item 4", name, prices)
        self.addCleanup(lambda: dlg.winfo_exists() and dlg.destroy())
        return dlg


class TestEditSubcategoryDialog(DialogTestCase):
    FIXED = [(7, "Τιμή μονάδας", 7.5)]
    TICKETS = [(10, "Item 5", 0.8), (11, "Item 6", 1.0)]

    def test_nothing_changed_returns_none_like_a_cancel(self):
        dlg = self.dialog("Item 4", self.FIXED)
        dlg._confirm()
        self.assertIsNone(dlg.result)
        self.assertFalse(dlg.winfo_exists())

    def test_only_the_changed_name_is_returned(self):
        dlg = self.dialog("Item 4", self.FIXED)
        dlg.name_entry.delete(0, "end")
        dlg.name_entry.insert(0, "  Item 4B  ")
        dlg._confirm()
        self.assertEqual(dlg.result, {"name": "Item 4B", "prices": {}})

    def test_only_the_changed_price_is_returned(self):
        dlg = self.dialog("Item 4", self.FIXED)
        dlg._price_entries[7][0].set(8.25)
        dlg._confirm()
        self.assertEqual(dlg.result, {"name": None, "prices": {7: "8,25"}})

    def test_name_and_price_together(self):
        dlg = self.dialog("Item 4", self.FIXED)
        dlg.name_entry.insert("end", "Χ")
        dlg._price_entries[7][0].set(9)
        dlg._confirm()
        self.assertEqual(dlg.result, {"name": "Item 4Χ", "prices": {7: "9,00"}})

    def test_tickets_have_two_prices_and_no_name_field(self):
        dlg = self.dialog(None, self.TICKETS)
        self.assertIsNone(dlg.name_entry)
        self.assertEqual(set(dlg._price_entries), {10, 11})
        dlg._price_entries[11][0].set(1.1)                       # only Option B changed
        dlg._confirm()
        self.assertEqual(dlg.result, {"name": None, "prices": {11: "1,10"}})

    def test_free_subcategory_has_a_name_and_no_price(self):
        dlg = self.dialog("Item 1", [])
        self.assertEqual(dlg._price_entries, {})
        dlg.name_entry.insert("end", "2")
        dlg._confirm()
        self.assertEqual(dlg.result, {"name": "Item 12", "prices": {}})

    def test_empty_name_or_price_keeps_the_dialog_open(self):
        dlg = self.dialog("Item 4", self.FIXED)
        dlg.name_entry.delete(0, "end")
        dlg._confirm()
        self.assertTrue(dlg.winfo_exists())
        self.assertIsNone(dlg.result)
        dlg.name_entry.insert(0, "Item 4")
        dlg._price_entries[7][0].clear()
        dlg._confirm()
        self.assertTrue(dlg.winfo_exists())
        self.assertIsNone(dlg.result)

    def test_cancel_returns_none(self):
        dlg = self.dialog("Item 4", self.FIXED)
        dlg.name_entry.insert("end", "Χ")
        dlg._cancel()
        self.assertIsNone(dlg.result)


if __name__ == "__main__":
    unittest.main(verbosity=2)
