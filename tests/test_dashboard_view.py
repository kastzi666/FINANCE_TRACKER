"""Tests for Overview wallet balance tiles and layout in DashboardView."""
from __future__ import annotations

import unittest
from unittest import mock

import customtkinter as ctk

from view import theme
from view.dashboard_view import DashboardView


class DashboardWalletTileTests(unittest.TestCase):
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

    def setUp(self) -> None:
        dashboard_data = {
            "total_income_text": "0,00 €",
            "total_text": "0,00 €",
            "net_text": "0,00 €",
            "wallets": [{
                "name": "Μετρητά",
                "balance": 12,
                "balance_text": "12,00 €",
                "included_in_net": True,
                "role": "balance",
            }],
            "breakdown": [],
        }
        self.app = mock.Mock()
        self.app.stats.get_dashboard.return_value = dashboard_data
        self.app.budgets.list_budgets.return_value = []
        self.app.get_net_available_explanation.return_value = "Μετρητά"
        self.app.get_latest_transactions.return_value = [{
            "date": "2026-03-04", "label": "Μισθός", "type": "income", "amount": 10000,
        }]
        self.dashboard = DashboardView(self.root, self.app)
        self.addCleanup(self.dashboard.destroy)

    def test_each_wallet_is_rendered_once(self):
        self.dashboard.refresh()

        self.assertEqual(len(self.dashboard.wallets_frame.winfo_children()), 1)

    def test_latest_transaction_date_uses_day_month_year(self):
        self.dashboard.refresh()

        latest = self.dashboard.latest_card.winfo_children()
        date_labels = [
            label.cget("text") for line in latest
            for label in line.winfo_children()
            if isinstance(label, ctk.CTkLabel) and label.cget("text") == "04/03/2026"
        ]
        self.assertEqual(date_labels, ["04/03/2026"])

    def test_refresh_queries_dashboard_stats_once(self):
        self.app.stats.get_dashboard.reset_mock()
        self.dashboard.refresh()
        self.assertEqual(self.app.stats.get_dashboard.call_count, 1)


if __name__ == "__main__":
    unittest.main(verbosity=2)
