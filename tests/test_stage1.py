"""Tests for comparison month defaults, wallet watermark helpers, and unpaged vs. paged history queries."""
from __future__ import annotations

from datetime import date
from pathlib import Path
import tempfile
import unittest

from controller.common import ChangeNotifier
from controller.expense_controller import ExpenseController
from controller.income_controller import IncomeController
from controller.transfer_controller import TransferController
from model.database import (Database, ExpenseFilter, IncomeFilter, TransferFilter)
from tests.profile_fixtures import (WALLET_PRIMARY, WALLET_SECONDARY, seed_profile)
from view.dashboard_view import (compose_wallet_watermark,
                                 wallet_watermark_cache_key)
from view.settings_view import wallet_list_row_content
from view.stats_view import comparison_month_label, default_comparison_months


class Stage1HelpersTests(unittest.TestCase):
    def test_comparison_defaults_prefer_completed_months_and_fallback_for_sparse_data(self):
        today = date(2026, 12, 2)
        self.assertEqual(default_comparison_months(
            ["2026-11", "2026-10", "2026-09"], today), ("2026-11", "2026-10"))
        self.assertEqual(default_comparison_months(
            ["2026-08", "2026-03"], today), ("2026-08", "2026-03"))
        self.assertEqual(default_comparison_months(["2026-04"], today),
                         ("2026-04", "2026-04"))
        self.assertEqual(comparison_month_label("2026-03"), "03/2026")

    def test_wallet_watermark_composition_and_cache_key(self):
        from PIL import Image

        icon = Image.new("RGBA", (18, 12), (255, 0, 0, 255))
        watermark = compose_wallet_watermark(icon, "#ffffff", 32)
        self.assertEqual(watermark.size, (32, 32))
        self.assertIsNone(compose_wallet_watermark(None, "#ffffff", 32))
        dark_key = wallet_watermark_cache_key("wallet-1", "dark", 32)
        light_key = wallet_watermark_cache_key("wallet-1", "light", 32)
        self.assertNotEqual(dark_key, light_key)
        self.assertEqual(dark_key[1], "dark")

    def test_wallet_list_row_builder_keeps_long_name_and_short_badge(self):
        name = "A deliberately very long wallet name " * 4
        row = wallet_list_row_content(name, "Τρεχούμενος", "1.234,56 €", True)

        self.assertEqual(row["name"], name)
        self.assertEqual(row["details"], "Τρεχούμενος · 1.234,56 €")
        self.assertEqual(row["badge"], "εκτός καθαρού")


class Stage1HistoryQueryTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory(prefix="finance_stage1_")
        self.addCleanup(self.temp.cleanup)
        self.db = Database(Path(self.temp.name) / "stage1.db")
        self.subcategories = seed_profile(self.db)
        self.sources = {row["name"]: row["id"] for row in self.db.get_sources()}
        self.category_id, self.subcategory_id = self.subcategories["Item 1"]
        self.income = IncomeController(self.db, ChangeNotifier())
        self.expenses = ExpenseController(self.db, ChangeNotifier())
        self.transfers = TransferController(self.db, ChangeNotifier())

    def _assert_unpaged_matches_all_pages(self, query) -> None:
        all_rows, count, total = query(None, 0)
        paged_rows = []
        for offset in range(0, count, 13):
            rows, page_count, page_total = query(13, offset)
            self.assertEqual(page_count, count)
            self.assertEqual(page_total, total)
            paged_rows.extend(rows)
        self.assertEqual([tuple(row) for row in all_rows],
                         [tuple(row) for row in paged_rows])

    def test_unpaged_history_queries_match_filtered_pages_and_empty_results(self):
        for index in range(55):
            amount = 6 + index % 5
            self.db.add_income(
                "2026-10-01", self.sources["Source B"], amount, WALLET_PRIMARY)
            self.db.add_expense(
                "2026-10-01", self.category_id, self.subcategory_id, WALLET_PRIMARY,
                amount=10, comment=f"stage1-match {index}")
            self.db.add_transfer(
                "2026-10-01", WALLET_PRIMARY, WALLET_SECONDARY, 3,
                comment=f"stage1-match {index}")

        queries = (
            lambda limit, offset: self.db.search_income(
                IncomeFilter(text="Source B", date_from="2026-10-01",
                             date_to="2026-10-31", amount_from=600, amount_to=1000),
                limit, offset),
            lambda limit, offset: self.db.search_expenses(
                ExpenseFilter(text="stage1-match", category_id=self.category_id,
                              payment_method=WALLET_PRIMARY,
                              date_from="2026-10-01", date_to="2026-10-31",
                              amount_from=1000, amount_to=1000), limit, offset),
            lambda limit, offset: self.db.search_transfers(
                TransferFilter(text="stage1-match", from_wallet_id=WALLET_PRIMARY,
                               to_wallet_id=WALLET_SECONDARY, date_from="2026-10-01",
                               date_to="2026-10-31", amount_from=300, amount_to=300),
                limit, offset),
        )
        for query in queries:
            with self.subTest(query=query):
                self._assert_unpaged_matches_all_pages(query)

        empty_queries = (
            lambda limit, offset: self.db.search_income(
                IncomeFilter(text="no matching source"), limit, offset),
            lambda limit, offset: self.db.search_expenses(
                ExpenseFilter(text="no matching expense"), limit, offset),
            lambda limit, offset: self.db.search_transfers(
                TransferFilter(text="no matching transfer"), limit, offset),
        )
        for query in empty_queries:
            self._assert_unpaged_matches_all_pages(query)
            rows, count, total = query(None, 0)
            self.assertEqual((rows, count, total), ([], 0, 0))

        controller_filters = (
            (self.income, {
                "text": "Source B", "date_from_text": "01/10/2026",
                "date_to_text": "31/10/2026", "amount_from_text": "6",
                "amount_to_text": "10",
            }),
            (self.expenses, {
                "text": "stage1-match", "category_id": self.category_id,
                "payment_method": WALLET_PRIMARY, "date_from_text": "01/10/2026",
                "date_to_text": "31/10/2026", "amount_from_text": "10",
                "amount_to_text": "10",
            }),
            (self.transfers, {
                "text": "stage1-match", "from_wallet_id": WALLET_PRIMARY,
                "to_wallet_id": WALLET_SECONDARY, "date_from_text": "01/10/2026",
                "date_to_text": "31/10/2026", "amount_from_text": "3",
                "amount_to_text": "3",
            }),
        )
        for controller, filters in controller_filters:
            with self.subTest(controller=controller.__class__.__name__):
                export_result = controller.search_all(**filters)
                self.assertTrue(export_result.ok, export_result.message)
                paged_ids = []
                first_page = controller.search(page=1, **filters)
                self.assertTrue(first_page.ok, first_page.message)
                for page in range(1, first_page.data["pages"] + 1):
                    page_result = (first_page if page == 1
                                   else controller.search(page=page, **filters))
                    self.assertTrue(page_result.ok, page_result.message)
                    paged_ids.extend(row["id"] for row in page_result.data["rows"])
                self.assertEqual([row["id"] for row in export_result.data], paged_ids)
                empty_result = controller.search_all(text="no matching record")
                self.assertTrue(empty_result.ok, empty_result.message)
                self.assertEqual(empty_result.data, [])

    def test_expense_comment_visibility_checks_all_filtered_rows(self):
        for index in range(51):
            self.db.add_expense(
                "2026-10-01", self.category_id, self.subcategory_id, WALLET_PRIMARY,
                amount=5, comment="only matching comment" if index == 0 else "")
        self.db.add_expense("2026-10-02", self.category_id, self.subcategory_id,
                            WALLET_PRIMARY, amount=5)
        self.db.add_expense("2026-10-03", self.category_id, self.subcategory_id,
                            WALLET_PRIMARY, amount=5)

        filters = {
            "date_from_text": "01/10/2026",
            "date_to_text": "01/10/2026",
            "amount_from_text": "5",
            "amount_to_text": "5",
        }
        first_page = self.expenses.search(page=1, **filters)
        second_page = self.expenses.search(page=2, **filters)

        self.assertTrue(first_page.ok, first_page.message)
        self.assertTrue(second_page.ok, second_page.message)
        self.assertEqual(first_page.data["pages"], 2)
        self.assertTrue(first_page.data["has_comments"])
        self.assertTrue(second_page.data["has_comments"])

        without_comment = self.expenses.search(
            date_from_text="02/10/2026", date_to_text="03/10/2026")
        self.assertTrue(without_comment.ok, without_comment.message)
        self.assertEqual(without_comment.data["count"], 2)
        self.assertFalse(without_comment.data["has_comments"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
