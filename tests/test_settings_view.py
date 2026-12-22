"""Tests for SettingsView section layout, wallet editor presets, recurring dialog, and CSV mapping."""
from __future__ import annotations

from pathlib import Path
import tempfile
import unittest

import customtkinter as ctk

from controller.app_controller import AppController
from view import theme
from view.expense_view import ExpenseView
from view.income_view import IncomeView
from view.settings_view import SETTINGS_TREE_STYLE, SettingsView
from view.widgets.csv_import_dialog import CsvImportDialog
from view.widgets.recurring_dialog import RecurringDialog
from view.widgets import history_tree


class SettingsViewTests(unittest.TestCase):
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
        self.temp = tempfile.TemporaryDirectory(prefix="finance_settings_view_")
        self.addCleanup(self.temp.cleanup)
        self.app = AppController(Path(self.temp.name) / "settings.db")
        self.view = SettingsView(self.root, self.app)
        self.addCleanup(self.view.destroy)

    def test_settings_sections_are_scrollable_and_in_spec_order(self):
        self.assertIsInstance(self.view.page, ctk.CTkScrollableFrame)
        titles = [
            "Γενικές ρυθμίσεις", "Λογαριασμοί χρημάτων",
            "Προϋπολογισμοί ανά κατηγορία", "Επαναλαμβανόμενες συναλλαγές",
            "Δεδομένα",
        ]
        found = []
        for card in self.view.page.winfo_children():
            for child in card.winfo_children():
                if isinstance(child, ctk.CTkLabel) and child.cget("text") in titles:
                    found.append(child.cget("text"))
                    break
        self.assertEqual(found, titles)

    def test_wallet_preset_dirty_state_and_icon_controls(self):
        self.assertEqual(self.view.advanced_frame.winfo_manager(), "")
        self.view._toggle_wallet_advanced()
        self.assertEqual(self.view.advanced_frame.winfo_manager(), "grid")

        self.view._apply_wallet_preset("Πίστωση / πηγή οφειλής")
        self.assertEqual(self.view.checks["can_receive_income"].get(), 0)
        self.assertEqual(self.view.checks["can_pay_expenses"].get(), 1)
        self.assertEqual(self.view.checks["debt_source"].get(), 1)

        result = self.app.settings.save_wallet(None, "Μετρητά", {
            "can_receive_income": True, "can_pay_expenses": True,
            "can_repay_debt": True, "tracks_balance": True,
            "expense_reduces_balance": True, "included_in_net": True,
            "debt_source": False, "opening_balance": "0",
        })
        self.assertTrue(result.ok, result.message)
        self.view._load_wallets(result.data)
        self.assertEqual(str(self.view.choose_icon_btn.cget("state")), "normal")
        self.view.wallet_name.insert("end", " αλλαγή")
        self.view._wallet_changed()
        self.assertEqual(self.view.wallet_dirty.cget("text"), "Μη αποθηκευμένες αλλαγές")
        row = self.view._wallet_buttons[result.data]
        self.assertEqual(int(row.cget("height")), 72)
        name_label = next(child for child in row.winfo_children()
                          if isinstance(child, ctk.CTkLabel)
                          and child.cget("text") == "Μετρητά")
        self.assertEqual(name_label.cget("anchor"), "nw")

    def test_wallet_preset_label_and_dropdown_have_horizontal_spacing(self):
        label = next(child for child in self.view.wallet_editor.winfo_children()
                     if isinstance(child, ctk.CTkLabel)
                     and child.cget("text") == "Τύπος λογαριασμού")

        self.assertEqual(tuple(label.grid_info()["padx"]), (0, 12))
        self.assertEqual(tuple(self.view.wallet_preset.grid_info()["padx"]), (8, 0))

    def test_recurring_dialog_reuses_expense_amount_widget_and_has_optional_end_date(self):
        dialog = RecurringDialog(self.root, self.app)
        self.addCleanup(dialog.destroy)

        self.assertTrue(dialog.end._allow_empty)
        self.assertEqual(dialog.expense_amounts.winfo_manager(), "grid")
        self.assertEqual(dialog.expense_amounts.additional.get(), "")
        self.assertEqual(SETTINGS_TREE_STYLE, "Settings.Recurring.Treeview")

    def test_income_actions_are_in_header_and_fixed_expense_price_is_muted_text(self):
        income = IncomeView(self.root, self.app)
        self.addCleanup(income.destroy)
        self.assertEqual(income.save_btn.grid_info()["row"], 0)
        self.assertEqual(income.clear_btn.grid_info()["row"], 0)

        category_id = self.app.expenses.add_category("Τρόφιμα").data
        self.app.expenses.add_subcategory(category_id, "Ψωμί", "7,50")
        expense = ExpenseView(self.root, self.app)
        self.addCleanup(expense.destroy)
        labels = [child for child in expense.dyn.winfo_children()
                  if isinstance(child, ctk.CTkLabel)]
        unit_price = next(label for label in labels if label.cget("text") == "× 7,50 €")
        self.assertEqual(unit_price.cget("text_color"), theme.TEXT_MUTED)
        self.assertFalse(any(isinstance(child, ctk.CTkEntry)
                             and str(child.cget("state")) == "disabled"
                             for child in expense.dyn.winfo_children()))

    def test_csv_dialog_maps_greek_or_english_headers_to_existing_entities(self):
        wallet_id = self.app.db.add_wallet("Μετρητά")
        source_id = self.app.db.add_source("Μισθός")
        dialog = CsvImportDialog(self.root, self.app)
        self.addCleanup(dialog.destroy)
        dialog._headers = ["date", "amount", "wallet", "source"]
        dialog._rows = [["2026-03-04", "125,00", "Μετρητά", "Μισθός"]]
        dialog._build_mapping()

        indices = dialog._column_indices()
        self.assertEqual(indices, {"date": 0, "amount": 1, "wallet": 2, "source": 3})
        parsed = self.app.importer.parse_rows("income", dialog._rows, indices)
        row = self.app.importer.build_plan("income", parsed, {})["rows"][0]

        self.assertEqual(row["status"], "valid")
        self.assertEqual(
            (row["date"], row["amount_c"], row["wallet_id"], row["source_ref"]),
            ("2026-03-04", 12500, wallet_id, ("id", source_id)))

    def test_adjust_balance_button_sits_inline_right_of_opening_balance(self):
        self.assertIs(self.view.opening_balance.master, self.view.correct_balance_btn.master)
        self.assertEqual(self.view.opening_balance.grid_info()["row"], 0)
        self.assertEqual(self.view.opening_balance.grid_info()["column"], 0)
        self.assertEqual(self.view.correct_balance_btn.grid_info()["row"], 0)
        self.assertEqual(self.view.correct_balance_btn.grid_info()["column"], 1)


if __name__ == "__main__":
    unittest.main(verbosity=2)
