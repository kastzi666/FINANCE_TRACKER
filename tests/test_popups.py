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
            for child in list(cls.root.winfo_children()):
                try:
                    child.destroy()
                except Exception:
                    pass
            try:
                cls.root.destroy()
            except Exception:
                pass
            theme.font.cache_clear()
            from view.widgets import history_tree
            history_tree._fonts.clear()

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


class TestExpenseViewEditSubcategory(DialogTestCase):
    """End-to-end tests for ManageCategoriesDialog._edit_subcategory -> ask_edit_subcategory -> EditSubcategoryDialog."""

    def test_edit_subcategory_opens_dialog_and_saves_name_price_and_properties(self):
        import tempfile
        from unittest.mock import patch
        from controller.app_controller import AppController
        from view.widgets import popups as popups_mod
        from view.widgets.taxonomy_dialog import ManageCategoriesDialog

        with tempfile.TemporaryDirectory(prefix="finance_edit_sub_") as folder:
            app = AppController(Path(folder) / "edit_sub.db")
            w_main = app.db.add_wallet("Eurobank")
            w_extra = app.db.add_wallet("Cash")
            cat_id = app.db.add_category("Συνδρομές")
            sub_id = app.db.add_subcategory(cat_id, "SPOTIFY", fixed_price=7.99)
            app.db.update_subcategory_properties(
                sub_id, group_name="Audio", comment_hint="Monthly plan"
            )

            mgr = ManageCategoriesDialog(
                self.root, app,
                initial_category_id=cat_id,
                initial_subcategory_id=sub_id,
            )
            self.addCleanup(lambda: mgr.winfo_exists() and mgr.destroy())

            # 1. Rename + change fixed price only (no property change -> choice has no "properties" key)
            def confirm_name_and_price(dlg_self):
                self.assertFalse(hasattr(dlg_self, "group_name"))
                self.assertEqual(dlg_self.name_entry.get(), "SPOTIFY")
                self.assertEqual(dlg_self.comment_hint.get(), "Monthly plan")
                dlg_self.name_entry.delete(0, "end")
                dlg_self.name_entry.insert(0, "SPOTIFY DUO")
                dlg_self._price_entries[sub_id][0].set(10.99)
                dlg_self._confirm()

            with patch.object(popups_mod.EditSubcategoryDialog, "present", lambda s: None), \
                 patch.object(popups_mod.EditSubcategoryDialog, "wait_window", confirm_name_and_price):
                mgr._edit_subcategory()

            sub = dict(app.db.get_subcategories(cat_id)[0])
            self.assertEqual(sub["name"], "SPOTIFY DUO")
            self.assertEqual(sub["fixed_price_cents"], 1099)
            self.assertEqual(sub["group_name"], "Audio")
            self.assertEqual(sub["comment_hint"], "Monthly plan")

            # 2. Change additional_wallet_id + comment_hint -> stored group_name must survive untouched
            def confirm_properties(dlg_self):
                self.assertFalse(hasattr(dlg_self, "group_name"))
                dlg_self.additional_wallet.set("Cash")
                dlg_self.comment_hint.delete(0, "end")
                dlg_self.comment_hint.insert(0, "Duo plan")
                dlg_self._confirm()

            with patch.object(popups_mod.EditSubcategoryDialog, "present", lambda s: None), \
                 patch.object(popups_mod.EditSubcategoryDialog, "wait_window", confirm_properties):
                mgr._edit_subcategory()

            sub = dict(app.db.get_subcategories(cat_id)[0])
            self.assertEqual(sub["additional_wallet_id"], w_extra)
            self.assertEqual(sub["group_name"], "Audio")
            self.assertEqual(sub["comment_hint"], "Duo plan")
            self.assertNotEqual(w_main, w_extra)


if __name__ == "__main__":
    unittest.main(verbosity=2)
