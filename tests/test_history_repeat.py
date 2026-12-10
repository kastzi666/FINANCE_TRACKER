"""Headless unit tests for shared HistoryView lifecycle and transaction duplicate/repeat actions."""
from __future__ import annotations

import unittest
from types import SimpleNamespace
from unittest import mock

from view import expense_view, income_view
from view.expense_view import ExpenseView
from view.history_view import HistoryView
from view.income_view import IncomeView
from view.widgets.history_tree import HistoryTree
from tests.profile_fixtures import C


class ComboBox:
    def __init__(self) -> None:
        self.value = ""
        self.values = []

    def configure(self, **kwargs) -> None:
        if "values" in kwargs:
            self.values = kwargs["values"]

    def set(self, value: str) -> None:
        self.value = value

    def get(self) -> str:
        return self.value


class TestHistoryRepeatActions(unittest.TestCase):
    def test_income_and_expense_views_share_history_lifecycle(self) -> None:
        self.assertTrue(issubclass(IncomeView, HistoryView))
        self.assertTrue(issubclass(ExpenseView, HistoryView))

    def test_shared_history_render_keeps_paging_counts_and_row_format(self) -> None:
        income = object.__new__(IncomeView)
        income.app = SimpleNamespace(income=mock.Mock())
        income._editing_id = None
        income.count_label = mock.Mock()
        income.pager = mock.Mock()
        income.history = mock.Mock()
        income._render_history({
            "page": 2, "pages": 3, "filtered": True, "rows": [
                {"id": 8, "date": "2026-10-01", "source": "Source A",
                 "amount": "42,00 €", "money_type": C.WALLET_SECONDARY},
            ], "count": 12, "total_text": "500,00 €",
        })

        self.assertEqual(income._page, 2)
        self.assertEqual(income._pages, 3)
        income.pager.update_state.assert_called_once_with(2, 3)
        income.history.set_rows.assert_called_once_with(
            [(8, ("2026-10-01", "Source A", "42,00 €", C.WALLET_SECONDARY))],
            "Δεν βρέθηκαν έσοδα με αυτά τα κριτήρια.")
        text = income.count_label.configure.call_args.kwargs["text"]
        self.assertIn("12 εγγραφές", text)
        self.assertIn("φιλτραρισμένες", text)

        expense = object.__new__(ExpenseView)
        expense.app = SimpleNamespace(expenses=mock.Mock())
        expense._editing_id = None
        expense.count_label = mock.Mock()
        expense.pager = mock.Mock()
        expense.history = mock.Mock()
        expense._render_history({
            "page": 1, "pages": 1, "filtered": False, "rows": [
                {"id": 9, "date": "2026-10-02", "subcategory": "Item 3",
                 "quantity": None, "category": "Category A", "amount": "18,00 €",
                 "additional": "4,00 €", "method": C.WALLET_SECONDARY, "comment": "sample note"},
            ], "count": 1, "total_text": "22,00 €",
        })
        expense.history.set_rows.assert_called_once_with(
            [(9, ("2026-10-02", "Item 3", "Category A",
                 "18,00 €  +  4,00 €", C.WALLET_SECONDARY, "sample note"))],
            "Δεν υπάρχουν έξοδα ακόμα.")

    def test_shared_filter_lifecycle_applies_filters_and_resets_paging(self) -> None:
        view = object.__new__(IncomeView)
        view.app = SimpleNamespace(income=mock.Mock())
        view.filters = mock.Mock()
        view.filters.query.return_value = {"text": "μισθός", "source_id": 4}
        view._render_history = mock.Mock()
        view._applied = {"text": ""}
        view.app.income.search.return_value = SimpleNamespace(
            ok=True, data={"page": 1, "rows": []})

        view._apply_filters()

        view.app.income.search.assert_called_once_with(page=1, text="μισθός", source_id=4)
        self.assertEqual(view._applied, {"text": "μισθός", "source_id": 4})
        view._render_history.assert_called_once_with({"page": 1, "rows": []})

        view.filters.empty_query = {"text": "", "source_id": None}
        view._page = 3
        view._load_history = mock.Mock()
        view._clear_filters()
        self.assertEqual(view._applied, {"text": "", "source_id": None})
        self.assertEqual(view._page, 1)
        view._load_history.assert_called_once_with()

    def test_shared_refresh_clears_a_removed_primary_filter(self) -> None:
        view = object.__new__(ExpenseView)
        view._history_primary_key = "category_id"
        view._history_filter_options = mock.Mock(return_value=([], []))
        view.filters = mock.Mock()
        view.filters.set_options.return_value = True
        view._applied = {"category_id": 12, "text": "taxi"}
        view._load_history = mock.Mock()

        view.refresh()

        self.assertIsNone(view._applied["category_id"])
        self.assertEqual(view._applied["text"], "taxi")
        view._load_history.assert_called_once_with()

    def test_shared_page_navigation_reloads_then_scrolls_to_top(self) -> None:
        view = object.__new__(IncomeView)
        view._load_history = mock.Mock()
        view.history = mock.Mock()

        view._go_to(4)

        self.assertEqual(view._page, 4)
        view._load_history.assert_called_once_with()
        view.history.scroll_top.assert_called_once_with()

    def test_repeat_dispatches_only_for_selected_row(self) -> None:
        history = object.__new__(HistoryTree)
        history.tree = mock.Mock()
        history.tree.selection.return_value = ("42",)
        history._on_repeat = mock.Mock()

        history._repeat_selected()

        history._on_repeat.assert_called_once_with(42)

    def test_control_r_is_bound_only_when_repeat_is_enabled(self) -> None:
        class FakeTree:
            def __init__(self):
                self.bindings = {}

            def bind(self, sequence, callback):
                self.bindings[sequence] = callback

        history = object.__new__(HistoryTree)
        history.tree = FakeTree()
        history._on_repeat = mock.Mock()
        history._edit_selected = mock.Mock()
        history._delete_selected = mock.Mock()
        history._repeat_selected = mock.Mock()
        history._schedule_place = mock.Mock()
        history._bind_tree_events()

        self.assertIn("<Control-r>", history.tree.bindings)
        history.tree.bindings["<Control-r>"](None)
        history._repeat_selected.assert_called_once_with()

    def test_no_repeat_callback_disables_control_r(self) -> None:
        class FakeTree:
            def __init__(self):
                self.bindings = {}

            def bind(self, sequence, callback):
                self.bindings[sequence] = callback

        history = object.__new__(HistoryTree)
        history.tree = FakeTree()
        history._on_repeat = None
        history._edit_selected = mock.Mock()
        history._delete_selected = mock.Mock()
        history._schedule_place = mock.Mock()
        history._bind_tree_events()

        self.assertNotIn("<Control-r>", history.tree.bindings)


class TestIncomeRepeat(unittest.TestCase):
    def _view(self, record, sources):
        view = object.__new__(IncomeView)
        view.app = SimpleNamespace(income=mock.Mock())
        view.app.income.get.return_value = record
        view.app.income.get_form_data.return_value = {"sources": sources}
        view._editing_id = 7
        view._default_money = C.WALLET_PRIMARY
        view.source_box = ComboBox()
        view._source_ids = {}
        view.date = mock.Mock()
        view.amount = mock.Mock()
        view.money_var = mock.Mock()
        view.form_title = mock.Mock()
        view.save_btn = mock.Mock()
        view.clear_btn = mock.Mock()
        view.history = mock.Mock()
        return view

    def test_repeat_copies_fields_and_starts_new_income(self) -> None:
        record = {"id": 3, "date": "2026-10-01", "source_id": 8,
                  "amount": 42.5, "money_type": C.WALLET_SECONDARY}
        view = self._view(record, [(8, "Μισθός")])

        with mock.patch.object(income_view, "show_message") as warning:
            view._repeat(3)

        self.assertIsNone(view._editing_id)
        view.date.reset_today.assert_called_once_with()
        self.assertEqual(view.source_box.get(), "Μισθός")
        view.amount.set.assert_called_once_with(42.5)
        view.money_var.set.assert_any_call(C.WALLET_SECONDARY)
        self.assertEqual(view.save_btn.configure.call_args_list[-1],
                         mock.call(text="Αποθήκευση"))
        view.app.income.save.assert_not_called()
        warning.assert_not_called()

    def test_missing_source_warns_and_leaves_source_unselected(self) -> None:
        record = {"id": 3, "date": "2026-10-01", "source_id": 8,
                  "amount": 42.5, "money_type": C.WALLET_SECONDARY}
        view = self._view(record, [(9, "Άλλη πηγή")])

        with mock.patch.object(income_view, "show_message") as warning:
            view._repeat(3)

        self.assertEqual(view.source_box.get(), "")
        view.amount.set.assert_called_once_with(42.5)
        warning.assert_called_once()


class TestExpenseRepeat(unittest.TestCase):
    def _view(self, record, categories, options):
        view = object.__new__(ExpenseView)
        view.app = SimpleNamespace(expenses=mock.Mock())
        view.app.expenses.get.return_value = record
        view.app.expenses.get_form_data.return_value = {"categories": categories}
        view.app.expenses.get_subcategory_options.return_value = options
        view._editing_id = 7
        view._default_method = C.WALLET_PRIMARY
        view._cats = []
        view._cat_ids = {}
        view._opts = {}
        view._opt = None
        view._qty_vars = {}
        view._qty_entries = {}
        view._unit_prices = {}
        view._amount = view._additional = view._total_label = None
        view.date = mock.Mock()
        view.method_var = mock.Mock()
        view.comment = mock.Mock()
        view.cat_box = ComboBox()
        view.sub_box = ComboBox()
        view.dyn = mock.Mock()
        view.dyn.winfo_children.return_value = []
        view.form_title = mock.Mock()
        view.save_btn = mock.Mock()
        view.clear_btn = mock.Mock()
        view.history = mock.Mock()
        view._focus_first = mock.Mock()

        def show_kind(option, prefill=None):
            view._opt = option

        view._show_kind = mock.Mock(side_effect=show_kind)
        return view

    def test_ticket_repeat_copies_row_data_into_new_expense(self) -> None:
        record = {"id": 3, "date": "2026-10-01", "category_id": 2,
                  "subcategory_id": 5, "payment_method": C.WALLET_SECONDARY, "quantity": 3,
                  "amount": 0, "additional_amount": 0, "comment": "Πρωινό"}
        option = {"label": "Εισιτήρια", "kind": "group", "items": [
            {"subcategory_id": 5, "label": "Option A", "unit_price": 5},
            {"subcategory_id": 6, "label": "Option B", "unit_price": 4},
        ]}
        view = self._view(record, [(2, "Category A")], [option])

        with mock.patch.object(expense_view, "show_message") as warning:
            view._repeat(3)

        self.assertIsNone(view._editing_id)
        view.date.reset_today.assert_called_once_with()
        self.assertEqual(view.cat_box.get(), "Category A")
        self.assertEqual(view.sub_box.get(), "Εισιτήρια")
        view.method_var.set.assert_any_call(C.WALLET_SECONDARY)
        view.comment.insert.assert_called_once_with(0, "Πρωινό")
        self.assertEqual(view._show_kind.call_args_list[-1],
                         mock.call(option, prefill=record))
        view.app.expenses.save_expense.assert_not_called()
        warning.assert_not_called()

    def test_double_repeat_copies_additional_amount_and_comment(self) -> None:
        record = {"id": 3, "date": "2026-10-01", "category_id": 2,
                  "subcategory_id": 7, "payment_method": C.WALLET_SECONDARY, "quantity": None,
                  "amount": 18.5, "additional_amount": 4.0, "comment": "Ψώνια"}
        option = {"label": "Item 3", "kind": "double", "subcategory_id": 7}
        view = self._view(record, [(2, "Category B")], [option])

        with mock.patch.object(expense_view, "show_message") as warning:
            view._repeat(3)

        view.comment.insert.assert_called_once_with(0, "Ψώνια")
        self.assertEqual(view._show_kind.call_args_list[-1],
                         mock.call(option, prefill=record))
        view.app.expenses.save_expense.assert_not_called()
        warning.assert_not_called()

    def test_missing_category_warns_and_leaves_category_unselected(self) -> None:
        record = {"id": 3, "date": "2026-10-01", "category_id": 1,
                  "subcategory_id": 5, "payment_method": C.WALLET_SECONDARY, "quantity": 3,
                  "amount": 0, "additional_amount": 0, "comment": ""}
        option = {"label": "Item 1", "kind": "free", "subcategory_id": 9}
        view = self._view(record, [(2, "Άλλη κατηγορία")], [option])

        with mock.patch.object(expense_view, "show_message") as warning:
            view._repeat(3)

        self.assertEqual(view.cat_box.get(), "")
        self.assertEqual(view.sub_box.get(), "")
        self.assertIsNone(view._opt)
        warning.assert_called_once()

    def test_missing_subcategory_warns_and_leaves_subcategory_unselected(self) -> None:
        record = {"id": 3, "date": "2026-10-01", "category_id": 2,
                  "subcategory_id": 5, "payment_method": C.WALLET_SECONDARY, "quantity": 3,
                  "amount": 0, "additional_amount": 0, "comment": ""}
        option = {"label": "Άλλο είδος", "kind": "free", "subcategory_id": 9}
        view = self._view(record, [(2, "Category A")], [option])

        with mock.patch.object(expense_view, "show_message") as warning:
            view._repeat(3)

        self.assertEqual(view.cat_box.get(), "Category A")
        self.assertEqual(view.sub_box.get(), "")
        self.assertIsNone(view._opt)
        warning.assert_called_once()
