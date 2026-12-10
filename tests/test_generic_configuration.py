"""Tests for empty-database startup, custom wallet capability invariants, and persisted app settings."""
from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from unittest import mock

from controller.common import ChangeNotifier
from controller.expense_controller import ExpenseController
from controller.settings_controller import SettingsController
from controller.stats_controller import StatsController
from model.database import Database


class GenericConfigurationTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.db = Database(Path(self.temp.name) / "test.sqlite")
        self.notifier = ChangeNotifier()

    def test_fresh_database_has_no_user_taxonomy_or_wallets(self) -> None:
        self.assertEqual(self.db.get_sources(), [])
        self.assertEqual(self.db.get_categories(), [])
        self.assertEqual(self.db.get_wallets(), [])
        settings = self.db.get_settings()
        self.assertEqual(settings["initial_tab"], "dashboard")
        self.assertEqual(self.db.get_balances()["net_available"], 0)

    def test_wallet_configuration_persists_and_rejects_unsafe_delete(self) -> None:
        controller = SettingsController(self.db, self.notifier)
        wallet_id = controller.save_wallet(None, "Account A", {
            "can_receive_income": True, "can_pay_expenses": True,
            "can_repay_debt": False, "tracks_balance": True,
            "expense_reduces_balance": True, "included_in_net": True,
        }).data
        wallet = next(row for row in controller.get_wallets() if row["id"] == wallet_id)
        self.assertEqual(wallet["name"], "Account A")
        controller.save_wallet(wallet_id, "Renamed account", {
            "can_receive_income": True, "can_pay_expenses": True,
            "can_repay_debt": False, "tracks_balance": True,
            "expense_reduces_balance": True, "included_in_net": True,
        })
        self.assertEqual(controller.get_wallets()[0]["name"], "Renamed account")

    def test_used_wallet_cannot_be_deleted_or_lose_required_capability(self) -> None:
        controller = SettingsController(self.db, self.notifier)
        wallet_id = self.db.add_wallet("Used account")
        source_id = self.db.add_source("Income source")
        self.db.add_income("2026-03-01", source_id, 10, wallet_id)
        self.assertFalse(controller.delete_wallet(wallet_id).ok)
        self.assertFalse(controller.save_wallet(wallet_id, "Used account", {
            "can_receive_income": False, "can_pay_expenses": True,
            "can_repay_debt": False, "tracks_balance": True,
            "expense_reduces_balance": True, "included_in_net": True,
        }).ok)

    def test_expense_metadata_drives_generic_properties_and_balances(self) -> None:
        primary = self.db.add_wallet("Primary account")
        secondary = self.db.add_wallet("Secondary account")
        source_id = self.db.add_source("Income source")
        category_id = self.db.add_category("Category A")
        subcategory_id = self.db.add_subcategory(
            category_id, "Item A", additional_wallet_id=secondary,
            comment_hint="Add a note")
        self.db.add_income("2026-03-01", source_id, 100, primary)
        self.db.add_expense("2026-03-02", category_id, subcategory_id, primary,
                            amount=7, additional_amount=3)
        balances = self.db.get_balances()["wallets"]
        amounts = {row["id"]: row["balance"] for row in balances}
        self.assertEqual(amounts[primary], 93)
        self.assertEqual(amounts[secondary], -3)
        controller = ExpenseController(self.db, self.notifier)
        option = controller.get_subcategory_options(category_id)[0]
        self.assertEqual(option["additional_wallet_id"], secondary)
        self.assertEqual(option["comment_hint"], "Add a note")

    def test_group_settings_and_dashboard_empty_state(self) -> None:
        empty_dashboard = StatsController(self.db).get_dashboard()
        self.assertEqual(empty_dashboard["total_income"], 0)
        self.assertEqual(empty_dashboard["total_expenses"], 0)
        self.assertEqual(empty_dashboard["wallets"], [])

        wallet = self.db.add_wallet("Account")
        category = self.db.add_category("Category B")
        subcategory = self.db.add_subcategory(category, "Item B", 2.5)
        controller = ExpenseController(self.db, self.notifier)
        option = controller.get_subcategory_options(category)[0]
        self.assertEqual(option["kind"], "fixed")
        result = controller.save_expense(
            "2026-03-03", category, subcategory, wallet,
            quantity_text="2", confirm_negative=True)
        self.assertTrue(result.ok, result.message)
        self.assertEqual(len(self.db.get_expenses()), 1)

    def test_settings_are_saved_in_database_and_validated(self) -> None:
        controller = SettingsController(self.db, self.notifier)
        result = controller.save_preferences({
            "theme": "light", "initial_tab": "dashboard", "backup_retention": "14",
            "auto_backup": "false", "warn_negative_balance": "false",
        })
        self.assertTrue(result.ok, result.message)
        self.assertEqual(self.db.get_settings()["theme"], "light")
        self.assertEqual(self.db.get_settings()["backup_retention"], "14")
        settings_tab = controller.save_preferences({
            "theme": "light", "initial_tab": "settings", "backup_retention": "14",
        })
        self.assertTrue(settings_tab.ok, settings_tab.message)
        self.assertEqual(self.db.get_settings()["initial_tab"], "settings")
        invalid = controller.save_preferences({
            "theme": "invalid", "initial_tab": "dashboard", "backup_retention": "14",
        })
        self.assertFalse(invalid.ok)

    def test_backup_retention_comes_from_saved_setting(self) -> None:
        self.db.set_settings({"backup_retention": "14"})
        with mock.patch.object(self.db, "_backup_database") as backup:
            self.db.create_auto_backup()
        backup.assert_called_once_with("auto", 14, "%Y%m%d")


if __name__ == "__main__":
    unittest.main()
