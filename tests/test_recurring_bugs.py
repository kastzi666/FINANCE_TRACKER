"""Regression tests for recurring transaction date formatting/normalization,
fixed-price recurring amounts in Settings, and Dashboard Upcoming (14 days) card."""
from __future__ import annotations

import sqlite3
import tempfile
import unittest
from datetime import date, timedelta
from pathlib import Path

import customtkinter as ctk

from controller.app_controller import AppController
from controller.recurring_controller import RecurringController
from model.database import Database
from services import i18n
from view import theme
from view.dashboard_view import DashboardView
from view.settings_view import SettingsView, _format_recurring_due_date
from view.widgets import history_tree
from view.widgets.recurring_dialog import RecurringDialog


class RecurringBugsLogicTests(unittest.TestCase):
    """Non-UI tests for date normalization, legacy migration, amount calculation, and upcoming projection."""

    def setUp(self) -> None:
        self._prev_lang = i18n.get_language()
        self.addCleanup(i18n.set_language, self._prev_lang)
        self.temp = tempfile.TemporaryDirectory(prefix="finance_rec_bugs_")
        self.addCleanup(self.temp.cleanup)
        self.db_path = Path(self.temp.name) / "rec.db"
        self.app = AppController(self.db_path)
        self.wallet_id = self.app.db.add_wallet("Eurobank")
        self.extra_wallet_id = self.app.db.add_wallet("Cash")
        self.source_id = self.app.db.add_source("Salary")
        self.cat_id = self.app.db.add_category("Συνδρομές & Ψηφιακά")
        self.spotify_id = self.app.db.add_subcategory(self.cat_id, "SPOTIFY", fixed_price=7.99)
        self.google_id = self.app.db.add_subcategory(self.cat_id, "GOOGLE AI PRO", fixed_price=21.99)
        self.free_id = self.app.db.add_subcategory(self.cat_id, "CLOUD", fixed_price=None)

    def test_controller_save_normalizes_ddmmyyyy_next_due_start_and_end_to_iso(self):
        res = self.app.recurring.save(None, {
            "kind": "expense",
            "frequency": "monthly",
            "start_date": "16/12/2026",
            "end_date": "06/01/2027",
            "next_due_date": "16/12/2026",
            "wallet_id": self.wallet_id,
            "category_id": self.cat_id,
            "subcategory_id": self.spotify_id,
            "quantity": 1,
            "amount": None,
            "additional_amount": "0",
            "comment": "Monthly Spotify",
            "active": True,
        })
        self.assertTrue(res.ok, res.message)
        rule = dict(self.app.db.get_recurring_rule(res.data))
        self.assertEqual(rule["start_date"], "2026-12-16")
        self.assertEqual(rule["end_date"], "2027-01-06")
        self.assertEqual(rule["next_due_date"], "2026-12-16")

    def test_format_recurring_due_date_never_double_converts(self):
        self.assertEqual(_format_recurring_due_date("2026-12-16"), "16/12/2026")
        self.assertEqual(_format_recurring_due_date("2027-01-06"), "06/01/2027")
        self.assertEqual(_format_recurring_due_date("16/12/2026"), "16/12/2026")
        self.assertEqual(_format_recurring_due_date("06/01/2027"), "06/01/2027")
        self.assertEqual(_format_recurring_due_date(None), "—")

    def test_legacy_ddmmyyyy_rows_are_migrated_idempotently_and_show_in_upcoming(self):
        # Simulate legacy corrupted rows written directly in DD/MM/YYYY format
        self.app.db.add_income("2026-12-01", self.source_id, 500.0, self.wallet_id)
        conn = sqlite3.connect(self.db_path)
        try:
            conn.execute(
                "INSERT INTO recurring_transactions("
                "kind,frequency,start_date,end_date,next_due_date,active,wallet_id,"
                "category_id,subcategory_id,amount,quantity,additional_amount,comment) "
                "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
                ("expense", "monthly", "16/12/2026", None, "16/12/2026", 1, self.wallet_id,
                 self.cat_id, self.spotify_id, None, 1, 0, "Legacy Spotify"),
            )
            conn.execute(
                "INSERT INTO recurring_transactions("
                "kind,frequency,start_date,end_date,next_due_date,active,wallet_id,"
                "category_id,subcategory_id,amount,quantity,additional_amount,comment) "
                "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
                ("expense", "monthly", "06/01/2027", "06/06/2027", "06/01/2027", 1, self.wallet_id,
                 self.cat_id, self.google_id, None, 1, 0, "Legacy Google"),
            )
            conn.commit()
        finally:
            conn.close()

        # Even before reopening, get_upcoming_recurring handles DD/MM/YYYY safely
        before_reopen = self.app.recurring.upcoming(days=14, today="2026-12-14")
        self.assertEqual(len(before_reopen["items"]), 1)
        self.assertEqual(before_reopen["items"][0]["label"], "SPOTIFY")
        self.assertEqual(before_reopen["items"][0]["date"], "2026-12-16")
        self.assertEqual(before_reopen["items"][0]["amount_cents"], 799)
        self.assertEqual(before_reopen["projected_net_cents"], 50000 - 799)

        # Reopening Database migrates legacy DD/MM/YYYY dates to ISO YYYY-MM-DD
        reopened = Database(self.db_path)
        rules = [dict(r) for r in reopened.get_recurring()]
        by_comment = {r["comment"]: r for r in rules}
        self.assertEqual(by_comment["Legacy Spotify"]["start_date"], "2026-12-16")
        self.assertEqual(by_comment["Legacy Spotify"]["next_due_date"], "2026-12-16")
        self.assertEqual(by_comment["Legacy Google"]["start_date"], "2027-01-06")
        self.assertEqual(by_comment["Legacy Google"]["end_date"], "2027-06-06")
        self.assertEqual(by_comment["Legacy Google"]["next_due_date"], "2027-01-06")

        # Running migration a second time is idempotent and preserves all data
        reopened_again = Database(self.db_path)
        self.assertEqual(len(reopened_again.get_recurring()), 2)
        upcoming = reopened_again.get_upcoming_recurring(days=14, today="2026-12-14")
        self.assertEqual(len(upcoming["items"]), 1)
        self.assertEqual(upcoming["projected_net_cents"], 50000 - 799)

    def test_effective_amount_cents_handles_fixed_quantity_additional_free_and_income(self):
        sub_fixed = {"fixed_price_cents": 799}
        sub_free = {"fixed_price_cents": None}

        # Fixed price x1, amount=None
        self.assertEqual(
            RecurringController.effective_amount_cents(
                {"kind": "expense", "amount": None, "quantity": 1, "additional_amount": 0},
                sub_fixed,
            ),
            799,
        )
        # Fixed price x2 + additional amount
        self.assertEqual(
            RecurringController.effective_amount_cents(
                {"kind": "expense", "amount": None, "quantity": 2, "additional_amount": 202},
                sub_fixed,
            ),
            1800,
        )
        # Free amount + additional
        self.assertEqual(
            RecurringController.effective_amount_cents(
                {"kind": "expense", "amount": 1500, "quantity": None, "additional_amount": 500},
                sub_free,
            ),
            2000,
        )
        # Missing free amount -> None
        self.assertIsNone(
            RecurringController.effective_amount_cents(
                {"kind": "expense", "amount": None, "quantity": None, "additional_amount": 0},
                sub_free,
            )
        )
        # Income
        self.assertEqual(
            RecurringController.effective_amount_cents(
                {"kind": "income", "amount": 120000},
                None,
            ),
            120000,
        )


class RecurringBugsViewTests(unittest.TestCase):
    """UI tests covering SettingsView recurring table, RecurringDialog, and DashboardView Upcoming card
    across el/en languages and Dark/Light themes."""

    @classmethod
    def setUpClass(cls) -> None:
        try:
            theme.apply("dark")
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
        self._prev_lang = i18n.get_language()
        self._prev_mode = theme.CURRENT_MODE
        self.addCleanup(i18n.set_language, self._prev_lang)
        self.addCleanup(theme.apply, self._prev_mode)
        self.temp = tempfile.TemporaryDirectory(prefix="finance_rec_view_")
        self.addCleanup(self.temp.cleanup)
        self.app = AppController(Path(self.temp.name) / "view.db")
        self.wallet_id = self.app.db.add_wallet("Eurobank")
        self.source_id = self.app.db.add_source("Μισθός")
        self.cat_id = self.app.db.add_category("Συνδρομές & Ψηφιακά")
        self.spotify_id = self.app.db.add_subcategory(self.cat_id, "SPOTIFY", fixed_price=7.99)
        self.google_id = self.app.db.add_subcategory(self.cat_id, "GOOGLE AI PRO", fixed_price=21.99)
        self.app.db.add_income(date.today().isoformat(), self.source_id, 100.0, self.wallet_id)

    def test_recurring_dialog_saves_iso_dates_and_settings_tree_renders_dates_and_fixed_amounts(self):
        in_two_days = date.today() + timedelta(days=2)
        in_next_month = date.today() + timedelta(days=25)

        dialog = RecurringDialog(self.root, self.app)
        self.addCleanup(dialog.destroy)
        dialog.start.set_date(in_two_days)
        dialog.end.set_date(in_next_month)
        dialog._save()
        self.assertIsNotNone(dialog.result)
        self.assertEqual(dialog.result["start_date"], in_two_days.isoformat())
        self.assertEqual(dialog.result["end_date"], in_next_month.isoformat())
        self.assertEqual(dialog.result["next_due_date"], in_two_days.isoformat())

        res1 = self.app.recurring.save(None, dialog.result)
        self.assertTrue(res1.ok, res1.message)

        # Also add GOOGLE AI PRO with quantity=2 via controller using DD/MM/YYYY
        res2 = self.app.recurring.save(None, {
            "kind": "expense",
            "frequency": "monthly",
            "start_date": "06/01/2027",
            "end_date": None,
            "next_due_date": "06/01/2027",
            "wallet_id": self.wallet_id,
            "category_id": self.cat_id,
            "subcategory_id": self.google_id,
            "quantity": 2,
            "amount": None,
            "additional_amount": "0",
            "comment": "",
            "active": True,
        })
        self.assertTrue(res2.ok, res2.message)

        for lang, mode in (("el", "dark"), ("en", "light")):
            i18n.set_language(lang)
            theme.apply(mode)
            settings = SettingsView(self.root, self.app)
            rows = [
                settings.recurring_tree.item(iid, "values")
                for iid in settings.recurring_tree.get_children()
            ]
            settings.destroy()

            by_desc = {row[1]: row for row in rows}
            spotify_row = by_desc["Συνδρομές & Ψηφιακά · SPOTIFY"]
            google_row = by_desc["Συνδρομές & Ψηφιακά · GOOGLE AI PRO"]

            self.assertEqual(spotify_row[2], "7,99 €")
            self.assertEqual(spotify_row[4], in_two_days.strftime("%d/%m/%Y"))
            self.assertEqual(google_row[2], "43,98 €")
            self.assertEqual(google_row[4], "06/01/2027")

    def test_dashboard_upcoming_card_displays_due_subscription_and_projected_net_in_both_langs_and_themes(self):
        due_date = date.today() + timedelta(days=2)
        res = self.app.recurring.save(None, {
            "kind": "expense",
            "frequency": "monthly",
            "start_date": due_date.strftime("%d/%m/%Y"),
            "end_date": None,
            "next_due_date": due_date.strftime("%d/%m/%Y"),
            "wallet_id": self.wallet_id,
            "category_id": self.cat_id,
            "subcategory_id": self.spotify_id,
            "quantity": 1,
            "amount": None,
            "additional_amount": "0",
            "comment": "Spotify",
            "active": True,
        })
        self.assertTrue(res.ok, res.message)

        def collect_texts(widget) -> list[str]:
            out = []
            for child in widget.winfo_children():
                if isinstance(child, ctk.CTkLabel):
                    out.append(str(child.cget("text")))
                out.extend(collect_texts(child))
            return out

        for lang, mode in (("el", "dark"), ("en", "light")):
            i18n.set_language(lang)
            theme.apply(mode)
            dash = DashboardView(self.root, self.app)
            dash.refresh()
            joined = " | ".join(collect_texts(dash.upcoming_card))
            dash.destroy()

            self.assertIn("SPOTIFY", joined)
            self.assertIn(due_date.strftime("%d/%m"), joined)
            self.assertIn("7,99 €", joined)
            self.assertIn("92,01 €", joined)
            self.assertNotIn(i18n.t("dashboard.upcoming_empty"), joined)


if __name__ == "__main__":
    unittest.main(verbosity=2)
