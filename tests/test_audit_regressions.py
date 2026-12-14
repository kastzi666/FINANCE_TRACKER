"""Targeted regression tests for bugs uncovered during the v1.0.2 pre-release audit."""
from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

import customtkinter as ctk

from controller.app_controller import AppController
from model.database import Database, RepaymentFilter
from view import theme
from view.dashboard_view import DashboardView
from view.expense_view import ExpenseView
from view.stats_view import StatsView
from view.transfer_view import TransferView
from view.widgets.popups import show_toast


class TestDebtRepaymentSearchAll(unittest.TestCase):
    """Regression: DebtController.search_all() called Database.search_debt_repayments(flt) without limit."""

    def test_search_debt_repayments_without_limit_and_controller_search_all(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            app = AppController(Path(tmp) / "audit.db")
            w_bank = app.settings.save_wallet(None, "Bank", {
                "can_receive_income": True, "can_pay_expenses": True, "can_repay_debt": True,
                "tracks_balance": True, "expense_reduces_balance": True, "included_in_net": True,
                "debt_source": False, "opening_balance": "1000",
            }).data
            w_debt = app.settings.save_wallet(None, "Card", {
                "can_receive_income": False, "can_pay_expenses": True, "can_repay_debt": False,
                "tracks_balance": False, "expense_reduces_balance": False, "included_in_net": False,
                "debt_source": True, "opening_balance": "0",
            }).data
            cat_id = app.expenses.add_category("General").data
            sub_id = app.expenses.add_subcategory(cat_id, "Item", "").data
            app.expenses.save_expense("01/03/2026", cat_id, sub_id, w_debt, amount_text="200")
            app.debt.repay("02/03/2026", "50", w_bank, "first")
            app.debt.repay("03/03/2026", "75", w_bank, "second")

            rows, count, total = app.db.search_debt_repayments(RepaymentFilter())
            self.assertEqual(count, 2)
            self.assertEqual(len(rows), 2)
            self.assertEqual(total, 12500)

            res = app.debt.search_all()
            self.assertTrue(res.ok, res.message)
            self.assertEqual(len(res.data), 2)
            self.assertEqual({r["comment"] for r in res.data}, {"first", "second"})


class TestTransferRepeatRegression(unittest.TestCase):
    """Regression: TransferView._repeat previously called _start_edit, entering edit mode."""

    def test_transfer_repeat_prefills_new_entry_without_entering_edit_mode(self) -> None:
        view = object.__new__(TransferView)
        view.app = SimpleNamespace(transfers=mock.Mock())
        view.app.transfers.get.return_value = {
            "id": 7,
            "date": "2026-01-15",
            "from_wallet_id": "w1",
            "to_wallet_id": "w2",
            "amount": 120.5,
            "comment": "ATM",
        }
        view._editing_id = 7
        view.date = mock.Mock()
        view.from_picker = mock.Mock()
        view.to_picker = mock.Mock()
        view.amount = mock.Mock()
        view.comment = mock.Mock()
        view.form_title = mock.Mock()
        view.save_btn = mock.Mock()
        view.clear_btn = mock.Mock()

        view._repeat(7)

        self.assertIsNone(view._editing_id)
        view.date.reset_today.assert_called_once()
        view.from_picker.set.assert_called_once_with("w1")
        view.to_picker.set.assert_called_once_with("w2")
        view.amount.set.assert_called_once_with(120.5)
        view.comment.insert.assert_called_once_with(0, "ATM")
        view.amount.focus.assert_called_once()

    def test_transfer_repeat_missing_row_shows_warning_and_refreshes(self) -> None:
        view = object.__new__(TransferView)
        view.app = SimpleNamespace(transfers=mock.Mock())
        view.app.transfers.get.return_value = None
        view.refresh_now = mock.Mock()

        with mock.patch("view.transfer_view.show_message") as m_msg:
            view._repeat(999)

        m_msg.assert_called_once()
        view.refresh_now.assert_called_once()


class TestExpenseViewSafetyRegressions(unittest.TestCase):
    """Regression: ExpenseView._start_edit raised StopIteration on externally added categories,
    and _on_category/_on_sub raised KeyError on unknown/empty labels."""

    def test_start_edit_reloads_categories_when_category_missing_from_cache(self) -> None:
        view = object.__new__(ExpenseView)
        view.app = SimpleNamespace(expenses=mock.Mock())
        view.app.expenses.get.return_value = {
            "id": 10,
            "date": "2026-03-07",
            "category_id": 42,
            "subcategory_id": 99,
            "amount": 12.0,
            "additional_amount": 0.0,
            "quantity": None,
            "payment_method": "w1",
            "comment": "imported",
        }
        view._cats = [(1, "OldCat")]
        view._set_editing = mock.Mock()
        view.date = mock.Mock()
        view.cat_box = mock.Mock()
        view._load_subs = mock.Mock()
        view.method_picker = mock.Mock()
        view.method_var = mock.Mock()
        view.comment = mock.Mock()
        view._focus_first = mock.Mock()

        def reload_cats(select_id=None, select_sub_id=None):
            view._cats = [(1, "OldCat"), (42, "ImportedCat")]

        view._load_categories = mock.Mock(side_effect=reload_cats)

        view._start_edit(10)

        view._load_categories.assert_called_once_with(select_id=42, select_sub_id=99)
        view._set_editing.assert_called_once_with(10)
        view.cat_box.set.assert_called_once_with("ImportedCat")
        view._load_subs.assert_called_once_with(42, 99, prefill=view.app.expenses.get.return_value)

    def test_on_category_and_on_sub_ignore_unknown_labels(self) -> None:
        view = object.__new__(ExpenseView)
        view._cat_ids = {"Food": 1}
        view._opts = {"Groceries": {"kind": "free"}}
        view._load_subs = mock.Mock()
        view._show_kind = mock.Mock()

        view._on_category("")
        view._on_sub("")

        view._load_subs.assert_not_called()
        view._show_kind.assert_not_called()


class TestTkLifecycleRegressions(unittest.TestCase):
    """Regression: TclError guards for DashboardView, StatsView, and Toast action callbacks."""

    def setUp(self) -> None:
        theme.apply("dark")
        self.root = ctk.CTk()
        self.root.withdraw()

    def tearDown(self) -> None:
        if self.root.winfo_exists():
            self.root.destroy()

    def test_dashboard_empty_wallets_configure_after_refresh_does_not_raise(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            app = AppController(Path(tmp) / "dash.db")
            dash = DashboardView(self.root, app)
            dash.pack()
            dash.refresh_now()
            self.root.update_idletasks()

            # Add first wallet -> destroys empty_wallets label created during first refresh
            app.settings.save_wallet(None, "Cash", {
                "can_receive_income": True, "can_pay_expenses": True, "can_repay_debt": True,
                "tracks_balance": True, "expense_reduces_balance": True, "included_in_net": True,
                "debt_source": False, "opening_balance": "100",
            })
            dash.refresh_now()
            dash.wallets_frame.event_generate("<Configure>", width=800, height=120)
            self.root.update_idletasks()

    def test_stats_layout_header_ignores_destroyed_view(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            app = AppController(Path(tmp) / "stats.db")
            stats = StatsView(self.root, app)
            stats.pack()
            self.root.update_idletasks()
            stats.destroy()
            # Must not raise TclError if after_idle fires after destroy
            stats._layout_stats_header("detail")

    def test_toast_action_callback_replacing_toast_does_not_raise(self) -> None:
        called = []

        def replace_toast():
            called.append(True)
            show_toast(self.root, "Restored!", "success")

        show_toast(self.root, "Deleted", "success", action_text="Undo", action_callback=replace_toast)
        toast = self.root._toast
        btn = next(w for w in toast.winfo_children() if isinstance(w, ctk.CTkButton))
        btn.invoke()
        self.assertEqual(called, [True])


if __name__ == "__main__":
    unittest.main()
