"""Unit tests for the SQLite persistence layer (model/database.py).

Every test runs against a temporary directory cleaned up on teardown, ensuring the user's
live finance.db is never touched.
"""
from __future__ import annotations

import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent          # ensure project root is importable from any working directory
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from tests.profile_fixtures import (C, WALLET_PRIMARY, WALLET_SECONDARY,
                                   WALLET_EXTRA, WALLET_OTHER,
                                   WALLET_INCOME_ONLY, seed_profile)    # noqa: E402
from model.database import (Database, ExpenseFilter, IncomeFilter,           # noqa: E402
                            NegativeBalanceConfirmationNeeded, RepaymentFilter,
                            SurplusConfirmationNeeded)

D1, D2, D3 = "2026-10-01", "2026-10-02", "2026-10-03"


class DbTestCase(unittest.TestCase):
    """Shared base fixture providing an isolated temporary database and convenience helpers."""

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory(prefix="finance_test_")
        self.addCleanup(self._tmp.cleanup)
        self.db = Database(Path(self._tmp.name) / "test_finance.db")
        self.sub = seed_profile(self.db)
        self.source_id = self.db.get_sources()[0]["id"]

    # ---------- helpers ----------
    def income(self, amount, money_type: str, date: str = D1) -> int:
        return self.db.add_income(date, self.source_id, amount, money_type)

    def expense(self, amount, method: str, sub: str = "Item 1", date: str = D2,
                additional=0) -> int:
        """Record a free-amount expense."""
        cat_id, sub_id = self.sub[sub]
        return self.db.add_expense(date, cat_id, sub_id, method,
                                   amount=amount, additional_amount=additional)

    def fixed_expense(self, sub: str, quantity: int, method: str, date: str = D2) -> int:
        cat_id, sub_id = self.sub[sub]
        return self.db.add_expense(date, cat_id, sub_id, method, quantity=quantity)

    def repay(self, amount, money_type: str, date: str = D3) -> int:
        return self.db.add_debt_repayment(date, amount, money_type)

    def assertBalances(self, *, primary=0.0, secondary=0.0, account_c=0.0,
                       account_d=0.0, income_only=0.0, debt_balance=0.0) -> None:
        expected = {WALLET_PRIMARY: primary, WALLET_SECONDARY: secondary,
                    WALLET_EXTRA: account_c, WALLET_OTHER: account_d,
                    WALLET_INCOME_ONLY: income_only}
        actual = self.db.get_balances()
        balances = {row["id"]: row["balance"] for row in actual["wallets"]}
        for key, value in expected.items():
            with self.subTest(balance=key):
                self.assertEqual(round(balances[key] * 100), round(value * 100),
                                 f"{key}: βρέθηκε {balances[key]}, αναμενόταν {value}")
        self.assertEqual(round(actual["debt_balance"] * 100), round(debt_balance * 100))


# ======================================================================
#  Database initialization and seeding
# ======================================================================
class TestSetup(DbTestCase):
    def test_fresh_database_starts_without_taxonomy(self):
        fresh = Database(Path(self._tmp.name) / "fresh.db")
        self.assertEqual(fresh.get_sources(), [])
        self.assertEqual(fresh.get_categories(), [])
        self.assertEqual(fresh.get_subcategories(1), [])
        raw = sqlite3.connect(fresh.db_path)
        try:
            self.assertEqual(raw.execute("PRAGMA user_version").fetchone()[0], 2)
        finally:
            raw.close()

    def test_uses_temp_database_only(self):
        self.assertEqual(self.db.db_path.parent, Path(self._tmp.name))
        self.assertTrue(self.db.db_path.exists())

    def test_legacy_fixture_contains_expected_taxonomy(self):
        self.assertEqual(len(self.db.get_categories()), len(C.CATEGORIES))
        names = {r["name"] for r in self.db.get_sources()}
        self.assertTrue(set(C.DEFAULT_SOURCES) <= names)
        _, fixed_price_id = self.sub["Item 4"]
        self.assertEqual(self.db.get_subcategory(fixed_price_id)["fixed_price_cents"], 750)
        _, taxi_id = self.sub["Item 1"]
        self.assertIsNone(self.db.get_subcategory(taxi_id)["fixed_price_cents"])

    def test_existing_user_data_and_transactions_are_unchanged(self):
        source_id = self.db.add_source("Source D")
        category_id = self.db.add_category("Category C")
        subcategory_id = self.db.add_subcategory(category_id, "Item 13")
        self.db.add_income(D1, source_id, 25, C.WALLET_PRIMARY)
        self.db.add_expense(D2, category_id, subcategory_id, C.WALLET_SECONDARY, amount=8)

        def snapshot():
            raw = sqlite3.connect(self.db.db_path)
            try:
                tables = ("sources", "categories", "subcategories", "income", "expenses")
                return {
                    table: raw.execute(f"SELECT * FROM {table} ORDER BY id").fetchall()
                    for table in tables
                }
            finally:
                raw.close()

        before = snapshot()
        again = Database(self.db.db_path)
        self.assertEqual(snapshot(), before)
        self.assertEqual(again.get_income()[0]["amount"], 2500)
        self.assertEqual(again.get_expenses()[0]["amount"], 800)

    def test_seeding_is_idempotent(self):
        n_cat, n_src = len(self.db.get_categories()), len(self.db.get_sources())
        again = Database(self.db.db_path)                    # reopen the same database file
        self.assertEqual(len(again.get_categories()), n_cat)
        self.assertEqual(len(again.get_sources()), n_src)

    def test_debt_balance_uses_wallet_role_metadata(self):
        self.expense(12, C.WALLET_CREDIT)
        self.assertEqual(self.db.get_debt_balance_cents(), 1200)


# ======================================================================
#  CHECK constraints / validation
# ======================================================================
class TestConstraints(DbTestCase):
    def test_income_rejects_debt_money_type(self):
        with self.assertRaises(ValueError):
            self.income(10, C.WALLET_CREDIT)

    def test_expense_rejects_unknown_method(self):
        with self.assertRaises(ValueError):
            self.expense(10, "BITCOIN")

    def test_repayment_requires_wallet_with_repayment_capability(self):
        for bad in (C.WALLET_EXTRA, C.WALLET_OTHER):
            with self.subTest(money_type=bad):
                with self.assertRaises(ValueError):
                    self.db.add_debt_repayment(D3, 1, bad)

    def test_all_new_payment_methods_are_accepted(self):
        for m in C.INCOME_MONEY_TYPES:
            self.income(1, m)
        for m in C.EXPENSE_PAYMENT_METHODS:
            self.expense(1, m)

    def test_subcategory_must_belong_to_category(self):
        other_category, _ = self.sub["Item 1"]
        _, other_subcategory = self.sub["Item 9"]
        with self.assertRaises(ValueError):
            self.db.add_expense(D2, other_category, other_subcategory,
                                C.WALLET_PRIMARY, amount=5)

    def test_zero_total_expense_rejected(self):
        with self.assertRaises(ValueError):
            self.expense(0, C.WALLET_PRIMARY)


# ======================================================================
#  get_balances
# ======================================================================
class TestBalances(DbTestCase):
    def test_empty_database_has_zero_balances(self):
        self.assertBalances()

    def test_income_loads_each_balance(self):
        self.income("100,50", C.WALLET_PRIMARY)
        self.income(200, C.WALLET_SECONDARY)
        self.income("50.25", C.WALLET_EXTRA)
        self.income(30, C.WALLET_OTHER)
        self.assertBalances(primary=100.50, secondary=200, account_c=50.25, account_d=30)

    def test_expense_only_reduces_its_own_balance(self):
        for m in (C.WALLET_PRIMARY, C.WALLET_SECONDARY, C.WALLET_EXTRA, C.WALLET_OTHER):
            self.income(100, m)
        self.expense(10, C.WALLET_PRIMARY)
        self.expense(20, C.WALLET_SECONDARY)
        self.expense(30, C.WALLET_EXTRA)
        self.expense(40, C.WALLET_OTHER)
        self.assertBalances(primary=90, secondary=80, account_c=70, account_d=60)

    def test_fixed_price_expenses_use_unit_price_times_quantity(self):
        self.income(100, C.WALLET_PRIMARY)
        self.fixed_expense("Item 4", 2, C.WALLET_PRIMARY)              # 2 × 7,50 = 15,00
        self.fixed_expense("Item 5", 3, C.WALLET_PRIMARY)      # 3 × 0,80 =  2,40
        self.assertBalances(primary=82.60)

    def test_cents_arithmetic_has_no_float_drift(self):
        self.income("0,10", C.WALLET_PRIMARY)
        self.income("0,20", C.WALLET_PRIMARY)
        self.assertBalances(primary=0.30)

    def test_additional_amount_is_not_deducted_from_cash_or_card(self):
        self.income(50, C.WALLET_SECONDARY)
        self.expense(10, C.WALLET_SECONDARY, sub="Item 3", additional=5)
        self.assertBalances(secondary=40, account_c=-5)
        breakdown = {b["category"]: b["amount"] for b in self.db.get_category_breakdown()}
        self.assertAlmostEqual(breakdown["Category A"], 15.0)

    def test_negative_balance_is_allowed(self):
        self.expense(5, C.WALLET_EXTRA)
        self.assertBalances(account_c=-5)


class TestStatisticsBreakdown(DbTestCase):
    def test_statistics_months_include_income_only_months(self):
        self.income(20, C.WALLET_PRIMARY, "2026-11-05")
        self.expense(5, C.WALLET_PRIMARY, date="2026-10-02")

        self.assertEqual(self.db.get_statistics_months(), ["2026-11", "2026-10"])

    def test_detail_breakdown_includes_all_subcategories_and_additional_amount(self):
        category_id, subcategory_id = self.sub["Item 3"]
        self.db.add_expense("2026-10-05", category_id, subcategory_id, C.WALLET_SECONDARY,
                            amount=4, additional_amount=6)
        self.income(20, C.WALLET_PRIMARY, "2026-10-01")
        self.income(30, C.WALLET_INCOME_ONLY, "2026-10-02")

        result = self.db.get_category_subcategory_breakdown("2026-10")
        rows = {r["subcategory_id"]: r for r in result["rows"]}

        self.assertEqual(result["total_expenses_cents"], 1000)
        self.assertEqual(result["total_income_cents"], 5000)
        self.assertEqual(rows[subcategory_id]["amount_cents"], 1000)
        self.assertEqual(rows[self.sub["Item 1"][1]]["amount_cents"], 0)


# ======================================================================
#  Net Available (sum of included-in-net accounts minus positive debt)
# ======================================================================
class TestNetAvailable(DbTestCase):
    def net(self) -> int:
        return round(self.db.get_balances()["net_available"] * 100)

    def test_empty_database_is_zero(self):
        self.assertEqual(self.net(), 0)

    def test_without_debt_it_is_cash_plus_card(self):
        self.income(50, C.WALLET_PRIMARY)
        self.income("30,50", C.WALLET_SECONDARY)
        self.assertEqual(self.net(), 8050)

    def test_debt_source_is_never_counted_as_available_wallet_balance(self):
        self.income(100, C.WALLET_PRIMARY)
        self.expense(30, C.WALLET_CREDIT)
        self.assertBalances(primary=100, debt_balance=30)
        self.assertEqual(self.net(), 7000)

    def test_debt_expense_reduces_net_but_not_the_cash_and_card_balances(self):
        self.income(50, C.WALLET_PRIMARY)
        self.income(30, C.WALLET_SECONDARY)
        self.expense(12, C.WALLET_CREDIT)
        self.assertBalances(primary=50, secondary=30, debt_balance=12)
        self.assertEqual(self.net(), 6800)                    # 50 + 30 − 12

    def test_can_be_negative_when_debt_exceeds_cash_and_card(self):
        self.income(10, C.WALLET_PRIMARY)
        self.expense(30, C.WALLET_CREDIT)
        self.assertEqual(self.net(), -2000)                   # 10 − 30

    def test_account_c_account_d_and_additional_do_not_count(self):
        self.income(100, C.WALLET_EXTRA)
        self.income(100, C.WALLET_OTHER)
        self.income(100, C.WALLET_INCOME_ONLY)
        self.assertEqual(self.net(), 0)
        self.income(20, C.WALLET_PRIMARY)
        self.expense(5, C.WALLET_EXTRA)
        self.assertEqual(self.net(), 2000)

    def test_additional_field_of_supermarket_does_not_change_net(self):
        self.income(30, C.WALLET_INCOME_ONLY)
        self.income(50, C.WALLET_SECONDARY)
        self.expense(10, C.WALLET_SECONDARY, sub="Item 3", additional=5)
        self.assertEqual(self.net(), 4000)                    # only the 10 € from secondary wallet affects net

    def test_repayment_is_neutral_for_net(self):
        self.income(50, C.WALLET_PRIMARY)
        self.income(30, C.WALLET_SECONDARY)
        self.expense(12, C.WALLET_CREDIT)
        before = self.net()
        self.repay(5, C.WALLET_PRIMARY)                                 # -5 primary wallet, -5 debt
        self.repay(4, C.WALLET_SECONDARY)
        self.assertEqual(self.net(), before)
        self.assertBalances(primary=45, secondary=26, debt_balance=3)

    def test_surplus_in_savings_counts_as_zero_debt(self):
        self.income(50, C.WALLET_PRIMARY)
        self.expense(5, C.WALLET_CREDIT)
        with self.db._conn() as c:                            # direct 8 € repayment > 5 € debt (creating surplus)
            c.execute("INSERT INTO debt_repayments(date, amount, money_type) VALUES (?,?,?)",
                      (D3, 800, C.WALLET_PRIMARY))
        self.assertBalances(primary=42, debt_balance=-3)
        self.assertEqual(self.net(), 4200)                    # 42 − max(−3, 0) = 42

    def test_no_float_drift(self):
        self.income("0,10", C.WALLET_PRIMARY)
        self.income("0,20", C.WALLET_SECONDARY)
        self.expense("0,05", C.WALLET_CREDIT)
        self.assertEqual(self.net(), 25)


# ======================================================================
#  Debt lifecycle
# ======================================================================
class TestDebtCycle(DbTestCase):
    def setUp(self) -> None:
        super().setUp()
        self.income(50, C.WALLET_PRIMARY)
        self.income(30, C.WALLET_SECONDARY)

    def test_borrowing_creates_debt_without_touching_balances(self):
        self.expense(12, C.WALLET_CREDIT)
        self.assertBalances(primary=50, secondary=30, debt_balance=12)
        self.assertEqual(self.db.get_debt_balance_cents(), 1200)

    def test_repay_from_cash_reduces_cash_and_debt(self):
        self.expense(12, C.WALLET_CREDIT)
        self.repay(5, C.WALLET_PRIMARY)
        self.assertBalances(primary=45, secondary=30, debt_balance=7)

    def test_repay_from_card_reduces_card_and_debt(self):
        self.expense(12, C.WALLET_CREDIT)
        self.repay(4, C.WALLET_SECONDARY)
        self.assertBalances(primary=50, secondary=26, debt_balance=8)

    def test_full_cycle_with_mixed_repayments(self):
        self.income(10, C.WALLET_EXTRA)
        self.income(10, C.WALLET_OTHER)
        self.expense(12, C.WALLET_CREDIT)
        self.expense(8, C.WALLET_CREDIT, sub="Item 7")
        self.assertBalances(primary=50, secondary=30, account_c=10, account_d=10, debt_balance=20)

        self.repay(5, C.WALLET_PRIMARY)
        self.repay(15, C.WALLET_SECONDARY)
        self.assertBalances(primary=45, secondary=15, account_c=10, account_d=10, debt_balance=0)

    def test_no_repayment_possible_after_debt_is_cleared(self):
        self.expense(10, C.WALLET_CREDIT)
        self.repay(10, C.WALLET_PRIMARY)
        with self.assertRaises(ValueError):
            self.repay(1, C.WALLET_PRIMARY)

    def test_repayments_appear_in_history_with_correct_method(self):
        self.expense(10, C.WALLET_CREDIT)
        self.repay(3, C.WALLET_SECONDARY)
        rows = [r for r in self.db.get_full_history() if r["type"] == "repayment"]
        self.assertEqual([r["wallet"] for r in rows], ["Account B"])


# ======================================================================
#  Safety nets: operations creating negative debt (surplus) require allow_surplus=True
# ======================================================================
class TestDebtSafetyNets(DbTestCase):
    def test_repay_more_than_debt_is_rejected_and_changes_nothing(self):
        self.expense(10, C.WALLET_CREDIT)
        with self.assertRaises(ValueError) as ctx:
            self.repay("10.01", C.WALLET_PRIMARY)
        self.assertIn("ξεπερνά", str(ctx.exception))
        self.assertEqual(self.db.get_debt_balance_cents(), 1000)

    def test_cumulative_repayments_cannot_exceed_debt(self):
        self.expense(10, C.WALLET_CREDIT)
        self.repay(4, C.WALLET_PRIMARY)
        with self.assertRaises(ValueError):
            self.repay("6.01", C.WALLET_SECONDARY)
        self.repay(6, C.WALLET_SECONDARY)                                # exact remaining balance is allowed
        self.assertBalances(primary=-4, secondary=-6, debt_balance=0)

    def test_repay_without_any_debt_is_rejected(self):
        with self.assertRaises(ValueError):
            self.repay(1, C.WALLET_PRIMARY)

    def test_repay_with_invalid_amount_is_rejected(self):
        self.expense(10, C.WALLET_CREDIT)
        for bad in (0, -5):
            with self.subTest(amount=bad):
                with self.assertRaises(ValueError):
                    self.repay(bad, C.WALLET_PRIMARY)
        self.assertEqual(self.db.get_debt_balance_cents(), 1000)

    def test_repay_only_with_cash_or_card(self):
        self.expense(10, C.WALLET_CREDIT)
        for bad in (C.WALLET_EXTRA, C.WALLET_OTHER, C.WALLET_CREDIT):
            with self.subTest(money_type=bad):
                with self.assertRaises(ValueError):
                    self.repay(1, bad)
        self.assertEqual(self.db.get_debt_balance_cents(), 1000)

    def test_deleting_a_repaid_debt_expense_is_blocked_and_rolled_back(self):
        exp_id = self.expense(10, C.WALLET_CREDIT)
        self.repay(10, C.WALLET_PRIMARY)
        with self.assertRaises(ValueError):
            self.db.delete_expense(exp_id)
        self.assertIsNotNone(self.db.get_expense(exp_id))    # rolled back: expense remains intact
        self.assertBalances(primary=-10, debt_balance=0)

    def test_deleting_is_allowed_while_debt_stays_non_negative(self):
        a = self.expense(10, C.WALLET_CREDIT)
        b = self.expense(5, C.WALLET_CREDIT, sub="Item 7")
        self.repay(4, C.WALLET_PRIMARY)                      # remaining debt: 11
        self.db.delete_expense(b)                            # leaves 10 - 4 = 6 >= 0
        self.assertBalances(primary=-4, debt_balance=6)
        with self.assertRaises(ValueError):
            self.db.delete_expense(a)                        # would leave 0 - 4 < 0
        self.assertIsNotNone(self.db.get_expense(a))

    def test_lowering_a_repaid_debt_expense_is_blocked(self):
        exp_id = self.expense(10, C.WALLET_CREDIT)
        self.repay(8, C.WALLET_PRIMARY)
        cat_id, sub_id = self.sub["Item 1"]

        with self.assertRaises(ValueError):                  # 7 < 8 already repaid
            self.db.update_expense(exp_id, D2, cat_id, sub_id, C.WALLET_CREDIT, amount=7)
        self.assertEqual(self.db.get_expense(exp_id)["amount"], 1000)    # rollback

        self.db.update_expense(exp_id, D2, cat_id, sub_id, C.WALLET_CREDIT, amount=8)   # exact 8 -> OK
        self.assertEqual(self.db.get_debt_balance_cents(), 0)

    def test_changing_a_repaid_debt_expense_to_cash_is_blocked(self):
        exp_id = self.expense(10, C.WALLET_CREDIT)
        self.repay(8, C.WALLET_SECONDARY)
        cat_id, sub_id = self.sub["Item 1"]
        with self.assertRaises(ValueError):
            self.db.update_expense(exp_id, D2, cat_id, sub_id, C.WALLET_PRIMARY, amount=10)
        self.assertEqual(self.db.get_expense(exp_id)["payment_method"], C.WALLET_CREDIT)

    def test_deleting_non_debt_expense_is_always_allowed(self):
        self.expense(10, C.WALLET_CREDIT)
        self.repay(10, C.WALLET_PRIMARY)
        cash_id = self.expense(7, C.WALLET_PRIMARY)
        self.db.delete_expense(cash_id)
        self.assertIsNone(self.db.get_expense(cash_id))


# ======================================================================
#  Savings surplus (negative debt balance) with explicit confirmation
# ======================================================================
class TestDebtSurplus(DbTestCase):
    def setUp(self) -> None:
        super().setUp()
        self.income(50, C.WALLET_PRIMARY)
        self.income(30, C.WALLET_SECONDARY)

    def debt(self) -> int:
        return self.db.get_debt_balance_cents()

    def repay_ok(self, amount, money_type=C.WALLET_PRIMARY, date=D3, comment=""):
        return self.db.add_debt_repayment(date, amount, money_type, comment, allow_surplus=True)

    def test_exception_is_a_value_error_and_reports_the_surplus(self):
        self.expense(10, C.WALLET_CREDIT)
        with self.assertRaises(SurplusConfirmationNeeded) as ctx:
            self.repay("15", C.WALLET_PRIMARY)
        self.assertIsInstance(ctx.exception, ValueError)
        self.assertEqual(ctx.exception.surplus_cents, 500)
        self.assertEqual(self.debt(), 1000)                      # rolled back: not recorded

    def test_allow_surplus_accepts_a_repayment_above_the_debt(self):
        self.expense(10, C.WALLET_CREDIT)
        self.repay_ok(15)
        self.assertEqual(self.debt(), -500)
        self.assertBalances(primary=35, secondary=30, debt_balance=-5)

    def test_deposit_with_no_debt_at_all(self):
        self.repay_ok(10, C.WALLET_SECONDARY)
        self.assertEqual(self.debt(), -1000)
        self.assertBalances(primary=50, secondary=20, debt_balance=-10)

    def test_surplus_counts_as_zero_debt_in_net_available(self):
        self.repay_ok(10, C.WALLET_PRIMARY)
        self.assertBalances(primary=40, secondary=30, debt_balance=-10)
        self.assertEqual(round(self.db.get_balances()["net_available"] * 100), 7000)   # 40 + 30 − max(−10, 0)

    def test_a_new_debt_expense_consumes_the_surplus_without_asking(self):
        self.repay_ok(50, C.WALLET_PRIMARY)
        self.expense(20, C.WALLET_CREDIT)                               # consumes surplus without confirmation
        self.assertEqual(self.debt(), -3000)

    def test_second_deposit_on_top_of_a_surplus_asks_again(self):
        self.repay_ok(5)
        with self.assertRaises(SurplusConfirmationNeeded) as ctx:
            self.repay(3, C.WALLET_PRIMARY)
        self.assertEqual(ctx.exception.surplus_cents, 800)

    def test_exact_repayment_of_the_debt_needs_no_confirmation(self):
        self.expense(10, C.WALLET_CREDIT)
        self.repay(10, C.WALLET_PRIMARY)
        self.assertEqual(self.debt(), 0)

    def test_deleting_a_debt_expense_that_grows_the_surplus_asks(self):
        a = self.expense(10, C.WALLET_CREDIT)
        self.repay_ok(15)                                        # surplus: 5
        with self.assertRaises(SurplusConfirmationNeeded) as ctx:
            self.db.delete_expense(a)
        self.assertEqual(ctx.exception.surplus_cents, 1500)
        self.assertIsNotNone(self.db.get_expense(a))             # rollback
        self.db.delete_expense(a, allow_surplus=True)
        self.assertEqual(self.debt(), -1500)

    def test_lowering_a_debt_expense_below_the_repaid_amount_asks(self):
        a = self.expense(10, C.WALLET_CREDIT)
        self.repay(8, C.WALLET_PRIMARY)
        cat_id, sub_id = self.sub["Item 1"]
        with self.assertRaises(SurplusConfirmationNeeded):
            self.db.update_expense(a, D2, cat_id, sub_id, C.WALLET_CREDIT, amount=5)
        self.assertEqual(self.db.get_expense(a)["amount"], 1000)
        self.db.update_expense(a, D2, cat_id, sub_id, C.WALLET_CREDIT, amount=5, allow_surplus=True)
        self.assertEqual(self.debt(), -300)

    def test_unrelated_changes_never_ask_while_a_surplus_exists(self):
        self.expense(10, C.WALLET_CREDIT)
        self.repay_ok(15)                                        # surplus: 5
        cash_id = self.expense(7, C.WALLET_PRIMARY)
        cat_id, sub_id = self.sub["Item 1"]
        self.db.update_expense(cash_id, D2, cat_id, sub_id, C.WALLET_SECONDARY, amount=9)
        self.db.delete_expense(cash_id)
        self.assertEqual(self.debt(), -500)

    def test_update_repayment_asks_only_when_it_creates_or_grows_surplus(self):
        self.expense(10, C.WALLET_CREDIT)
        rid = self.repay(4, C.WALLET_PRIMARY)                              # remaining debt: 6
        with self.assertRaises(SurplusConfirmationNeeded) as ctx:
            self.db.update_debt_repayment(rid, D3, 12, C.WALLET_PRIMARY)
        self.assertEqual(ctx.exception.surplus_cents, 200)
        self.assertEqual(self.db.get_debt_repayment(rid)["amount"], 400)
        self.db.update_debt_repayment(rid, D3, 3, C.WALLET_SECONDARY, "μικρότερη")   # smaller repayment -> no prompt
        row = self.db.get_debt_repayment(rid)
        self.assertEqual((row["amount"], row["money_type"], row["comment"]), (300, C.WALLET_SECONDARY, "μικρότερη"))
        self.db.update_debt_repayment(rid, D3, 12, C.WALLET_PRIMARY, allow_surplus=True)
        self.assertEqual(self.debt(), -200)

    def test_update_and_delete_repayment_validation(self):
        self.expense(10, C.WALLET_CREDIT)
        rid = self.repay(4, C.WALLET_PRIMARY)
        for args in ((9999, D3, 1, C.WALLET_PRIMARY), (rid, D3, 0, C.WALLET_PRIMARY), (rid, D3, -1, C.WALLET_PRIMARY),
                     (rid, D3, 1, C.WALLET_EXTRA)):
            with self.subTest(args=args):
                with self.assertRaises(ValueError):
                    self.db.update_debt_repayment(*args)
        with self.assertRaises(ValueError):
            self.db.delete_debt_repayment(9999)
        self.assertEqual(self.debt(), 600)

    def test_deleting_a_repayment_restores_the_debt_and_never_asks(self):
        self.expense(10, C.WALLET_CREDIT)
        rid = self.repay_ok(15)                                  # surplus: 5
        self.db.delete_debt_repayment(rid)
        self.assertEqual(self.debt(), 1000)
        self.assertIsNone(self.db.get_debt_repayment(rid))

    def test_surplus_repayments_show_in_the_full_history(self):
        self.repay_ok(10, C.WALLET_SECONDARY)
        rows = [r for r in self.db.get_full_history() if r["type"] == "repayment"]
        self.assertEqual([r["wallet"] for r in rows], ["Account B"])


class TestNegativeBalanceGuard(DbTestCase):
    """When allow_negative=False, mutations that push or worsen a tracked balance below zero raise NegativeBalanceConfirmationNeeded."""

    def setUp(self) -> None:
        super().setUp()
        self.cash_inc = self.income(50, C.WALLET_PRIMARY)
        self.income(30, C.WALLET_SECONDARY)
        self.income(10, C.WALLET_EXTRA)
        self.income(10, C.WALLET_OTHER)
        self.income(20, C.WALLET_INCOME_ONLY)

    def strict_expense(self, amount, method, sub="Item 1", additional=0):
        cat_id, sub_id = self.sub[sub]
        return self.db.add_expense(D2, cat_id, sub_id, method, amount=amount, additional_amount=additional,
                                   allow_negative=False)

    def items(self, ctx):
        return [(i.key, i.available, i.after) for i in ctx.exception.items]

    def test_exception_is_a_value_error_with_available_and_after(self):
        with self.assertRaises(NegativeBalanceConfirmationNeeded) as ctx:
            self.strict_expense(60, C.WALLET_PRIMARY)
        self.assertIsInstance(ctx.exception, ValueError)
        self.assertEqual(self.items(ctx), [(WALLET_PRIMARY, 5000, -1000)])
        self.assertEqual(self.db.get_expenses(), [])                 # rollback

    def test_every_payment_method_is_checked(self):
        for method, limit in ((C.WALLET_PRIMARY, 50), (C.WALLET_SECONDARY, 30),
                              (C.WALLET_EXTRA, 10), (C.WALLET_OTHER, 10)):
            with self.subTest(method=method):
                self.strict_expense(limit, method)                   # exact 0 is allowed
                with self.assertRaises(NegativeBalanceConfirmationNeeded) as ctx:
                    self.strict_expense("0,01", method)              # drops from 0 to -0.01
                self.assertEqual(self.items(ctx), [(method, 0, -1)])

    def test_debt_expense_is_never_checked(self):
        self.strict_expense(1000, C.WALLET_CREDIT)
        self.assertBalances(primary=50, secondary=30, account_c=10, account_d=10, income_only=20, debt_balance=1000)

    def test_supermarket_additional_field_is_checked(self):
        with self.assertRaises(NegativeBalanceConfirmationNeeded) as ctx:
            self.strict_expense(5, C.WALLET_SECONDARY, sub="Item 3", additional=20)
        self.assertEqual(self.items(ctx), [(WALLET_EXTRA, 1000, -1000)])

    def test_supermarket_can_make_two_balances_negative_in_one_question(self):
        with self.assertRaises(NegativeBalanceConfirmationNeeded) as ctx:
            self.strict_expense(40, C.WALLET_SECONDARY, sub="Item 3", additional=30)
        self.assertEqual(self.items(ctx), [(WALLET_SECONDARY, 3000, -1000),
                                           (WALLET_EXTRA, 1000, -2000)])

    def test_default_is_permissive_and_the_balance_simply_goes_negative(self):
        self.expense(60, C.WALLET_PRIMARY)                                     # allow_negative=True (Model default)
        self.assertBalances(primary=-10, secondary=30, account_c=10, account_d=10, income_only=20)

    def test_already_negative_balance_only_asks_when_the_change_makes_it_worse(self):
        self.expense(60, C.WALLET_PRIMARY)                                     # primary at -10 (unguarded)
        self.strict_expense(5, C.WALLET_SECONDARY)                             # primary untouched: no prompt
        with self.assertRaises(NegativeBalanceConfirmationNeeded) as ctx:
            self.strict_expense(1, C.WALLET_PRIMARY)                           # −10 -> −11
        self.assertEqual(self.items(ctx), [(WALLET_PRIMARY, -1000, -1100)])

    def test_update_checks_the_balance_without_the_old_amount(self):
        exp_id = self.expense(40, C.WALLET_PRIMARY)                            # remaining balance: 10
        cat_id, sub_id = self.sub["Item 1"]
        with self.assertRaises(NegativeBalanceConfirmationNeeded) as ctx:
            self.db.update_expense(exp_id, D2, cat_id, sub_id, C.WALLET_PRIMARY, amount=55, allow_negative=False)
        self.assertEqual(self.items(ctx), [(WALLET_PRIMARY, 5000, -500)])
        self.assertEqual(self.db.get_expense(exp_id)["amount"], 4000)
        self.db.update_expense(exp_id, D2, cat_id, sub_id, C.WALLET_PRIMARY, amount=50, allow_negative=False)   # exact 0
        self.db.update_expense(exp_id, D2, cat_id, sub_id, C.WALLET_PRIMARY, amount=55)                         # permissive

    def test_update_that_does_not_make_things_worse_never_asks(self):
        exp_id = self.expense(60, C.WALLET_PRIMARY)                            # primary at -10
        cat_id, sub_id = self.sub["Item 1"]
        self.db.update_expense(exp_id, D2, cat_id, sub_id, C.WALLET_PRIMARY, amount=55, comment="χωρίς ερώτηση",
                               allow_negative=False)                 # -10 -> -5: balance improves
        self.db.update_expense(exp_id, D2, cat_id, sub_id, C.WALLET_PRIMARY, amount=55, comment="άλλο σχόλιο",
                               allow_negative=False)                 # unchanged amount

    def test_update_moving_to_another_method_checks_the_new_one(self):
        exp_id = self.expense(20, C.WALLET_PRIMARY)
        cat_id, sub_id = self.sub["Item 1"]
        with self.assertRaises(NegativeBalanceConfirmationNeeded) as ctx:
            self.db.update_expense(exp_id, D2, cat_id, sub_id, C.WALLET_SECONDARY, amount=40, allow_negative=False)
        self.assertEqual(self.items(ctx), [(WALLET_SECONDARY, 3000, -1000)])

    def test_batch_is_checked_once_for_the_total_and_is_all_or_nothing(self):
        cat_id, blue = self.sub["Item 5"]
        _, brown = self.sub["Item 6"]
        rows = [dict(date=D2, category_id=cat_id, subcategory_id=blue, payment_method=C.WALLET_EXTRA,
                     quantity=10), dict(date=D2, category_id=cat_id, subcategory_id=brown,
                                       payment_method=C.WALLET_EXTRA, quantity=10)]
        with self.assertRaises(NegativeBalanceConfirmationNeeded) as ctx:
            self.db.add_expense_batch(rows, allow_negative=False)
        self.assertEqual(self.items(ctx), [(WALLET_EXTRA, 1000, -200)])
        self.assertEqual(self.db.get_expenses(), [])
        self.assertEqual(len(self.db.add_expense_batch(rows)), 2)

    def test_deleting_an_expense_never_asks(self):
        exp_id = self.expense(60, C.WALLET_PRIMARY)
        self.db.delete_expense(exp_id)
        self.assertBalances(primary=50, secondary=30, account_c=10, account_d=10, income_only=20)

    def test_deleting_an_income_that_is_already_spent_asks(self):
        self.expense(40, C.WALLET_PRIMARY)                                     # remaining balance: 10
        with self.assertRaises(NegativeBalanceConfirmationNeeded) as ctx:
            self.db.delete_income(self.cash_inc, allow_negative=False)
        self.assertEqual(self.items(ctx), [(WALLET_PRIMARY, 1000, -4000)])
        self.assertEqual(len(self.db.get_income()), 5)
        self.db.delete_income(self.cash_inc)                         # permissive

    def test_lowering_or_retyping_an_income_asks_but_raising_it_does_not(self):
        self.expense(40, C.WALLET_PRIMARY)
        args = (D1, self.source_id)
        with self.assertRaises(NegativeBalanceConfirmationNeeded):
            self.db.update_income(self.cash_inc, *args, 30, C.WALLET_PRIMARY, allow_negative=False)
        with self.assertRaises(NegativeBalanceConfirmationNeeded):
            self.db.update_income(self.cash_inc, *args, 50, C.WALLET_SECONDARY, allow_negative=False)   # primary loses 50
        self.db.update_income(self.cash_inc, *args, 80, C.WALLET_PRIMARY, allow_negative=False)

    def test_repayment_from_card_or_cash_asks_when_it_goes_negative(self):
        self.expense(100, C.WALLET_CREDIT)                                  # debt: 100
        with self.assertRaises(NegativeBalanceConfirmationNeeded) as ctx:
            self.db.add_debt_repayment(D3, 40, C.WALLET_SECONDARY, allow_negative=False)
        self.assertEqual(self.items(ctx), [(WALLET_SECONDARY, 3000, -1000)])
        self.assertEqual(self.debt_cents(), 10000)
        self.db.add_debt_repayment(D3, 30, C.WALLET_SECONDARY, allow_negative=False)      # exact 0

    def debt_cents(self) -> int:
        return self.db.get_debt_balance_cents()

    def test_updating_a_repayment_asks_and_deleting_never_does(self):
        self.expense(100, C.WALLET_CREDIT)
        rid = self.db.add_debt_repayment(D3, 10, C.WALLET_SECONDARY)
        with self.assertRaises(NegativeBalanceConfirmationNeeded):
            self.db.update_debt_repayment(rid, D3, 40, C.WALLET_SECONDARY, allow_negative=False)
        self.db.update_debt_repayment(rid, D3, 5, C.WALLET_SECONDARY, allow_negative=False)   # smaller amount: no prompt
        self.db.delete_debt_repayment(rid)

    def test_surplus_and_negative_balance_are_two_separate_confirmations(self):
        self.expense(10, C.WALLET_CREDIT)                                   # debt: 10, primary: 50
        with self.assertRaises(SurplusConfirmationNeeded):
            self.db.add_debt_repayment(D3, 60, C.WALLET_PRIMARY, allow_negative=False)   # surplus checked first
        with self.assertRaises(NegativeBalanceConfirmationNeeded):
            self.db.add_debt_repayment(D3, 60, C.WALLET_PRIMARY, allow_surplus=True, allow_negative=False)
        self.db.add_debt_repayment(D3, 60, C.WALLET_PRIMARY, allow_surplus=True, allow_negative=True)
        self.assertBalances(primary=-10, debt_balance=-50, secondary=30, account_c=10, account_d=10, income_only=20)


class TestRepaymentSearch(DbTestCase):
    def setUp(self) -> None:
        super().setUp()
        self.expense(100, C.WALLET_CREDIT)
        add = self.db.add_debt_repayment
        add("2026-10-01", 10, C.WALLET_PRIMARY, "sample note with friends")
        add("2026-10-05", 20, C.WALLET_SECONDARY, "")
        add("2026-10-09", 5, C.WALLET_PRIMARY, "gift")

    def search(self, limit=50, offset=0, **kw):
        return self.db.search_debt_repayments(RepaymentFilter(**kw), limit, offset)

    def test_no_filter_returns_everything_newest_first_with_total(self):
        rows, count, total = self.search()
        self.assertEqual((len(rows), count, total), (3, 3, 3500))
        self.assertEqual([r["date"] for r in rows], ["2026-10-09", "2026-10-05", "2026-10-01"])

    def test_filter_by_type_and_dates(self):
        self.assertEqual(self.search(money_type=C.WALLET_PRIMARY)[1:], (2, 1500))
        self.assertEqual(self.search(date_from="2026-10-05", date_to="2026-10-09")[1:], (2, 2500))
        self.assertEqual(self.search(money_type=C.WALLET_SECONDARY, date_to="2026-10-04")[1], 0)

    def test_text_search_in_comment_ignores_case_and_accents(self):
        for q in ("sample", "FRIENDS", "GIFT"):
            with self.subTest(q=q):
                self.assertEqual(self.search(text=q)[1], 1)
        self.assertEqual(self.search(text="%")[1], 0)

    def test_pagination_has_no_overlap(self):
        p1, count, _ = self.search(limit=2, offset=0)
        p2, _, _ = self.search(limit=2, offset=2)
        self.assertEqual((len(p1), len(p2), count), (2, 1, 3))
        self.assertEqual(len({r["id"] for r in p1 + p2}), 3)

    def test_filter_is_active_flag(self):
        self.assertFalse(RepaymentFilter().is_active())
        self.assertTrue(RepaymentFilter(money_type=C.WALLET_PRIMARY).is_active())
        self.assertTrue(RepaymentFilter(amount_from=0).is_active())

    def test_amount_range_is_inclusive(self):                          # amounts: 10 · 20 · 5 €
        self.assertEqual(self.search(amount_from=1000)[1:], (2, 3000))
        self.assertEqual(self.search(amount_to=1000)[1:], (2, 1500))
        self.assertEqual(self.search(amount_from=500, amount_to=1000, money_type=C.WALLET_PRIMARY)[1:], (2, 1500))


# ======================================================================
#  Full history / export wallet labels
# ======================================================================
class TestFullHistory(DbTestCase):
    def test_method_labels_for_every_payment_type(self):
        self.income(10, C.WALLET_EXTRA)
        self.income(10, C.WALLET_OTHER)
        self.expense(5, C.WALLET_CREDIT)
        self.expense(5, C.WALLET_OTHER)
        self.repay(3, C.WALLET_SECONDARY)

        rows = self.db.get_full_history()
        by_type = lambda t: sorted(r["wallet"] for r in rows if r["type"] == t)
        self.assertEqual(by_type("income"), ["Account C", "Account D"])
        self.assertEqual(by_type("expense"), ["Account D", "Credit account"])
        self.assertEqual(by_type("repayment"), ["Account B"])

    def test_expense_amount_in_history_includes_additional(self):
        self.expense(10, C.WALLET_SECONDARY, sub="Item 3", additional=5)
        row = next(r for r in self.db.get_full_history() if r["type"] == "expense")
        self.assertAlmostEqual(row["amount"], 15.0)


class TestCategoryManagement(DbTestCase):
    def test_add_category_and_subcategory(self):
        cat_id = self.db.add_category("  Category C  ")
        self.assertEqual(self.db.get_categories()[-1]["name"], "Category C")
        sub_id = self.db.add_subcategory(cat_id, "Item 13")
        row = self.db.get_subcategory(sub_id)
        self.assertEqual(row["category_id"], cat_id)
        self.assertIsNone(row["fixed_price_cents"])

    def test_duplicate_category_rejected_ignoring_case(self):
        with self.assertRaises(ValueError):
            self.db.add_category("category a")

    def test_subcategory_name_is_unique_across_categories(self):
        cat_id = self.db.add_category("Category C")
        with self.assertRaises(ValueError) as ctx:
            self.db.add_subcategory(cat_id, "Item 1")
        self.assertIn("Category A", str(ctx.exception))

    def test_fixed_price_subcategory_computes_amount(self):
        cat_id = self.db.add_category("Category C")
        sub_id = self.db.add_subcategory(cat_id, "Item 13", "2,50")
        self.income(20, C.WALLET_PRIMARY)
        self.db.add_expense(D2, cat_id, sub_id, C.WALLET_PRIMARY, quantity=3)     # 3 × 2,50
        self.assertBalances(primary=12.50)

    def test_invalid_input_rejected(self):
        cat_id = self.db.add_category("Category C")
        for name, price in (("", None), ("Χ", 0), ("Χ", "-1")):
            with self.subTest(name=name, price=price):
                with self.assertRaises(ValueError):
                    self.db.add_subcategory(cat_id, name, price)
        with self.assertRaises(ValueError):
            self.db.add_subcategory(9999, "ΧΧΧ")

    def test_user_additions_survive_reopening(self):
        cat_id = self.db.add_category("Category C")
        self.db.add_subcategory(cat_id, "Item 13")
        again = Database(self.db.db_path)                      # reopen database file
        self.assertIn("Category C", [r["name"] for r in again.get_categories()])
        self.assertEqual([r["name"] for r in again.get_subcategories(cat_id)], ["Item 13"])

# ======================================================================
#  Rename / Delete
# ======================================================================
class TestSourceManagement(DbTestCase):
    def _sid(self, name: str) -> int:
        return next(r["id"] for r in self.db.get_sources() if r["name"] == name)

    def test_rename_source_and_income_follows(self):
        sid = self._sid("Source B")
        self.db.add_income(D1, sid, 10, C.WALLET_PRIMARY)
        self.db.rename_source(sid, "  Source B Updated ")
        self.assertEqual(self.db.get_income()[0]["source"], "Source B Updated")

    def test_rename_source_duplicate_rejected_ignoring_case(self):
        with self.assertRaises(ValueError):
            self.db.rename_source(self._sid("Source B"), "source a")

    def test_rename_source_case_only_change_allowed(self):
        sid = self._sid("Source A")
        self.db.rename_source(sid, "source a")
        self.assertIn("source a", [r["name"] for r in self.db.get_sources()])

    def test_rename_source_empty_or_unknown_rejected(self):
        for sid, name in ((self._sid("Source B"), "  "), (9999, "Χ")):
            with self.subTest(sid=sid, name=name):
                with self.assertRaises(ValueError):
                    self.db.rename_source(sid, name)

    def test_delete_unused_source(self):
        sid = self._sid("Source C")
        self.db.delete_source(sid)
        self.assertNotIn("Source C", [r["name"] for r in self.db.get_sources()])

    def test_delete_used_source_blocked_with_count(self):
        sid = self._sid("Source B")
        self.db.add_income(D1, sid, 10, C.WALLET_PRIMARY)
        self.db.add_income(D2, sid, 5, C.WALLET_SECONDARY)
        with self.assertRaises(ValueError) as ctx:
            self.db.delete_source(sid)
        self.assertIn("2 καταχωρημένα έσοδα", str(ctx.exception))
        self.assertIn("Source B", [r["name"] for r in self.db.get_sources()])

    def test_delete_used_source_singular_message(self):
        sid = self._sid("Source B")
        self.db.add_income(D1, sid, 10, C.WALLET_PRIMARY)
        with self.assertRaises(ValueError) as ctx:
            self.db.delete_source(sid)
        self.assertIn("1 καταχωρημένο έσοδο", str(ctx.exception))


class TestCategoryAndSubcategoryManagement(DbTestCase):
    def _cat(self, name: str) -> int:
        return next(r["id"] for r in self.db.get_categories() if r["name"] == name)

    # ---------- categories ----------
    def test_rename_category_shows_in_history(self):
        self.expense(5, C.WALLET_PRIMARY, sub="Item 2")
        self.db.rename_category(self._cat("Category A"), "Category A Updated")
        row = next(r for r in self.db.get_full_history() if r["type"] == "expense")
        self.assertEqual(row["category"], "Category A Updated")

    def test_rename_category_duplicate_rejected(self):
        with self.assertRaises(ValueError):
            self.db.rename_category(self._cat("Category A"), "Category B")

    def test_delete_category_with_expenses_blocked(self):
        self.expense(5, C.WALLET_PRIMARY, sub="Item 2")
        cat_id = self._cat("Category A")
        with self.assertRaises(ValueError) as ctx:
            self.db.delete_category(cat_id)
        self.assertIn("1 καταχωρημένο έξοδο", str(ctx.exception))
        self.assertIn("Category A", [r["name"] for r in self.db.get_categories()])

    def test_delete_unused_category_removes_its_subcategories(self):
        cat_id = self.db.add_category("Category C")
        self.db.add_subcategory(cat_id, "Item 13")
        self.db.delete_category(cat_id)
        self.assertNotIn("Category C", [r["name"] for r in self.db.get_categories()])
        self.assertEqual(self.db.get_subcategories(cat_id), [])

    def test_category_with_configured_subcategories_can_be_deleted_when_unused(self):
        cat_id = self._cat("Category A")
        self.db.delete_category(cat_id)
        self.assertNotIn("Category A", [r["name"] for r in self.db.get_categories()])
        self.assertEqual(self.db.get_subcategories(cat_id), [])

    def test_delete_unused_seeded_category_is_allowed(self):
        self.db.delete_category(self._cat("Category B"))
        self.assertNotIn("Category B", [r["name"] for r in self.db.get_categories()])
        self.assertNotIn("Item 9", [r["name"] for r in self.db.get_subcategories(2)])

    # ---------- subcategories ----------
    def test_rename_subcategory_keeps_expenses_linked(self):
        self.expense(5, C.WALLET_PRIMARY, sub="Item 2")
        _, sid = self.sub["Item 2"]
        self.db.rename_subcategory(sid, "Item 2B")
        row = next(r for r in self.db.get_full_history() if r["type"] == "expense")
        self.assertEqual(row["subcategory"], "Item 2B")

    def test_rename_subcategory_duplicate_mentions_category(self):
        _, sid = self.sub["Item 2"]
        with self.assertRaises(ValueError) as ctx:
            self.db.rename_subcategory(sid, "Item 1")
        self.assertIn("Category A", str(ctx.exception))

    def test_rename_subcategory_case_only_change_allowed(self):
        _, sid = self.sub["Item 2"]
        self.db.rename_subcategory(sid, "Νερό")
        self.assertEqual(self.db.get_subcategory(sid)["name"], "Νερό")

    def test_configured_subcategories_can_be_renamed_without_losing_metadata(self):
        for name in ("Item 1", "Item 3", "Item 5", "Item 6"):
            _, sid = self.sub[name]
            before = self.db.get_subcategory(sid)
            with self.subTest(sub=name):
                self.db.rename_subcategory(sid, name + " Updated")
                after = self.db.get_subcategory(sid)
                self.assertEqual(after["name"], name + " Updated")
                for key in ("fixed_price_cents", "additional_wallet_id", "group_name", "comment_hint"):
                    self.assertEqual(after[key], before[key])

    def test_delete_used_subcategory_blocked_with_count(self):
        self.expense(5, C.WALLET_PRIMARY, sub="Item 2")
        self.expense(3, C.WALLET_SECONDARY, sub="Item 2")
        _, sid = self.sub["Item 2"]
        with self.assertRaises(ValueError) as ctx:
            self.db.delete_subcategory(sid)
        self.assertIn("2 καταχωρημένα έξοδα", str(ctx.exception))
        self.assertIsNotNone(self.db.get_subcategory(sid))

    def test_delete_unused_subcategory(self):
        _, sid = self.sub["Item 11"]
        self.db.delete_subcategory(sid)
        self.assertIsNone(self.db.get_subcategory(sid))

    def test_unknown_ids_rejected(self):
        for fn in (self.db.delete_category, self.db.delete_subcategory):
            with self.subTest(fn=fn.__name__):
                with self.assertRaises(ValueError):
                    fn(9999)


class TestFixedPriceEditing(DbTestCase):
    """Updating a subcategory unit price applies only to new expenses; historical rows keep their unit_price snapshot."""

    def price(self, name: str):
        return self.db.get_subcategory(self.sub[name][1])["fixed_price_cents"]

    def test_price_changes_and_new_expenses_use_it(self):
        self.db.update_subcategory(self.sub["Item 4"][1], new_price="8,00")
        self.assertEqual(self.price("Item 4"), 800)
        new_id = self.fixed_expense("Item 4", 2, C.WALLET_PRIMARY)
        row = self.db.get_expense(new_id)
        self.assertEqual((row["unit_price"], row["amount"]), (800, 1600))

    def test_old_expenses_and_balances_do_not_change(self):
        self.income(100, C.WALLET_PRIMARY)
        old_id = self.fixed_expense("Item 4", 2, C.WALLET_PRIMARY)                  # 2 × 7,50
        self.assertBalances(primary=85)
        self.db.update_subcategory(self.sub["Item 4"][1], new_price=9)
        row = self.db.get_expense(old_id)
        self.assertEqual((row["unit_price"], row["amount"]), (750, 1500))
        self.assertBalances(primary=85)

    def test_editing_an_old_expense_of_the_same_subcategory_keeps_its_old_price(self):
        old_id = self.fixed_expense("Item 4", 1, C.WALLET_PRIMARY)
        self.db.update_subcategory(self.sub["Item 4"][1], new_price=9)
        cat_id, sub_id = self.sub["Item 4"]
        self.db.update_expense(old_id, D2, cat_id, sub_id, C.WALLET_PRIMARY, quantity=3)
        row = self.db.get_expense(old_id)
        self.assertEqual((row["unit_price"], row["amount"]), (750, 2250))   # 3 × 7,50 (historical price)

    def test_invalid_prices_are_rejected_and_change_nothing(self):
        sid = self.sub["Item 4"][1]
        for bad in (0, "0", -1, "-2,5"):
            with self.subTest(price=bad):
                with self.assertRaises(ValueError):
                    self.db.update_subcategory(sid, new_price=bad)
        self.assertEqual(self.price("Item 4"), 750)

    def test_free_amount_subcategories_cannot_get_a_price(self):
        with self.assertRaises(ValueError) as ctx:
            self.db.update_subcategory(self.sub["Item 1"][1], new_price=5)
        self.assertIn("δεν έχει σταθερή τιμή", str(ctx.exception))
        self.assertIsNone(self.db.get_subcategory(self.sub["Item 1"][1])["fixed_price_cents"])

    def test_unknown_subcategory_and_no_change_are_rejected(self):
        with self.assertRaises(ValueError):
            self.db.update_subcategory(9999, new_price=5)
        with self.assertRaises(ValueError):
            self.db.update_subcategory(self.sub["Item 4"][1])

    def test_rename_and_price_together(self):
        sid = self.sub["Item 4"][1]
        self.db.update_subcategory(sid, new_name="  Item 4B ", new_price="8,5")
        row = self.db.get_subcategory(sid)
        self.assertEqual((row["name"], row["fixed_price_cents"]), ("Item 4B", 850))

    def test_rename_and_price_are_all_or_nothing(self):
        sid = self.sub["Item 4"][1]
        with self.assertRaises(ValueError):                              # "Item 5" already exists
            self.db.update_subcategory(sid, new_name="Item 5", new_price=9)
        row = self.db.get_subcategory(sid)
        self.assertEqual((row["name"], row["fixed_price_cents"]), ("Item 4", 750))
        with self.assertRaises(ValueError):                              # price check fails after rename -> rolled back
            self.db.update_subcategory(self.sub["Item 1"][1], new_name="Item 1B", new_price=5)
        self.assertEqual(self.db.get_subcategory(self.sub["Item 1"][1])["name"], "Item 1")

    def test_ticket_prices_can_change_but_not_the_names(self):
        blue = self.sub["Item 5"][1]
        self.db.update_subcategory(blue, new_price="0,90")
        self.assertEqual(self.price("Item 5"), 90)
        with self.assertRaises(ValueError):
            self.db.update_subcategory(blue, new_name="Item 10")
        self.assertEqual(self.db.get_subcategory(blue)["name"], "Item 5")

    def test_several_prices_at_once_are_all_or_nothing(self):
        blue, brown = self.sub["Item 5"][1], self.sub["Item 6"][1]
        self.db.update_fixed_prices({blue: "0,90", brown: "1,10"})
        self.assertEqual((self.price("Item 5"), self.price("Item 6")), (90, 110))
        with self.assertRaises(ValueError):                              # second item is not fixed-price
            self.db.update_fixed_prices({blue: "5", self.sub["Item 1"][1]: "1"})
        self.assertEqual(self.price("Item 5"), 90)
        with self.assertRaises(ValueError):
            self.db.update_fixed_prices({})


class TestUserConfigurationPersists(DbTestCase):
    def test_deleted_source_is_not_resurrected(self):
        sid = next(r["id"] for r in self.db.get_sources() if r["name"] == "Source C")
        self.db.delete_source(sid)
        again = Database(self.db.db_path)
        self.assertNotIn("Source C", [r["name"] for r in again.get_sources()])

    def test_renamed_category_is_not_duplicated(self):
        cat_id = next(r["id"] for r in self.db.get_categories() if r["name"] == "Category A")
        self.db.rename_category(cat_id, "Category A Updated")
        again = Database(self.db.db_path)
        names = [r["name"] for r in again.get_categories()]
        self.assertIn("Category A Updated", names)
        self.assertNotIn("Category A", names)
        self.assertEqual(len(names), len(C.CATEGORIES))

    def test_deleted_subcategory_is_not_resurrected(self):
        _, sid = self.sub["Item 12"]
        self.db.delete_subcategory(sid)
        again = Database(self.db.db_path)
        all_subs = [s["name"] for c in again.get_categories()
                    for s in again.get_subcategories(c["id"])]
        self.assertNotIn("Item 12", all_subs)

    def test_database_without_user_version_is_not_seeded_or_changed(self):
        raw = sqlite3.connect(self.db.db_path)
        raw.execute("PRAGMA user_version = 0")
        raw.commit()
        raw.close()
        n_cat, n_src = len(self.db.get_categories()), len(self.db.get_sources())
        again = Database(self.db.db_path)
        self.assertEqual(len(again.get_categories()), n_cat)
        self.assertEqual(len(again.get_sources()), n_src)
        raw = sqlite3.connect(self.db.db_path)
        try:
            self.assertEqual(raw.execute("PRAGMA user_version").fetchone()[0], 2)
        finally:
            raw.close()

class TestExpenseSearch(DbTestCase):
    def setUp(self) -> None:
        super().setUp()
        self.expense(5, C.WALLET_PRIMARY, sub="Item 2", date="2026-10-01")
        self.expense(7, C.WALLET_SECONDARY, sub="Item 1", date="2026-10-05")
        self.expense(3, C.WALLET_PRIMARY, sub="Item 2", date="2026-10-09")

    def search(self, limit=50, offset=0, **kw):
        return self.db.search_expenses(ExpenseFilter(**kw), limit, offset)

    def test_no_filter_returns_everything_with_total(self):
        rows, count, total = self.search()
        self.assertEqual((len(rows), count, total), (3, 3, 1500))

    def test_pagination_covers_all_rows_without_overlap(self):
        page1, count, _ = self.search(limit=2, offset=0)
        page2, _, _ = self.search(limit=2, offset=2)
        self.assertEqual((len(page1), len(page2), count), (2, 1, 3))
        self.assertEqual(len({r["id"] for r in page1 + page2}), 3)

    def test_text_search_ignores_case_and_accents(self):
        cat_id, sub_id = self.sub["Item 1"]
        self.db.add_expense(D2, cat_id, sub_id, C.WALLET_PRIMARY, amount=4, comment="sample note με φίλους")
        for q in ("sample", "SAMPLE", "note sample"):
            with self.subTest(q=q):
                self.assertEqual(self.search(text=q)[1], 1)

    def test_text_matches_subcategory_and_category_names(self):
        self.assertEqual(self.search(text="Item 2")[1], 2)
        self.assertEqual(self.search(text="Category A")[1], 3)

    def test_like_wildcards_are_treated_literally(self):
        self.assertEqual(self.search(text="%")[1], 0)
        self.assertEqual(self.search(text="_")[1], 0)

    def test_filter_by_method_category_and_dates(self):
        self.assertEqual(self.search(payment_method=C.WALLET_PRIMARY)[1], 2)
        self.assertEqual(self.search(category_id=self.sub["Item 1"][0])[1], 3)
        rows, count, total = self.search(date_from="2026-10-05", date_to="2026-10-09")
        self.assertEqual((count, total), (2, 1000))

    def test_filters_are_combined_with_and(self):
        self.assertEqual(self.search(text="Item 2", payment_method=C.WALLET_SECONDARY)[1], 0)
        self.assertEqual(self.search(text="Item 1", date_from="2026-10-05")[1], 1)

    def test_amount_range_is_inclusive_on_both_ends(self):             # amounts: 5,00 · 7,00 · 3,00 €
        self.assertEqual(self.search(amount_from=500)[1:], (2, 1200))
        self.assertEqual(self.search(amount_to=500)[1:], (2, 800))
        self.assertEqual(self.search(amount_from=300, amount_to=500)[1:], (2, 800))
        self.assertEqual(self.search(amount_from=400, amount_to=600)[1:], (1, 500))
        self.assertEqual(self.search(amount_from=701)[1], 0)

    def test_amount_zero_is_a_real_bound(self):
        self.assertEqual(self.search(amount_from=0)[1], 3)
        self.assertEqual(self.search(amount_to=0)[1], 0)

    def test_expense_amount_filter_uses_the_total_including_additionals(self):
        self.expense(4, C.WALLET_SECONDARY, sub="Item 3", additional=6)
        rows, count, total = self.search(amount_from=1000)
        self.assertEqual((count, total, rows[0]["amount"], rows[0]["additional_amount"]), (1, 1000, 400, 600))
        self.assertEqual(self.search(amount_to=999)[1], 3)

    def test_amount_range_combines_with_other_filters(self):
        self.assertEqual(self.search(amount_from=400, payment_method=C.WALLET_PRIMARY)[1], 1)
        self.assertEqual(self.search(amount_from=400, text="Item 2", date_from="2026-10-09")[1], 0)

    def test_amount_alone_makes_the_filter_active(self):
        self.assertFalse(ExpenseFilter().is_active())
        self.assertTrue(ExpenseFilter(amount_from=0).is_active())
        self.assertTrue(ExpenseFilter(amount_to=0).is_active())

class TestIncomeSearch(DbTestCase):
    def setUp(self) -> None:
        super().setUp()
        ids = {r["name"]: r["id"] for r in self.db.get_sources()}
        self.source_a, self.source_b = ids["Source A"], ids["Source B"]
        self.db.add_income("2026-10-01", self.source_a, 50, C.WALLET_PRIMARY)
        self.db.add_income("2026-10-05", self.source_b, 20, C.WALLET_SECONDARY)
        self.db.add_income("2026-10-09", self.source_b, 10, C.WALLET_EXTRA)

    def search(self, limit=50, offset=0, **kw):
        return self.db.search_income(IncomeFilter(**kw), limit, offset)

    def test_no_filter_returns_everything_with_total(self):
        rows, count, total = self.search()
        self.assertEqual((len(rows), count, total), (3, 3, 8000))

    def test_pagination(self):
        page1, count, _ = self.search(limit=2, offset=0)
        page2, _, _ = self.search(limit=2, offset=2)
        self.assertEqual((len(page1), len(page2), count), (2, 1, 3))

    def test_text_search_matches_source_ignoring_case_and_accents(self):
        self.assertEqual(self.search(text="Source B")[1], 2)
        self.assertEqual(self.search(text="SOURCE A")[1], 1)
        self.assertEqual(self.search(text="%")[1], 0)

    def test_filter_by_source_type_and_dates(self):
        self.assertEqual(self.search(source_id=self.source_b)[1], 2)
        self.assertEqual(self.search(money_type=C.WALLET_PRIMARY)[1], 1)
        _, count, total = self.search(date_from="2026-10-05", date_to="2026-10-09")
        self.assertEqual((count, total), (2, 3000))

    def test_filters_are_combined_with_and(self):
        self.assertEqual(self.search(source_id=self.source_b, money_type=C.WALLET_PRIMARY)[1], 0)

    def test_amount_range_is_inclusive(self):                          # amounts: 50 · 20 · 10 €
        self.assertEqual(self.search(amount_from=2000)[1:], (2, 7000))
        self.assertEqual(self.search(amount_to=2000)[1:], (2, 3000))
        self.assertEqual(self.search(amount_from=1500, amount_to=2500)[1:], (1, 2000))
        self.assertEqual(self.search(amount_from=2000, source_id=self.source_b)[1], 1)
        self.assertTrue(IncomeFilter(amount_to=0).is_active())

# ======================================================================
#  Additional wallet allocation
# ======================================================================
class TestAdditionalWalletAllocation(DbTestCase):
    def test_income_loads_the_configured_wallet_balance(self):
        self.income(30, C.WALLET_INCOME_ONLY)
        self.assertBalances(income_only=30)

    def test_additional_field_reduces_balance_and_other_method_pays_the_rest(self):
        self.income(30, C.WALLET_EXTRA)
        self.expense(10, C.WALLET_SECONDARY, sub="Item 3", additional=5)
        self.assertBalances(secondary=-10, account_c=25)

    def test_additional_is_not_an_expense_payment_method(self):
        with self.assertRaises(ValueError):
            self.expense(5, C.WALLET_INCOME_ONLY, sub="Item 3")

    def test_additional_label_in_history(self):
        self.income(10, C.WALLET_INCOME_ONLY)
        row = next(r for r in self.db.get_full_history() if r["type"] == "income")
        self.assertEqual(row["wallet"], "Account E")


if __name__ == "__main__":
    unittest.main(verbosity=2)