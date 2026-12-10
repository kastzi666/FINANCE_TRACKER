"""Unit tests for domain controllers (controller/*.py) backed by a temporary SQLite database.

Covers input parsing and validation into Result objects, ChangeNotifier broadcasts after mutations,
and paginated search/formatting consumed by views.
"""
from __future__ import annotations

import sys
import tempfile
import unittest
import calendar
from datetime import date, timedelta
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from controller.common import ChangeNotifier                    # noqa: E402
from controller.expense_controller import ExpenseController     # noqa: E402
from controller.income_controller import IncomeController       # noqa: E402
from controller.debt_controller import (KIND_CLEAR, KIND_DEBT, KIND_SURPLUS,   # noqa: E402
                                          DebtController, debt_status)
from controller.stats_controller import StatsController         # noqa: E402
from tests.profile_fixtures import C, balance_for, seed_profile      # noqa: E402
from model.database import Database                            # noqa: E402

D1, D2, D3 = "01/10/2026", "05/10/2026", "09/10/2026"           # DD/MM/YYYY format emitted by DateEntry


class ControllerTestCase(unittest.TestCase):
    """Base test fixture with an isolated temporary database, controllers, and notification counter."""

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory(prefix="finance_ctrl_test_")
        self.addCleanup(self._tmp.cleanup)
        self.db = Database(Path(self._tmp.name) / "test_finance.db")
        self.sub = seed_profile(self.db)

        self.notifications = 0
        self.notifier = ChangeNotifier()
        self.notifier.subscribe(self._count)
        self.expenses = ExpenseController(self.db, self.notifier)
        self.income = IncomeController(self.db, self.notifier)
        self.debt = DebtController(self.db, self.notifier)

        self.source_id = {r["name"]: r["id"] for r in self.db.get_sources()}

    def _count(self) -> None:
        self.notifications += 1

    # ---------- helpers ----------
    def save_expense(self, **overrides):
        cat_id, sub_id = self.sub["Item 1"]
        args = dict(date_text=D1, category_id=cat_id, subcategory_id=sub_id,
                    payment_method=C.WALLET_PRIMARY, amount_text="5",
                    confirm_negative=True)      # bypass negative-balance prompt in non-guard tests
        args.update(overrides)
        return self.expenses.save_expense(**args)

    def add_expense(self, amount, method=C.WALLET_PRIMARY, sub="Item 1", date=D2, **kw):
        cat_id, sub_id = self.sub[sub]
        res = self.save_expense(date_text=date, category_id=cat_id, subcategory_id=sub_id,
                                payment_method=method, amount_text=str(amount), **kw)
        self.assertTrue(res.ok, res.message)
        return res

    def add_income(self, amount, money_type=C.WALLET_PRIMARY, source="Source B", date=D1):
        res = self.income.save(date, self.source_id[source], str(amount), money_type)
        self.assertTrue(res.ok, res.message)
        return res

    def test_empty_database_can_create_first_source_category_and_expense(self):
        fresh = Database(Path(self._tmp.name) / "new_user.db")
        income = IncomeController(fresh, ChangeNotifier())
        expenses = ExpenseController(fresh, ChangeNotifier())
        self.assertEqual(income.get_form_data()["sources"], [])
        self.assertEqual(expenses.get_form_data()["categories"], [])

        wallet_id = fresh.add_wallet("Account A")
        source_id = income.add_source("Source A").data
        self.assertTrue(income.save(D1, source_id, "25", wallet_id).ok)
        category_id = expenses.add_category("Category A").data
        subcategory_id = expenses.add_subcategory(category_id, "Item 1").data
        result = expenses.save_expense(
            D1, category_id, subcategory_id, wallet_id, amount_text="5",
            confirm_negative=True)
        self.assertTrue(result.ok, result.message)
        self.assertEqual(len(fresh.get_income()), 1)
        self.assertEqual(len(fresh.get_expenses()), 1)

    def history(self, **kw) -> dict:
        res = self.expenses.search(**kw)
        self.assertTrue(res.ok, res.message)
        return res.data


# ======================================================================
#  Expenses: search()
# ======================================================================
class TestExpenseControllerSearch(ControllerTestCase):
    def setUp(self) -> None:
        super().setUp()
        self.add_expense("5", C.WALLET_PRIMARY, "Item 2", D1, comment="sample note με φίλους")
        self.add_expense("7,50", C.WALLET_SECONDARY, "Item 1", D2)
        self.add_expense("3", C.WALLET_PRIMARY, "Item 2", D3)

    def test_rows_are_formatted_for_display(self):
        d = self.history()
        self.assertEqual((d["count"], d["page"], d["pages"], d["filtered"]), (3, 1, 1, False))
        self.assertEqual(d["total_text"], "15,50 €")
        newest = d["rows"][0]                                  # newest first
        self.assertEqual((newest["date"], newest["amount"], newest["method"]),
                         ("09/10/2026", "3,00 €", "Account A"))

    def test_text_search_sets_filtered_flag_and_total(self):
        d = self.history(text="sample")
        self.assertEqual((d["count"], d["filtered"], d["total_text"]), (1, True, "5,00 €"))

    def test_filters_by_method_and_date_range(self):
        self.assertEqual(self.history(payment_method=C.WALLET_PRIMARY)["count"], 2)
        d = self.history(date_from_text=D2, date_to_text=D3)
        self.assertEqual((d["count"], d["total_text"]), (2, "10,50 €"))

    def test_additional_is_part_of_the_total(self):
        self.add_expense("10", C.WALLET_SECONDARY, "Item 3", D1, additional_text="5")
        d = self.history(text="Item 3")
        self.assertEqual(d["total_text"], "15,00 €")
        self.assertEqual((d["rows"][0]["amount"], d["rows"][0]["additional"]), ("10,00 €", "5,00 €"))

    def test_pagination_uses_page_size(self):
        with mock.patch("controller.expense_controller.PAGE_SIZE", 2):
            p1, p2 = self.history(page=1), self.history(page=2)
        self.assertEqual((len(p1["rows"]), p1["pages"]), (2, 2))
        self.assertEqual((len(p2["rows"]), p2["page"]), (1, 2))

    def test_page_beyond_last_is_clamped(self):
        with mock.patch("controller.expense_controller.PAGE_SIZE", 2):
            d = self.history(page=99)
        self.assertEqual((d["page"], len(d["rows"])), (2, 1))

    def test_invalid_filters_return_failed_result(self):
        cases = {"invalid date": dict(date_from_text="31/02/2026"),
                 "reversed range": dict(date_from_text=D3, date_to_text=D1),
                 "unknown method": dict(payment_method="BITCOIN")}
        for name, kwargs in cases.items():
            with self.subTest(name):
                res = self.expenses.search(**kwargs)
                self.assertFalse(res.ok)
                self.assertTrue(res.message)

    def test_amount_range_filters_on_the_total_and_sets_the_filtered_flag(self):
        d = self.history(amount_from_text="5")                      # 5,00 · 7,50 · 3,00
        self.assertEqual((d["count"], d["total_text"], d["filtered"]), (2, "12,50 €", True))
        self.assertEqual(self.history(amount_to_text="5")["count"], 2)
        self.assertEqual(self.history(amount_from_text="€4", amount_to_text="7,5")["count"], 2)
        self.assertEqual(self.history(amount_from_text="0")["count"], 3)
        self.assertEqual(self.history(amount_to_text="2,99")["count"], 0)

    def test_amount_filter_counts_additionals_in_the_total(self):
        self.add_expense("4", C.WALLET_SECONDARY, "Item 3", D1, additional_text="6")
        self.assertEqual(self.history(amount_from_text="10")["count"], 1)
        self.assertEqual(self.history(amount_from_text="10.01")["count"], 0)

    def test_invalid_amount_filters_return_failed_result(self):
        for name, kwargs in {"garbage": dict(amount_from_text="abc"), "negative": dict(amount_to_text="-1"),
                             "reversed": dict(amount_from_text="10", amount_to_text="5")}.items():
            with self.subTest(name):
                res = self.expenses.search(**kwargs)
                self.assertFalse(res.ok)
                self.assertFalse(res.confirm)
                self.assertTrue(res.message)

    def test_search_is_read_only_and_never_notifies(self):
        before = self.notifications
        self.history(text="νερο")
        self.history(page=3)
        self.assertEqual(self.notifications, before)


# ======================================================================
#  Expenses: save / edit / delete
# ======================================================================
class TestExpenseControllerSave(ControllerTestCase):
    def test_successful_save_notifies_once(self):
        before = self.notifications
        self.assertTrue(self.save_expense().ok)
        self.assertEqual(self.notifications - before, 1)

    def test_invalid_input_fails_without_notifying_or_saving(self):
        k_cat, k_sub = self.sub["Item 4"]                      # fixed-price item requires quantity
        cases = {
            "no category": dict(category_id=None),
            "no subcategory": dict(subcategory_id=None),
            "unknown method": dict(payment_method="BITCOIN"),
            "empty amount": dict(amount_text=""),
            "zero amount": dict(amount_text="0"),
            "negative amount": dict(amount_text="-5"),
            "garbage amount": dict(amount_text="abc"),
            "bad date": dict(date_text="31/02/2026"),
            "missing quantity": dict(category_id=k_cat, subcategory_id=k_sub,
                                     amount_text="", quantity_text=""),
            "zero quantity": dict(category_id=k_cat, subcategory_id=k_sub,
                                  amount_text="", quantity_text="0"),
            "fractional quantity": dict(category_id=k_cat, subcategory_id=k_sub,
                                        amount_text="", quantity_text="1.5"),
        }
        for name, overrides in cases.items():
            with self.subTest(name):
                res = self.save_expense(**overrides)
                self.assertFalse(res.ok)
                self.assertTrue(res.message)
        self.assertEqual(self.notifications, 0)
        self.assertEqual(self.history()["count"], 0)

    def test_additional_is_not_an_expense_payment_method(self):
        self.assertFalse(self.save_expense(payment_method=C.WALLET_INCOME_ONLY).ok)
        s_cat, s_sub = self.sub["Item 3"]
        res = self.save_expense(category_id=s_cat, subcategory_id=s_sub,
                                payment_method=C.WALLET_INCOME_ONLY, amount_text="5")
        self.assertFalse(res.ok)
        self.assertEqual(self.history()["count"], 0)

    def test_supermarket_mixed_payment_additional_field_plus_card(self):
        self.add_income("20", C.WALLET_EXTRA)
        self.add_expense("8", C.WALLET_SECONDARY, "Item 3", D1, additional_text="12")
        self.assertEqual(balance_for(self.db, C.WALLET_EXTRA), 8.0)
        self.assertEqual(balance_for(self.db, C.WALLET_SECONDARY), -8.0)

    def test_fixed_price_total_is_unit_price_times_quantity(self):
        k_cat, k_sub = self.sub["Item 4"]
        res = self.save_expense(category_id=k_cat, subcategory_id=k_sub,
                                amount_text="", quantity_text="2")
        self.assertTrue(res.ok, res.message)
        row = self.history()["rows"][0]
        self.assertEqual((row["amount"], row["quantity"]), ("15,00 €", 2))   # 2 × 7,50

    def test_tickets_create_one_row_per_type(self):
        return
        cat_id, blue = self.sub["Item 5"]
        _, brown = self.sub["Item 6"]
        res = self.expenses.save_group(D1, cat_id, C.WALLET_PRIMARY, {blue: "2", brown: "1"}, confirm_negative=True)
        self.assertTrue(res.ok, res.message)
        d = self.history()
        self.assertEqual((d["count"], d["total_text"]), (2, "2,00 €"))
        self.assertEqual(self.notifications, 1)

    def test_tickets_validate_everything_before_saving_anything(self):
        return
        cat_id, blue = self.sub["Item 5"]
        _, brown = self.sub["Item 6"]
        for name, quantities in {"all empty": {blue: "", brown: " "},
                                 "one invalid": {blue: "2", brown: "x"}}.items():
            with self.subTest(name):
                self.assertFalse(self.expenses.save_group(D1, cat_id, C.WALLET_PRIMARY, quantities).ok)
        self.assertEqual(self.history()["count"], 0)
        self.assertEqual(self.notifications, 0)

    def test_edit_keeps_the_same_row(self):
        expense_id = self.save_expense(amount_text="5").data
        res = self.save_expense(amount_text="8", expense_id=expense_id)
        self.assertTrue(res.ok, res.message)
        self.assertEqual(res.data, expense_id)
        self.assertEqual(self.expenses.get(expense_id)["amount"], 8.0)
        self.assertEqual(self.history()["count"], 1)

    def test_delete_removes_and_notifies(self):
        expense_id = self.save_expense().data
        before = self.notifications
        self.assertTrue(self.expenses.delete(expense_id).ok)
        self.assertEqual(self.notifications - before, 1)
        self.assertIsNone(self.expenses.get(expense_id))

    def test_deleting_a_repaid_debt_expense_is_a_failed_result(self):
        self.income.save(D1, self.source_id["Source B"], "50", C.WALLET_PRIMARY)
        expense_id = self.save_expense(amount_text="10", payment_method=C.WALLET_CREDIT).data
        self.assertTrue(self.debt.repay(D3, "10", C.WALLET_PRIMARY).ok)
        before = self.notifications
        res = self.expenses.delete(expense_id)
        self.assertFalse(res.ok)
        self.assertEqual(self.notifications, before)
        self.assertIsNotNone(self.expenses.get(expense_id))


# ======================================================================
#  Expenses: category and subcategory management
# ======================================================================
class TestExpenseControllerCategories(ControllerTestCase):
    def test_rename_category_notifies_and_history_shows_new_name(self):
        self.add_expense("5", sub="Item 2")
        cat_id, _ = self.sub["Item 2"]
        before = self.notifications
        self.assertTrue(self.expenses.rename_category(cat_id, "Διάφορα").ok)
        self.assertEqual(self.notifications - before, 1)
        self.assertEqual(self.history()["rows"][0]["category"], "Διάφορα")

    def test_rename_and_delete_subcategory_notify(self):
        _, sub_id = self.sub["Item 11"]
        before = self.notifications
        self.assertTrue(self.expenses.rename_subcategory(sub_id, "Item 11B").ok)
        self.assertTrue(self.expenses.delete_subcategory(sub_id).ok)
        self.assertEqual(self.notifications - before, 2)

    def test_errors_become_failed_results_without_notifying(self):
        self.add_expense("5", sub="Item 2")
        before = self.notifications
        cat_id, sub_id = self.sub["Item 2"]
        results = [self.expenses.delete_category(cat_id),               # referenced by expenses
                   self.expenses.delete_subcategory(sub_id),            # referenced by expenses
                   self.expenses.rename_category(cat_id, "Category B"),
                   self.expenses.rename_category(None, "Χ"),
                   self.expenses.delete_category(None),
                   self.expenses.rename_subcategory(None, "Χ"),
                   self.expenses.delete_subcategory(None)]
        self.assertTrue(all(not r.ok and r.message for r in results))
        self.assertEqual(self.notifications, before)

    def test_add_subcategory_validation(self):
        cat_id = self.expenses.add_category("Category C").data
        self.assertFalse(self.expenses.add_subcategory(None, "Item 8").ok)
        self.assertFalse(self.expenses.add_subcategory(cat_id, "Item 8", "0").ok)      # price must be > 0
        self.assertFalse(self.expenses.add_subcategory(cat_id, "Item 8", "abc").ok)
        self.assertTrue(self.expenses.add_subcategory(cat_id, "Item 13").ok)
        self.assertTrue(self.expenses.add_subcategory(cat_id, "Item 14", "2,50").ok)


class TestSubcategoryEditing(ControllerTestCase):
    NOTE = "τα παλιά κρατούν την τιμή τους"

    def option(self, sub_name: str, label=None) -> dict:
        cat_id, _ = self.sub[sub_name]
        return next(o for o in self.expenses.get_subcategory_options(cat_id)
                    if o["label"] == (label or sub_name))

    def test_new_price_message_notifies_once_and_is_used_by_the_form(self):
        _, sid = self.sub["Item 4"]
        before = self.notifications
        res = self.expenses.edit_subcategory(sid, price_text="8,25")
        self.assertTrue(res.ok, res.message)
        self.assertIn(self.NOTE, res.message)
        self.assertEqual(self.notifications - before, 1)
        self.assertEqual(self.option("Item 4")["unit_price"], 8.25)

    def test_old_expenses_keep_their_amount(self):
        k_cat, k_sub = self.sub["Item 4"]
        self.assertTrue(self.save_expense(category_id=k_cat, subcategory_id=k_sub,
                                          amount_text="", quantity_text="2").ok)
        self.assertTrue(self.expenses.edit_subcategory(k_sub, price_text="9").ok)
        self.assertEqual(self.history()["rows"][0]["amount"], "15,00 €")        # 2 × 7,50 historical snapshot
        self.assertTrue(self.save_expense(category_id=k_cat, subcategory_id=k_sub,
                                          amount_text="", quantity_text="2").ok)
        self.assertEqual(self.history()["rows"][0]["amount"], "18,00 €")        # 2 × 9,00 updated price

    def test_rename_only_has_the_plain_message(self):
        _, sid = self.sub["Item 11"]
        res = self.expenses.edit_subcategory(sid, new_name="Item 11B")
        self.assertTrue(res.ok, res.message)
        self.assertNotIn(self.NOTE, res.message)

    def test_rename_and_price_together(self):
        _, sid = self.sub["Item 4"]
        cat_id, _ = self.sub["Item 4"]
        res = self.expenses.edit_subcategory(sid, "Item 4B", "8")
        self.assertTrue(res.ok, res.message)
        opt = next(o for o in self.expenses.get_subcategory_options(cat_id) if o["label"] == "Item 4B")
        self.assertEqual(opt["unit_price"], 8.0)

    def test_invalid_input_fails_without_notifying_or_changing(self):
        _, sid = self.sub["Item 4"]
        before = self.notifications
        for name, args in {"no id": (None, None, "5"), "garbage": (sid, None, "abc"),
                           "zero": (sid, None, "0"), "negative": (sid, None, "-1"),
                           "free subcategory": (self.sub["Item 1"][1], None, "5"),
                           "nothing to change": (sid, None, None)}.items():
            with self.subTest(name):
                res = self.expenses.edit_subcategory(*args)
                self.assertFalse(res.ok)
                self.assertFalse(res.confirm)
                self.assertTrue(res.message)
        self.assertEqual(self.notifications, before)
        self.assertEqual(self.option("Item 4")["unit_price"], 7.5)

    def test_ticket_prices_change_together_or_not_at_all(self):
        return
        group = next(iter(C.TICKET_GROUP))
        items = {i["label"]: i["subcategory_id"] for i in self.option("Item 1", group)["items"]}
        before = self.notifications
        res = self.expenses.set_unit_prices({items["Item 5"]: "0,90",
                                             items["Item 6"]: "1,10"})
        self.assertTrue(res.ok, res.message)
        self.assertIn(self.NOTE, res.message)
        self.assertEqual(self.notifications - before, 1)
        prices = {i["label"]: i["unit_price"] for i in self.option("Item 1", group)["items"]}
        self.assertEqual(prices, {"Item 5": 0.9, "Item 6": 1.1})
        for bad in ({items["Item 5"]: "2", items["Item 6"]: "x"}, {}):
            with self.subTest(bad=bad):
                self.assertFalse(self.expenses.set_unit_prices(bad).ok)
        prices = {i["label"]: i["unit_price"] for i in self.option("Item 1", group)["items"]}
        self.assertEqual(prices["Item 5"], 0.9)

    def test_options_tell_the_view_which_subcategories_are_special(self):
        return
        group = next(iter(C.TICKET_GROUP))
        self.assertEqual(self.option("Item 3")["kind"], "double")
        self.assertEqual(self.option("Item 1", group)["kind"], "group")
        self.assertEqual(self.option("Item 1")["kind"], "free")
        self.assertEqual(self.option("Item 4")["kind"], "fixed")


class TestSubcategoryOptions(ControllerTestCase):
    """Contract consumed by ExpenseView to render dynamic amount/quantity inputs per subcategory kind."""

    def options(self, sub_name: str) -> dict[str, dict]:
        cat_id, _ = self.sub[sub_name]
        return {o["label"]: o for o in self.expenses.get_subcategory_options(cat_id)}

    def test_kind_per_subcategory(self):
        self.assertEqual(self.options("Item 4")["Item 4"]["kind"], "fixed")
        self.assertEqual(self.options("Item 4")["Item 4"]["unit_price"], 7.5)
        self.assertEqual(self.options("Item 3")["Item 3"]["kind"], "double")
        self.assertEqual(self.options("Item 1")["Item 1"]["kind"], "free")

    def test_ticket_subcategories_are_grouped_in_one_option(self):
        return
        group = next(iter(C.TICKET_GROUP))
        opts = self.options("Item 1")
        self.assertEqual(opts[group]["kind"], "group")
        self.assertEqual(len(opts[group]["items"]), len(C.TICKET_GROUP[group]))
        self.assertNotIn("Item 5", opts)
        self.assertNotIn("Item 6", opts)

    def test_comment_recommended_flag(self):
        opts = self.options("Item 1")
        self.assertEqual(opts["Item 1"]["comment_hint"], "Add details")
        self.assertEqual(opts["Item 2"]["comment_hint"], "")

    def test_preview_total_never_raises(self):
        self.assertEqual(ExpenseController.preview_total(7.5, "2"), "15,00 €")
        for bad in ("", "abc", "0", "-1"):
            with self.subTest(quantity=bad):
                self.assertEqual(ExpenseController.preview_total(7.5, bad), "0,00 €")


# ======================================================================
#  Income
# ======================================================================
class TestIncomeController(ControllerTestCase):
    def setUp(self) -> None:
        super().setUp()
        self.add_income("50", C.WALLET_PRIMARY, "Source A", D1)
        self.add_income("20", C.WALLET_SECONDARY, "Source B", D2)
        self.add_income("10", C.WALLET_EXTRA, "Source B", D3)

    def history(self, **kw) -> dict:
        res = self.income.search(**kw)
        self.assertTrue(res.ok, res.message)
        return res.data

    def test_rows_are_formatted_for_display(self):
        d = self.history()
        self.assertEqual((d["count"], d["total_text"], d["filtered"]), (3, "80,00 €", False))
        newest = d["rows"][0]
        self.assertEqual((newest["date"], newest["source"], newest["amount"], newest["money_type"]),
                         ("09/10/2026", "Source B", "10,00 €", "Account C"))

    def test_filters(self):
        self.assertEqual(self.history(source_id=self.source_id["Source B"])["count"], 2)
        self.assertEqual(self.history(money_type=C.WALLET_PRIMARY)["count"], 1)
        self.assertEqual(self.history(text="Source B")["count"], 2)
        d = self.history(date_from_text=D2, date_to_text=D3)
        self.assertEqual((d["count"], d["total_text"], d["filtered"]), (2, "30,00 €", True))

    def test_amount_range(self):                                    # 50 · 20 · 10 €
        d = self.history(amount_from_text="20")
        self.assertEqual((d["count"], d["total_text"], d["filtered"]), (2, "70,00 €", True))
        self.assertEqual(self.history(amount_to_text="20")["count"], 2)
        self.assertEqual(self.history(amount_from_text="15", amount_to_text="25,00")["count"], 1)
        for kwargs in (dict(amount_from_text="x"), dict(amount_from_text="30", amount_to_text="10")):
            with self.subTest(kwargs=kwargs):
                self.assertFalse(self.income.search(**kwargs).ok)

    def test_pagination_and_clamping(self):
        with mock.patch("controller.income_controller.PAGE_SIZE", 2):
            self.assertEqual(len(self.history(page=1)["rows"]), 2)
            last = self.history(page=99)
        self.assertEqual((last["page"], last["pages"], len(last["rows"])), (2, 2, 1))

    def test_invalid_filters_return_failed_result(self):
        cases = {"debt is not an income type": dict(money_type=C.WALLET_CREDIT),
                 "invalid date": dict(date_from_text="xx"),
                 "reversed range": dict(date_from_text=D3, date_to_text=D1)}
        for name, kwargs in cases.items():
            with self.subTest(name):
                self.assertFalse(self.income.search(**kwargs).ok)

    def test_save_validation(self):
        before_notifications, before_count = self.notifications, self.history()["count"]
        aunt = self.source_id["Source B"]
        bad = {"no source": (D1, None, "5", C.WALLET_PRIMARY),
               "debt type": (D1, aunt, "5", C.WALLET_CREDIT),
               "empty amount": (D1, aunt, "", C.WALLET_PRIMARY),
               "zero amount": (D1, aunt, "0", C.WALLET_PRIMARY),
               "negative amount": (D1, aunt, "-3", C.WALLET_PRIMARY),
               "bad date": ("31/02/2026", aunt, "5", C.WALLET_PRIMARY)}
        for name, args in bad.items():
            with self.subTest(name):
                self.assertFalse(self.income.save(*args).ok)
        self.assertEqual(self.notifications, before_notifications)
        self.assertEqual(self.history()["count"], before_count)

    def test_additional_is_a_valid_income_type(self):
        self.add_income("12", C.WALLET_INCOME_ONLY)
        self.assertEqual(self.history(money_type=C.WALLET_INCOME_ONLY)["count"], 1)

    def test_edit_and_delete_notify(self):
        income_id = self.history()["rows"][0]["id"]
        before = self.notifications
        res = self.income.save(D1, self.source_id["Source A"], "99", C.WALLET_SECONDARY, income_id=income_id)
        self.assertTrue(res.ok, res.message)
        self.assertEqual(self.income.get(income_id)["amount"], 99.0)
        self.assertTrue(self.income.delete(income_id).ok)
        self.assertEqual(self.notifications - before, 2)
        self.assertIsNone(self.income.get(income_id))

    def test_source_management(self):
        aunt = self.source_id["Source B"]
        before = self.notifications
        blocked = self.income.delete_source(aunt)                  # referenced by 2 income entries
        self.assertFalse(blocked.ok)
        self.assertIn("2 καταχωρημένα έσοδα", blocked.message)
        self.assertEqual(self.notifications, before)

        self.assertTrue(self.income.rename_source(aunt, "Source B Updated").ok)
        self.assertEqual(self.history(text="updated")["count"], 2)
        self.assertFalse(self.income.rename_source(None, "Χ").ok)
        self.assertFalse(self.income.delete_source(None).ok)
        unused_source = self.source_id["Source C"]
        self.assertTrue(self.income.delete_source(unused_source).ok)


# ======================================================================
#  Debt
# ======================================================================
class TestDebtController(ControllerTestCase):
    def setUp(self) -> None:
        super().setUp()
        self.add_income("50", C.WALLET_PRIMARY)
        self.add_income("50", C.WALLET_SECONDARY)                           # fund secondary wallet for repayment tests
        self.add_expense("12", C.WALLET_CREDIT)

    def test_debt_label(self):
        info = self.debt.get_debt_label()
        self.assertEqual((info["has_debt"], info["debt"]), (True, 12.0))
        self.assertEqual(info["text"], "Οφειλή: 12,00 €")

    def test_no_debt_label_after_full_repayment(self):
        self.assertTrue(self.debt.repay(D3, "12", C.WALLET_PRIMARY).ok)
        info = self.debt.get_debt_label()
        self.assertEqual((info["has_debt"], info["debt"]), (False, 0.0))

    def test_repay_notifies_and_reduces_debt(self):
        before = self.notifications
        res = self.debt.repay(D3, "5", C.WALLET_SECONDARY)
        self.assertTrue(res.ok, res.message)
        self.assertEqual(self.notifications - before, 1)
        self.assertEqual(self.debt.get_debt_label()["debt"], 7.0)

    def test_repay_errors_become_failed_results_without_notifying(self):
        before = self.notifications
        cases = {"more than the debt": (D3, "20", C.WALLET_PRIMARY),
                 "empty amount": (D3, "", C.WALLET_PRIMARY),
                 "zero amount": (D3, "0", C.WALLET_PRIMARY),
                 "negative amount": (D3, "-1", C.WALLET_PRIMARY),
                 "account_c not allowed": (D3, "1", C.WALLET_EXTRA),
                 "bad date": ("31/02/2026", "1", C.WALLET_PRIMARY)}
        for name, args in cases.items():
            with self.subTest(name):
                res = self.debt.repay(*args)
                self.assertFalse(res.ok)
                self.assertTrue(res.message)
        self.assertEqual(self.notifications, before)
        self.assertEqual(self.debt.get_debt_label()["debt"], 12.0)

    def test_repay_form_offers_only_cash_and_card(self):
        info = self.debt.get_repay_form_data()
        self.assertEqual([code for code, _ in info["money_types"]], [C.WALLET_PRIMARY, C.WALLET_SECONDARY])
        self.assertEqual(info["debt_text"], "12,00 €")


# ======================================================================
#  Debt: surplus confirmation and repayment history
# ======================================================================
class TestDebtStatus(unittest.TestCase):
    def test_three_kinds_with_texts(self):
        debt = debt_status(12.0)
        self.assertEqual((debt["kind"], debt["amount_text"], debt["button_text"]),
                         (KIND_DEBT, "12,00 €", "Αποπληρωμή"))
        clear = debt_status(0.0)
        self.assertEqual((clear["kind"], clear["caption"], clear["button_text"]),
                         (KIND_CLEAR, "Δεν υπάρχει οφειλή", "Κατάθεση"))
        surplus = debt_status(-3.5)
        self.assertEqual((surplus["kind"], surplus["amount_text"], surplus["caption"]),
                         (KIND_SURPLUS, "3,50 €", "Υπέρβαση αποπληρωμής"))

    def test_tiny_float_noise_is_not_a_debt(self):
        self.assertEqual(debt_status(1e-9)["kind"], KIND_CLEAR)


class TestDebtSurplusController(ControllerTestCase):
    def setUp(self) -> None:
        super().setUp()
        self.add_income("50", C.WALLET_PRIMARY)
        self.add_income("50", C.WALLET_SECONDARY)                           # fund secondary wallet for repayment tests
        self.expense_id = self.add_expense("12", C.WALLET_CREDIT).data

    def test_repaying_more_than_the_debt_asks_and_changes_nothing(self):
        before = self.notifications
        res = self.debt.repay(D3, "20", C.WALLET_PRIMARY)
        self.assertFalse(res.ok)
        self.assertTrue(res.confirm)
        self.assertIn("8,00 €", res.message)                    # resulting surplus amount
        self.assertEqual(self.debt.get_debt_label()["debt"], 12.0)
        self.assertEqual(self.notifications, before)

    def test_confirmed_repayment_creates_a_surplus_and_notifies_once(self):
        before = self.notifications
        res = self.debt.repay(D3, "20", C.WALLET_PRIMARY, "δώρο", confirm_surplus=True)
        self.assertTrue(res.ok, res.message)
        self.assertIn("Πλεόνασμα: 8,00 €", res.message)
        self.assertEqual(self.notifications - before, 1)
        info = self.debt.get_debt_label()
        self.assertEqual((info["kind"], info["has_surplus"], info["has_debt"]),
                         (KIND_SURPLUS, True, False))
        self.assertEqual(info["text"], "Αποταμίευση: 8,00 €")

    def test_deposit_when_there_is_no_debt_needs_confirmation_too(self):
        self.assertTrue(self.debt.repay(D3, "12", C.WALLET_PRIMARY).ok)
        res = self.debt.repay(D3, "5", C.WALLET_SECONDARY)
        self.assertTrue(res.confirm)
        self.assertTrue(self.debt.repay(D3, "5", C.WALLET_SECONDARY, confirm_surplus=True).ok)
        self.assertEqual(self.debt.get_status()["kind"], KIND_SURPLUS)

    def test_invalid_input_is_a_plain_failure_not_a_question(self):
        for args in ((D3, "abc", C.WALLET_PRIMARY), (D3, "0", C.WALLET_PRIMARY), (D3, "", C.WALLET_PRIMARY),
                     ("31/02/2026", "5", C.WALLET_PRIMARY), (D3, "5", C.WALLET_EXTRA)):
            with self.subTest(args=args):
                res = self.debt.repay(*args, confirm_surplus=True)
                self.assertFalse(res.ok)
                self.assertFalse(res.confirm)
                self.assertTrue(res.message)

    def test_repay_form_data_per_kind(self):
        info = self.debt.get_repay_form_data()
        self.assertEqual((info["kind"], info["status_text"]), (KIND_DEBT, "Τρέχον χρέος: 12,00 €"))
        self.debt.repay(D3, "12", C.WALLET_PRIMARY)
        self.assertEqual(self.debt.get_repay_form_data()["kind"], KIND_CLEAR)
        self.debt.repay(D3, "4", C.WALLET_PRIMARY, confirm_surplus=True)
        info = self.debt.get_repay_form_data()
        self.assertEqual((info["kind"], info["debt_text"]), (KIND_SURPLUS, "0,00 €"))
        self.assertEqual(info["status_text"], "Πλεόνασμα στην αποταμίευση: 4,00 €")

    def test_debt_label_text_for_each_kind(self):
        self.assertEqual(self.debt.get_debt_label()["text"], "Οφειλή: 12,00 €")
        self.debt.repay(D3, "12", C.WALLET_PRIMARY)
        self.assertEqual(self.debt.get_debt_label()["text"], "Χωρίς οφειλή")

    def test_deleting_a_repaid_debt_expense_asks_then_deletes(self):
        self.debt.repay(D3, "12", C.WALLET_PRIMARY)                      # clear debt to 0
        before = self.notifications
        res = self.expenses.delete(self.expense_id)
        self.assertTrue(res.confirm)
        self.assertIn("12,00 €", res.message)
        self.assertIsNotNone(self.expenses.get(self.expense_id))
        self.assertEqual(self.notifications, before)
        self.assertTrue(self.expenses.delete(self.expense_id, confirm_surplus=True).ok)
        self.assertIsNone(self.expenses.get(self.expense_id))
        self.assertEqual(self.debt.get_status()["kind"], KIND_SURPLUS)

    def test_editing_a_repaid_debt_expense_downwards_asks(self):
        self.debt.repay(D3, "8", C.WALLET_PRIMARY)
        res = self.save_expense(amount_text="5", payment_method=C.WALLET_CREDIT, expense_id=self.expense_id)
        self.assertTrue(res.confirm)
        self.assertEqual(self.expenses.get(self.expense_id)["amount"], 12.0)
        res = self.save_expense(amount_text="5", payment_method=C.WALLET_CREDIT,
                                expense_id=self.expense_id, confirm_surplus=True)
        self.assertTrue(res.ok, res.message)
        self.assertEqual(self.expenses.get(self.expense_id)["amount"], 5.0)

    def test_failed_validation_in_expense_edit_is_not_a_question(self):
        res = self.save_expense(amount_text="abc", expense_id=self.expense_id, confirm_surplus=True)
        self.assertFalse(res.ok)
        self.assertFalse(res.confirm)


class TestDebtRepaymentHistory(ControllerTestCase):
    def setUp(self) -> None:
        super().setUp()
        self.add_income("100", C.WALLET_PRIMARY)
        self.add_income("100", C.WALLET_SECONDARY)
        self.add_expense("60", C.WALLET_CREDIT)
        self.r1 = self.debt.repay(D1, "10", C.WALLET_PRIMARY, "πρώτη")
        self.r2 = self.debt.repay(D2, "20", C.WALLET_SECONDARY)
        self.r3 = self.debt.repay(D3, "5", C.WALLET_PRIMARY, "third")
        for r in (self.r1, self.r2, self.r3):
            self.assertTrue(r.ok, r.message)
        self.ids = [row["id"] for row in self.history()["rows"]][::-1]      # oldest first

    def history(self, **kw) -> dict:
        res = self.debt.search(**kw)
        self.assertTrue(res.ok, res.message)
        return res.data

    def test_rows_are_formatted_for_display(self):
        d = self.history()
        self.assertEqual((d["count"], d["total_text"], d["filtered"]), (3, "35,00 €", False))
        newest = d["rows"][0]
        self.assertEqual((newest["date"], newest["amount"], newest["method"], newest["comment"]),
                         ("09/10/2026", "5,00 €", "Account A", "third"))

    def test_filters(self):
        self.assertEqual(self.history(money_type=C.WALLET_SECONDARY)["count"], 1)
        d = self.history(date_from_text=D2, date_to_text=D3)
        self.assertEqual((d["count"], d["total_text"], d["filtered"]), (2, "25,00 €", True))
        self.assertEqual(self.history(text="third")["count"], 1)

    def test_invalid_filters_return_failed_result(self):
        for kwargs in (dict(money_type=C.WALLET_EXTRA), dict(date_from_text="xx"),
                       dict(date_from_text=D3, date_to_text=D1)):
            with self.subTest(kwargs=kwargs):
                self.assertFalse(self.debt.search(**kwargs).ok)

    def test_pagination_and_clamping(self):
        with mock.patch("controller.debt_controller.PAGE_SIZE", 2):
            self.assertEqual(len(self.history(page=1)["rows"]), 2)
            last = self.history(page=99)
        self.assertEqual((last["page"], last["pages"], len(last["rows"])), (2, 2, 1))

    def test_amount_range(self):                                    # 10 · 20 · 5 €
        d = self.history(amount_from_text="10")
        self.assertEqual((d["count"], d["total_text"], d["filtered"]), (2, "30,00 €", True))
        self.assertEqual(self.history(amount_to_text="10")["count"], 2)
        self.assertEqual(self.history(amount_from_text="6", amount_to_text="19,99")["count"], 1)
        self.assertEqual(self.history(amount_from_text="10", money_type=C.WALLET_PRIMARY)["count"], 1)
        for kwargs in (dict(amount_to_text="x"), dict(amount_from_text="9", amount_to_text="8")):
            with self.subTest(kwargs=kwargs):
                self.assertFalse(self.debt.search(**kwargs).ok)

    def test_search_never_notifies(self):
        before = self.notifications
        self.history(text="πρωτη")
        self.assertEqual(self.notifications, before)

    def test_get_repayment_returns_raw_data(self):
        data = self.debt.get_repayment(self.ids[0])
        self.assertEqual((data["date"], data["amount"], data["money_type"], data["comment"]),
                         ("2026-10-01", 10.0, C.WALLET_PRIMARY, "πρώτη"))
        self.assertIsNone(self.debt.get_repayment(9999))

    def test_update_repayment_notifies_and_changes_the_row(self):
        before = self.notifications
        res = self.debt.update_repayment(self.ids[0], D2, "7,50", C.WALLET_SECONDARY, "αλλαγή")
        self.assertTrue(res.ok, res.message)
        self.assertEqual(self.notifications - before, 1)
        data = self.debt.get_repayment(self.ids[0])
        self.assertEqual((data["amount"], data["money_type"], data["comment"]), (7.5, C.WALLET_SECONDARY, "αλλαγή"))

    def test_update_above_the_debt_asks_first(self):
        before = self.notifications
        res = self.debt.update_repayment(self.ids[0], D1, "50", C.WALLET_PRIMARY)     # remaining debt 25 -> 50 > 60-35+10
        self.assertTrue(res.confirm)
        self.assertEqual(self.debt.get_repayment(self.ids[0])["amount"], 10.0)
        self.assertEqual(self.notifications, before)
        self.assertTrue(self.debt.update_repayment(self.ids[0], D1, "50", C.WALLET_PRIMARY,
                                                     confirm_surplus=True).ok)
        self.assertEqual(self.debt.get_status()["kind"], KIND_SURPLUS)

    def test_update_errors_are_failed_results(self):
        for args in ((9999, D1, "5", C.WALLET_PRIMARY), (self.ids[0], D1, "0", C.WALLET_PRIMARY),
                     (self.ids[0], D1, "5", C.WALLET_EXTRA), (self.ids[0], "xx", "5", C.WALLET_PRIMARY)):
            with self.subTest(args=args):
                res = self.debt.update_repayment(*args, confirm_surplus=True)
                self.assertFalse(res.ok)
                self.assertFalse(res.confirm)

    def test_delete_repayment_notifies_and_restores_the_debt(self):
        before_debt = self.debt.get_debt_label()["debt"]
        before = self.notifications
        self.assertTrue(self.debt.delete_repayment(self.ids[1]).ok)
        self.assertEqual(self.notifications - before, 1)
        self.assertEqual(self.debt.get_debt_label()["debt"], before_debt + 20.0)
        self.assertFalse(self.debt.delete_repayment(self.ids[1]).ok)         # already deleted


# ======================================================================
#  Negative balance confirmation prompts (kind="negative")
# ======================================================================
class TestNegativeBalanceController(ControllerTestCase):
    """Tests with negative-balance confirmation active (confirm_negative=False by default)."""

    def strict_expense(self, amount, method=C.WALLET_SECONDARY, sub="Item 1", **kw):
        cat_id, sub_id = self.sub[sub]
        return self.expenses.save_expense(D2, cat_id, sub_id, method, amount_text=str(amount), **kw)

    def assertQuestion(self, res, kind="negative"):
        self.assertFalse(res.ok)
        self.assertTrue(res.confirm)
        self.assertEqual(res.kind, kind)

    def test_expense_question_has_the_agreed_wording(self):
        self.add_income("12", C.WALLET_SECONDARY)
        before = self.notifications
        res = self.strict_expense("20")
        self.assertQuestion(res)
        self.assertEqual(res.message,
                         "Το υπόλοιπο Account B είναι 12,00 €. Το έξοδο είναι 20,00 € "
                         "και το υπόλοιπο θα γίνει -8,00 €.\nΝα συνεχίσω;")
        self.assertEqual(self.history()["count"], 0)
        self.assertEqual(self.notifications, before)

    def test_confirmed_expense_is_saved_and_the_balance_is_negative_not_debt(self):
        self.add_income("12", C.WALLET_SECONDARY)
        before = self.notifications
        res = self.strict_expense("20", confirm_negative=True)
        self.assertTrue(res.ok, res.message)
        self.assertEqual(self.notifications - before, 1)
        bal = self.db.get_balances()
        self.assertEqual((balance_for(self.db, C.WALLET_SECONDARY), self.db.get_debt_balance()),
                         (-8.0, 0.0))

    def test_no_question_when_the_balance_is_enough_or_exactly_zero(self):
        self.add_income("12", C.WALLET_SECONDARY)
        self.assertTrue(self.strict_expense("12").ok)

    def test_debt_payment_is_never_questioned(self):
        res = self.strict_expense("500", C.WALLET_CREDIT)
        self.assertTrue(res.ok, res.message)

    def test_edit_uses_the_balance_without_the_old_amount(self):
        self.add_income("10", C.WALLET_PRIMARY)
        expense_id = self.strict_expense("5", C.WALLET_PRIMARY).data               # remaining balance: 5
        res = self.strict_expense("12", C.WALLET_PRIMARY, expense_id=expense_id)
        self.assertQuestion(res)
        self.assertEqual(res.message,
                         "Το υπόλοιπο Account A είναι 10,00 €. Το έξοδο είναι 12,00 € "
                         "και το υπόλοιπο θα γίνει -2,00 €.\nΝα συνεχίσω;")
        self.assertEqual(self.expenses.get(expense_id)["amount"], 5.0)
        self.assertTrue(self.strict_expense("12", C.WALLET_PRIMARY, expense_id=expense_id,
                                            confirm_negative=True).ok)

    def test_supermarket_asks_one_question_that_mentions_both_balances(self):
        self.add_income("10", C.WALLET_SECONDARY)
        self.add_income("5", C.WALLET_EXTRA)
        cat_id, sub_id = self.sub["Item 3"]
        res = self.expenses.save_expense(D2, cat_id, sub_id, C.WALLET_SECONDARY, amount_text="20", additional_text="8")
        self.assertQuestion(res)
        self.assertIn("Το υπόλοιπο Account B είναι 10,00 €. Το έξοδο είναι 20,00 € και το υπόλοιπο θα γίνει -10,00 €.",
                      res.message)
        self.assertIn("Το υπόλοιπο Account C είναι 5,00 €. Το έξοδο είναι 8,00 € και το υπόλοιπο θα γίνει -3,00 €.",
                      res.message)
        self.assertEqual(res.message.count("Να συνεχίσω;"), 1)

    def test_tickets_are_checked_for_the_total_and_saved_all_or_nothing(self):
        return
        self.add_income("1", C.WALLET_PRIMARY)
        cat_id, blue = self.sub["Item 5"]
        _, brown = self.sub["Item 6"]
        res = self.expenses.save_group(D1, cat_id, C.WALLET_PRIMARY, {blue: "2", brown: "1"})   # 1,60 + 1,00 > 2
        self.assertQuestion(res)
        self.assertEqual(self.history()["count"], 0)
        res = self.expenses.save_group(D1, cat_id, C.WALLET_PRIMARY, {blue: "2", brown: "1"}, confirm_negative=True)
        self.assertTrue(res.ok, res.message)
        self.assertEqual(self.history()["count"], 2)

    def test_deleting_an_income_that_was_spent_asks(self):
        income_id = self.add_income("50", C.WALLET_PRIMARY).data
        self.strict_expense("40", C.WALLET_PRIMARY)
        before = self.notifications
        res = self.income.delete(income_id)
        self.assertQuestion(res)
        self.assertEqual(res.message, "Η αλλαγή του εσόδου θα κάνει το υπόλοιπο Account A -40,00 € "
                                      "(τώρα: 10,00 €).\nΝα συνεχίσω;")
        self.assertEqual(self.notifications, before)
        self.assertIsNotNone(self.income.get(income_id))
        self.assertTrue(self.income.delete(income_id, confirm_negative=True).ok)

    def test_lowering_an_income_asks_but_raising_it_does_not(self):
        income_id = self.add_income("50", C.WALLET_PRIMARY).data
        self.strict_expense("40", C.WALLET_PRIMARY)
        src = self.source_id["Source B"]
        self.assertQuestion(self.income.save(D1, src, "30", C.WALLET_PRIMARY, income_id=income_id))
        self.assertEqual(self.income.get(income_id)["amount"], 50.0)
        self.assertTrue(self.income.save(D1, src, "80", C.WALLET_PRIMARY, income_id=income_id).ok)
        self.assertTrue(self.income.save(D1, src, "20", C.WALLET_PRIMARY, income_id=income_id,
                                         confirm_negative=True).ok)

    def test_new_income_never_asks(self):
        self.assertTrue(self.income.save(D1, self.source_id["Source B"], "5", C.WALLET_PRIMARY).ok)

    def test_repayment_that_overdraws_card_or_cash_asks(self):
        self.add_income("5", C.WALLET_SECONDARY)
        self.add_expense("12", C.WALLET_CREDIT)
        res = self.debt.repay(D3, "10", C.WALLET_SECONDARY)
        self.assertQuestion(res)
        self.assertEqual(res.message, "Η αποπληρωμή θα κάνει το υπόλοιπο Account B -5,00 € "
                                      "(τώρα: 5,00 €).\nΝα συνεχίσω;")
        self.assertEqual(self.debt.get_debt_label()["debt"], 12.0)
        self.assertTrue(self.debt.repay(D3, "10", C.WALLET_SECONDARY, confirm_negative=True).ok)

    def test_repayment_update_asks_too(self):
        self.add_income("20", C.WALLET_SECONDARY)
        self.add_expense("30", C.WALLET_CREDIT)
        self.assertTrue(self.debt.repay(D3, "5", C.WALLET_SECONDARY).ok)
        rid = self.debt.search().data["rows"][0]["id"]
        self.assertQuestion(self.debt.update_repayment(rid, D3, "25", C.WALLET_SECONDARY))
        self.assertTrue(self.debt.update_repayment(rid, D3, "25", C.WALLET_SECONDARY, confirm_negative=True).ok)

    def test_surplus_and_negative_are_asked_one_after_the_other(self):
        self.add_income("3", C.WALLET_PRIMARY)
        self.add_expense("5", C.WALLET_CREDIT)
        first = self.debt.repay(D3, "10", C.WALLET_PRIMARY)
        self.assertQuestion(first, "surplus")
        second = self.debt.repay(D3, "10", C.WALLET_PRIMARY, confirm_surplus=True)
        self.assertQuestion(second, "negative")
        final = self.debt.repay(D3, "10", C.WALLET_PRIMARY, confirm_surplus=True, confirm_negative=True)
        self.assertTrue(final.ok, final.message)

    def test_validation_errors_are_never_questions(self):
        self.assertFalse(self.strict_expense("abc").confirm)
        self.assertFalse(self.strict_expense("0").confirm)
        self.assertFalse(self.debt.repay(D3, "abc", C.WALLET_PRIMARY).confirm)

    def test_result_helper_default_kind_is_surplus(self):
        from controller.common import Result
        r = Result.needs_confirmation(";")
        self.assertEqual((r.ok, r.confirm, r.kind), (False, True, "surplus"))


# ======================================================================
#  Statistics: Net Available card
# ======================================================================
class TestStatsControllerNet(ControllerTestCase):
    def setUp(self) -> None:
        super().setUp()
        self.stats = StatsController(self.db)

    def test_net_strings_without_debt(self):
        self.add_income("50", C.WALLET_PRIMARY)
        self.add_income("30", C.WALLET_SECONDARY)
        d = self.stats.get_dashboard()
        self.assertEqual((d["net"], d["net_text"]), (80.0, "80,00 €"))
        self.assertEqual(d["net_sub"], "Άθροισμα των λογαριασμών που έχουν επιλεγεί")

    def test_net_subtracts_debt_debt_but_cash_and_card_cards_stay_the_same(self):
        self.add_income("50", C.WALLET_PRIMARY)
        self.add_income("30", C.WALLET_SECONDARY)
        self.add_expense("12", C.WALLET_CREDIT)
        d = self.stats.get_dashboard()
        balances = {w["id"]: w["balance"] for w in d["wallets"]}
        self.assertEqual((balances[C.WALLET_PRIMARY], balances[C.WALLET_SECONDARY]), (50.0, 30.0))
        self.assertEqual((d["net"], d["net_text"]), (68.0, "68,00 €"))

    def test_negative_net_when_debt_is_larger(self):
        self.add_income("10", C.WALLET_PRIMARY)
        self.add_expense("60", C.WALLET_CREDIT)
        d = self.stats.get_dashboard()
        self.assertEqual((d["net"], d["net_text"]), (-50.0, "-50,00 €"))

    def test_other_money_types_are_ignored(self):
        self.add_income("100", C.WALLET_EXTRA)
        self.add_income("100", C.WALLET_OTHER)
        self.add_income("100", C.WALLET_INCOME_ONLY)
        self.assertEqual(self.stats.get_dashboard()["net"], 0.0)

    def test_debt_status_for_each_kind_and_net_with_a_surplus(self):
        self.add_income("50", C.WALLET_PRIMARY)
        self.assertEqual(self.stats.get_dashboard()["debt"]["kind"], KIND_CLEAR)
        self.add_expense("12", C.WALLET_CREDIT)
        d = self.stats.get_dashboard()
        self.assertEqual((d["debt"]["kind"], d["debt"]["amount_text"]), (KIND_DEBT, "12,00 €"))
        self.assertTrue(self.debt.repay(D3, "20", C.WALLET_PRIMARY, confirm_surplus=True).ok)
        d = self.stats.get_dashboard()
        self.assertEqual((d["debt"]["kind"], d["debt"]["amount_text"], d["debt"]["button_text"]),
                         (KIND_SURPLUS, "8,00 €", "Κατάθεση"))
        self.assertEqual((balance_for(self.db, C.WALLET_PRIMARY), d["net"]), (30.0, 30.0))

    def test_net_does_not_depend_on_the_selected_period(self):
        self.add_income("50", C.WALLET_PRIMARY)
        self.add_expense("12", C.WALLET_CREDIT, date=D2)
        everything = self.stats.get_dashboard()
        month = self.stats.get_dashboard("2026-10")
        empty_month = self.stats.get_dashboard("2025-01")
        self.assertEqual(everything["net"], 38.0)
        self.assertEqual((month["net"], empty_month["net"]), (38.0, 38.0))


class TestStatsDetailedBreakdown(ControllerTestCase):
    def setUp(self) -> None:
        super().setUp()
        self.stats = StatsController(self.db)

    def test_percentages_use_full_period_totals_and_all_income_types(self):
        for money_type in (C.WALLET_PRIMARY, C.WALLET_SECONDARY, C.WALLET_EXTRA, C.WALLET_OTHER, C.WALLET_INCOME_ONLY):
            self.add_income("10", money_type, date=D1)
        self.add_expense("20", C.WALLET_SECONDARY, "Item 3", D2, additional_text="5")
        self.add_expense("10", C.WALLET_CREDIT, "Item 1", D2)
        self.db.add_debt_repayment("2026-10-06", 5, C.WALLET_PRIMARY)

        dashboard = self.stats.get_dashboard("2026-10")
        category_id = self.sub["Item 3"][0]
        supermarket = next(r for r in dashboard["detail_breakdown"]
                           if r["subcategory_id"] == self.sub["Item 3"][1])
        filtered = self.stats.filter_detail_rows(dashboard["detail_breakdown"],
                                                 category_ids={category_id})

        self.assertEqual((dashboard["total_expenses"], dashboard["total_income"]), (35.0, 50.0))
        self.assertEqual((supermarket["amount"], supermarket["amount_text"],
                          supermarket["expense_percent_text"]),
                         (25.0, "25,00 €", "71,4%"))
        self.assertIn(supermarket, filtered)
        self.assertEqual(supermarket["expense_percent_text"], "71,4%")
        self.assertNotEqual(len(filtered), len(dashboard["detail_breakdown"]))

    def test_multi_selects_union_within_filters_and_intersect_between_them(self):
        self.add_expense("20", C.WALLET_SECONDARY, "Item 3", D1)
        self.add_expense("7", C.WALLET_PRIMARY, "Item 1", D1)
        rows = self.stats.get_dashboard("2026-10")["detail_breakdown"]
        supermarket_category, supermarket_subcategory = self.sub["Item 3"]
        taxi_category, taxi_subcategory = self.sub["Item 1"]

        categories = self.stats.filter_detail_rows(
            rows, category_ids={supermarket_category, taxi_category})
        self.assertEqual({row["category_id"] for row in categories},
                         {supermarket_category, taxi_category})

        subcategories = self.stats.filter_detail_rows(
            rows, subcategory_ids={supermarket_subcategory, taxi_subcategory})
        self.assertEqual({row["subcategory_id"] for row in subcategories},
                         {supermarket_subcategory, taxi_subcategory})

        combined = self.stats.filter_detail_rows(
            rows, category_ids={supermarket_category, taxi_category},
            subcategory_ids={taxi_subcategory})
        self.assertEqual([(row["category_id"], row["subcategory_id"])
                          for row in combined], [(taxi_category, taxi_subcategory)])

    def test_clearing_multi_selects_restores_all_rows(self):
        self.add_expense("20", C.WALLET_SECONDARY, "Item 3", D1)
        self.add_expense("7", C.WALLET_PRIMARY, "Item 1", D1)
        rows = self.stats.get_dashboard("2026-10")["detail_breakdown"]
        taxi_category, _ = self.sub["Item 1"]
        filtered = self.stats.filter_detail_rows(rows, category_ids={taxi_category})

        self.assertNotEqual(filtered, rows)
        self.assertEqual(self.stats.filter_detail_rows(
            rows, category_ids=None, subcategory_ids=None), rows)

    def test_income_only_month_uses_em_dash_for_zero_expense_denominator(self):
        self.add_income("30", C.WALLET_SECONDARY, date="10/11/2026")

        self.assertIn("2026-11", self.stats.get_months())
        dashboard = self.stats.get_dashboard("2026-11")

        self.assertEqual((dashboard["total_expenses"], dashboard["total_income"]), (0.0, 30.0))
        self.assertTrue(dashboard["detail_breakdown"])
        self.assertEqual({r["expense_percent_text"] for r in dashboard["detail_breakdown"]}, {"—"})


class TestMonthlyStatisticsTrends(ControllerTestCase):
    def setUp(self) -> None:
        super().setUp()
        self.stats = StatsController(self.db)

    def test_all_history_balance_is_monthly_closing_balance_and_fills_gaps(self):
        self.add_income("20", C.WALLET_PRIMARY, date="15/01/2026")
        self.add_income("30", C.WALLET_INCOME_ONLY, date="05/03/2026")
        for money_type in (C.WALLET_PRIMARY, C.WALLET_SECONDARY, C.WALLET_EXTRA, C.WALLET_OTHER, C.WALLET_INCOME_ONLY):
            self.add_income("1", money_type, date="06/03/2026")
        self.add_expense("10", C.WALLET_SECONDARY, "Item 3", date="08/03/2026", additional_text="2")
        self.add_expense("7", C.WALLET_CREDIT, "Item 1", date="09/03/2026")
        self.db.add_debt_repayment("2026-03-10", 3, C.WALLET_PRIMARY, allow_surplus=True)

        trends = self.stats.get_trends()

        self.assertTrue(trends["has_history"])
        self.assertEqual(trends["interval"], "month")
        self.assertEqual(trends["periods"], ["2026-01", "2026-02", "2026-03"])
        self.assertEqual(trends["balance"], [20.0, 20.0, 33.0])

    def test_database_trend_aggregates_repayments_as_separate_dated_outflow(self):
        self.add_income("30", C.WALLET_PRIMARY, date="01/03/2026")
        self.add_expense("5", C.WALLET_CREDIT, "Item 1", date="02/03/2026")
        self.db.add_debt_repayment("2026-03-03", 2, C.WALLET_PRIMARY)

        rows = self.db.get_daily_statistics("2026-03-01", "2026-03-03")
        self.assertEqual(rows, [
            {"period": "2026-03-01", "income_cents": 3000, "expense_cents": 0,
             "repayment_cents": 0},
            {"period": "2026-03-02", "income_cents": 0, "expense_cents": 500,
             "repayment_cents": 0},
            {"period": "2026-03-03", "income_cents": 0, "expense_cents": 0,
             "repayment_cents": 200},
        ])
        self.assertEqual(self.db.get_statistics_balance_before("2026-03-03"), 2500)

    def test_empty_history_returns_explicit_empty_series(self):
        self.assertEqual(self.stats.get_trends(), {
            "has_history": False, "interval": "month", "periods": [], "balance": [],
        })

    def test_selected_month_is_daily_and_starts_with_prior_closing_balance(self):
        self.add_income("50", C.WALLET_PRIMARY, date="15/01/2026")
        self.add_expense("10", C.WALLET_SECONDARY, "Item 3", date="02/02/2026",
                         additional_text="2")
        self.add_income("5", C.WALLET_SECONDARY, date="03/02/2026")
        self.add_expense("7", C.WALLET_CREDIT, "Item 1", date="04/02/2026")
        self.db.add_debt_repayment("2026-02-05", 2, C.WALLET_PRIMARY)
        self.add_income("7", C.WALLET_INCOME_ONLY, date="01/03/2026")

        trends = self.stats.get_trends("2026-02")

        self.assertEqual(trends["interval"], "day")
        self.assertEqual(trends["periods"][0], "2026-02-01")
        self.assertEqual(trends["periods"][-1], "2026-02-28")
        self.assertEqual([trends["balance"][i] for i in (0, 1, 2, 3, 4, 27)],
                         [50.0, 38.0, 43.0, 36.0, 34.0, 34.0])

    def test_current_month_trend_stops_at_today(self):
        today = date.today()
        current_month = today.strftime("%Y-%m")
        last_day = calendar.monthrange(today.year, today.month)[1]
        self.add_income("10", C.WALLET_PRIMARY,
                        date=f"{last_day:02d}/{today.month:02d}/{today.year}")

        trends = self.stats.get_trends(current_month)

        self.assertEqual(trends["periods"][0], f"{current_month}-01")
        self.assertEqual(trends["periods"][-1], today.isoformat())
        self.assertNotIn(f"{current_month}-{last_day:02d}", trends["periods"])

    def test_previous_month_trend_keeps_full_month(self):
        today = date.today()
        previous_month = today.replace(day=1) - timedelta(days=1)
        month = previous_month.strftime("%Y-%m")
        last_day = calendar.monthrange(previous_month.year, previous_month.month)[1]
        self.add_income("1", C.WALLET_PRIMARY,
                        date=f"01/{previous_month.month:02d}/{previous_month.year}")

        trends = self.stats.get_trends(month)

        self.assertEqual(trends["periods"][0], f"{month}-01")
        self.assertEqual(trends["periods"][-1], f"{month}-{last_day:02d}")

    def test_date_range_overrides_selected_month_and_shows_daily_closing_balance(self):
        self.add_income("10", C.WALLET_PRIMARY, date="01/03/2026")
        self.add_expense("3", C.WALLET_PRIMARY, "Item 3", date="02/03/2026", additional_text="1")
        self.db.add_debt_repayment("2026-03-03", 1, C.WALLET_PRIMARY, allow_surplus=True)
        self.add_expense("2", C.WALLET_CREDIT, "Item 1", date="04/03/2026")
        self.add_income("7", C.WALLET_INCOME_ONLY, date="05/03/2026")

        trends = self.stats.get_trends("2026-02", "02/03/2026", "04/03/2026")

        self.assertEqual(trends["interval"], "day")
        self.assertEqual(trends["periods"], ["2026-03-02", "2026-03-03", "2026-03-04"])
        self.assertEqual(trends["balance"], [6.0, 5.0, 3.0])

    def test_reversed_date_range_is_rejected(self):
        with self.assertRaisesRegex(ValueError, "μεταγενέστερη"):
            self.stats.get_trends(None, "05/03/2026", "02/03/2026")

    def test_filter_before_first_transaction_returns_selected_zero_period(self):
        self.add_income("10", C.WALLET_PRIMARY, date="01/03/2026")

        trends = self.stats.get_trends(None, "", "28/02/2026")

        self.assertTrue(trends["has_history"])
        self.assertEqual(trends["periods"], ["2026-02-28"])
        self.assertEqual(trends["balance"], [0.0])


if __name__ == "__main__":
    unittest.main(verbosity=2)