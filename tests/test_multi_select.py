"""Tests for the reusable statistics multi-select widget state."""
from __future__ import annotations

import unittest
from unittest.mock import patch

import customtkinter as ctk

from view import theme
from view.widgets.multi_select import MultiSelectDropdown, _MultiSelectDialog
from view.widgets.popups import _Dialog


class MultiSelectTestCase(unittest.TestCase):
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
        self.filter = MultiSelectDropdown(self.root, "Categories", lambda: None)
        self.addCleanup(self.filter.destroy)
        self.filter.set_options([(1, "Food"), (2, "Travel"), (3, "Home")])

    def test_all_options_are_selected_by_default_and_subsets_are_supported(self):
        self.assertIsNone(self.filter.selected_ids())

        self.filter.set_selected_ids({1, 3}, notify=False)

        self.assertEqual(self.filter.selected_ids(), {1, 3})

    def test_grid_geometry_manager_works(self):
        self.filter.grid()

        self.assertEqual(self.filter.winfo_manager(), "grid")

    def test_clear_resets_selection_to_all_and_removed_options_are_dropped(self):
        self.filter.set_selected_ids({2, 3}, notify=False)
        self.filter.set_options([(2, "Travel"), (4, "Health")])
        self.assertEqual(self.filter.selected_ids(), {2})

        self.filter.clear(notify=False)

        self.assertIsNone(self.filter.selected_ids())

    def test_popup_uses_the_standard_dialog_and_present_method(self):
        with patch.object(_MultiSelectDialog, "present") as present:
            self.filter._open_popup()
            dialog = self.filter._popup
            self.assertIsInstance(dialog, _Dialog)
            present.assert_called_once_with()
            dialog.destroy()


if __name__ == "__main__":
    unittest.main(verbosity=2)
