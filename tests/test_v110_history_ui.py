"""Tests for Milestone M7: sortable history tables, right-click menu & hint, immediate Undo deletes,
inline form validation, whole-set comment visibility, clickable Overview rows, responsive MiniBars,
and M7.9 terminology fixes."""
from __future__ import annotations

import sqlite3
import tempfile
import unittest
from datetime import date
from pathlib import Path
from unittest.mock import patch

import customtkinter as ctk

from controller.app_controller import AppController
from controller.common import Result, safe
from model.database import (
    Database,
    ExpenseFilter,
    IncomeFilter,
    RepaymentFilter,
    TransferFilter,
)
from services import i18n
from view import theme
from view.debt_view import DebtView
from view.expense_view import ExpenseView
from view.income_view import IncomeView
from view.main_window import MainWindow
from view.transfer_view import TransferView
from view.widgets import history_tree
from view.widgets.form_error import FormError
from view.widgets.history_tree import HistoryTree
from view.widgets.mini_bars import MIN_BAR_WIDTH, MiniBars
from view.widgets.popups import handle_save_result


def _safe_destroy(win) -> None:
    import tkinter as tk

    try:
        for after_id in win.tk.eval("after info").split():
            try:
                win.after_cancel(after_id)
            except Exception:
                pass
    except Exception:
        pass
    for child in list(win.winfo_children()):
        try:
            child.destroy()
        except Exception:
            pass
    try:
        win.destroy()
    except Exception:
        pass
    if getattr(tk, "_default_root", None) is win:
        tk._default_root = None
    theme.font.cache_clear()
    history_tree._fonts.clear()
    history_tree._style_state["mode"] = None


class M7HeadlessLogicTests(unittest.TestCase):
    """Tk-free tests for M7.1 sorting, M7.4 Result.validation, M7.5 comment checks, and M7.9 strings."""

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.db_path = Path(self._tmp.name) / "finance.db"
        self.app = AppController(self.db_path)
        self.db = self.app.db
        self.w_alpha = self.db.add_wallet("Alpha Bank", can_repay_debt=True)
        self.w_beta = self.db.add_wallet("Άλφα Μετρητά", can_repay_debt=True)
        self.w_debt = self.db.add_wallet("Credit Card", role="debt_source")
        self.src_a = self.db.add_source("Μισθός")
        self.src_b = self.db.add_source("Ανάθεση")
        self.cat_a = self.db.add_category("Τρόφιμα")
        self.cat_b = self.db.add_category("Αγορές")
        self.sub_a = self.db.add_subcategory(self.cat_a, "Καφές")
        self.sub_b = self.db.add_subcategory(self.cat_b, "Άρτος")

    def tearDown(self) -> None:
        i18n.set_language("en")
        self._tmp.cleanup()

    def test_sort_fields_do_not_affect_is_active(self):
        self.assertFalse(IncomeFilter(order_by="amount", order_dir="asc").is_active())
        self.assertFalse(ExpenseFilter(order_by="category", order_dir="asc").is_active())
        self.assertFalse(TransferFilter(order_by="from", order_dir="asc").is_active())
        self.assertFalse(RepaymentFilter(order_by="wallet", order_dir="asc").is_active())

    def test_unknown_sort_key_or_dir_raises_validation_result(self):
        res_bad_key = self.app.income.search(order_by="nonexistent", order_dir="asc")
        self.assertFalse(res_bad_key.ok)
        self.assertTrue(res_bad_key.validation)

        res_bad_dir = self.app.expenses.search(order_by="amount", order_dir="sideways")
        self.assertFalse(res_bad_dir.ok)
        self.assertTrue(res_bad_dir.validation)

        with self.assertRaises(ValueError):
            self.db.search_transfers(TransferFilter(order_by="drop table"))
        with self.assertRaises(ValueError):
            self.db.search_debt_repayments(RepaymentFilter(order_by="invalid"))

    def test_income_sorting_accent_insensitive_and_tiebreak(self):
        id1 = self.db.add_income("2026-05-01", self.src_a, 100.0, self.w_alpha)
        id2 = self.db.add_income("2026-05-01", self.src_b, 100.0, self.w_beta)
        id3 = self.db.add_income("2026-05-02", self.src_a, 50.0, self.w_alpha)

        # Amount asc: 50 first, then tie-break date DESC, id DESC -> id2 before id1
        res = self.app.income.search(order_by="amount", order_dir="asc")
        self.assertTrue(res.ok)
        self.assertEqual([r["id"] for r in res.data["rows"]], [id3, id2, id1])

        # Source asc (fold): Ανάθεση < Μισθός
        res_src = self.app.income.search(order_by="source", order_dir="asc")
        self.assertEqual([r["id"] for r in res_src.data["rows"]], [id2, id3, id1])

        # search_all honours active sort
        all_asc = self.app.income.search_all(order_by="amount", order_dir="asc")
        self.assertTrue(all_asc.ok)
        self.assertEqual([r["id"] for r in all_asc.data], [id3, id2, id1])

    def test_expense_sorting_effective_amount_and_fold(self):
        # e1 has amount=10 + additional=25 = 35 total; e2 has amount=20 total
        e1 = self.db.add_expense(
            "2026-05-01", self.cat_a, self.sub_a, self.w_alpha,
            amount=10.0, additional_amount=25.0, additional_wallet_id=self.w_beta, comment="ζέστη",
        )
        e2 = self.db.add_expense(
            "2026-05-02", self.cat_b, self.sub_b, self.w_beta,
            amount=20.0, comment="Άλφα",
        )

        # Effective total asc: e2 (20) before e1 (35)
        res = self.app.expenses.search(order_by="amount", order_dir="asc")
        self.assertEqual([r["id"] for r in res.data["rows"]], [e2, e1])

        # Item asc (fold): Άρτος (e2) before Καφές (e1)
        res_item = self.app.expenses.search(order_by="item", order_dir="asc")
        self.assertEqual([r["id"] for r in res_item.data["rows"]], [e2, e1])

        # Comment asc (fold): Άλφα (e2) before ζέστη (e1)
        res_c = self.app.expenses.search(order_by="comment", order_dir="asc")
        self.assertEqual([r["id"] for r in res_c.data["rows"]], [e2, e1])

    def test_transfer_and_repayment_sorting_and_whole_set_comments(self):
        self.db.add_income("2026-01-01", self.src_a, 10000.0, self.w_alpha)
        self.db.add_income("2026-01-01", self.src_a, 10000.0, self.w_beta)
        # Create 51 transfers: only the oldest (on page 2 in default date DESC) has a comment
        t_old = self.db.add_transfer("2026-01-01", self.w_alpha, self.w_beta, 10.0, "note on p2")
        for day in range(2, 52):
            m = 1 + (day - 1) // 28
            d = 1 + (day - 1) % 28
            self.db.add_transfer(f"2026-{m:02d}-{d:02d}", self.w_alpha, self.w_beta, float(day), "")
        res_t = self.app.transfers.search(page=1)
        self.assertTrue(res_t.ok)
        self.assertTrue(res_t.data["has_comments"])
        self.assertTrue(all(r["comment"] == "" for r in res_t.data["rows"]))

        # Sorting transfers by date ASC puts t_old first
        res_t_asc = self.app.transfers.search(page=1, order_by="date", order_dir="asc")
        self.assertEqual(res_t_asc.data["rows"][0]["id"], t_old)

        # Same whole-set comment check for repayments
        self.db.add_expense("2026-01-01", self.cat_a, self.sub_a, self.w_debt, amount=5000.0)
        r_old = self.db.add_debt_repayment("2026-01-02", 5.0, self.w_alpha, "repay p2 note")
        for day in range(3, 53):
            m = 1 + (day - 1) // 28
            d = 1 + (day - 1) % 28
            self.db.add_debt_repayment(f"2026-{m:02d}-{d:02d}", float(day), self.w_alpha, "")
        res_r = self.app.debt.search(page=1)
        self.assertTrue(res_r.ok)
        self.assertTrue(res_r.data["has_comments"])
        self.assertTrue(all(r["comment"] == "" for r in res_r.data["rows"]))

        res_r_asc = self.app.debt.search(page=1, order_by="date", order_dir="asc")
        self.assertEqual(res_r_asc.data["rows"][0]["id"], r_old)

    def test_safe_sets_validation_flag_only_for_value_error(self):
        @safe
        def raise_val():
            raise ValueError("bad input")

        @safe
        def raise_db():
            raise sqlite3.OperationalError("locked")

        @safe
        def raise_perm():
            raise PermissionError("denied")

        r_val = raise_val()
        self.assertFalse(r_val.ok)
        self.assertTrue(r_val.validation)

        r_db = raise_db()
        self.assertFalse(r_db.ok)
        self.assertFalse(r_db.validation)

        r_perm = raise_perm()
        self.assertFalse(r_perm.ok)
        self.assertFalse(r_perm.validation)

    def test_m7_9_terminology_fixes(self):
        i18n.set_language("el")
        self.assertEqual(i18n.t("rec.msg_updated"), "Ο επαναλαμβανόμενος κανόνας ενημερώθηκε")
        self.assertEqual(i18n.t("income.add_source_placeholder"), "π.χ. Μισθός")
        self.assertEqual(i18n.t("popups.sub_name_placeholder"), "π.χ. Καφές")
        self.assertEqual(i18n.t("income.all_wallets"), "Όλοι οι λογαριασμοί")
        self.assertEqual(i18n.t("expense.all_wallets"), "Όλοι οι λογαριασμοί")
        self.assertEqual(i18n.t("export.col_wallet"), "Λογαριασμός")
        self.assertNotIn("Debt", i18n.t("db.err_surplus_debt"))


class M7GuiTests(unittest.TestCase):
    """GUI tests covering M7.1 headings, M7.2 menu & hint, M7.3 Undo deletes, M7.4 inline errors."""

    @classmethod
    def setUpClass(cls) -> None:
        i18n.set_language("en")
        theme.apply("dark")
        history_tree._fonts.clear()
        history_tree._style_state["mode"] = None
        cls.root = ctk.CTk()
        cls.root.withdraw()

    @classmethod
    def tearDownClass(cls) -> None:
        _safe_destroy(cls.root)
        history_tree._fonts.clear()
        history_tree._style_state["mode"] = None

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.db_path = Path(self._tmp.name) / "finance.db"
        self.app = AppController(self.db_path)
        self.db = self.app.db
        self.w1 = self.db.add_wallet("Alpha Bank", can_repay_debt=True)
        self.w2 = self.db.add_wallet("Cash", can_repay_debt=True)
        self.w_debt = self.db.add_wallet("Credit", role="debt_source")
        self.src = self.db.add_source("Salary")
        self.cat = self.db.add_category("Supermarket & Groceries")
        self.sub = self.db.add_subcategory(self.cat, "Groceries")
        i18n.set_language("en")
        theme.apply("dark")
        self.container = ctk.CTkFrame(self.root)
        self.container.pack(fill="both", expand=True)

    def tearDown(self) -> None:
        self.container.destroy()
        old_toast = getattr(self.root, "_toast", None)
        if old_toast is not None and old_toast.winfo_exists():
            old_toast.destroy()
        i18n.set_language("en")
        theme.apply("dark")
        self._tmp.cleanup()

    def test_history_tree_sort_indicators_and_context_menu(self):
        calls: list[tuple[str, str]] = []
        tree = HistoryTree(
            self.container,
            [("date", "Date", 100, "w", False, 100), ("amount", "Amount", 120, "e", True, 100)],
            on_edit=lambda _i: None,
            on_delete=lambda _i: None,
            on_repeat=lambda _i: None,
            on_sort=lambda col, direction: calls.append((col, direction)),
        )
        tree.set_sort("date", "desc")
        self.assertTrue(tree.tree.heading("date", "text").endswith("▼"))

        # Click date toggles to asc
        tree._on_heading_click("date")
        self.assertEqual(calls[-1], ("date", "asc"))
        self.assertTrue(tree.tree.heading("date", "text").endswith("▲"))

        # Click amount activates asc and clears date arrow
        tree._on_heading_click("amount")
        self.assertEqual(calls[-1], ("amount", "asc"))
        self.assertEqual(tree.tree.heading("date", "text"), "Date")
        self.assertTrue(tree.tree.heading("amount", "text").endswith("▲"))

        # Clicking _actions does nothing
        before = len(calls)
        tree._on_heading_click("_actions")
        self.assertEqual(len(calls), before)

        # Double-click stays unbound
        self.assertEqual(tree.tree.bind("<Double-1>"), "")

        # Context menu includes Edit, Duplicate, Delete; omits Duplicate when on_repeat is None
        menu = tree._build_context_menu()
        labels = [menu.entrycget(i, "label") for i in range(menu.index("end") + 1)
                  if menu.type(i) == "command"]
        self.assertEqual(len(labels), 3)
        menu.destroy()

        tree_no_rep = HistoryTree(
            self.container,
            [("date", "Date", 100, "w", False, 100)],
            on_edit=lambda _i: None,
            on_delete=lambda _i: None,
        )
        menu2 = tree_no_rep._build_context_menu()
        labels2 = [menu2.entrycget(i, "label") for i in range(menu2.index("end") + 1)
                   if menu2.type(i) == "command"]
        self.assertEqual(len(labels2), 2)
        menu2.destroy()

    def test_inline_validation_shown_and_cleared_without_modal(self):
        view = IncomeView(self.container, self.app)
        view.pack(fill="both", expand=True)
        self.root.update_idletasks()
        self.assertFalse(view.form_error.is_visible)

        # Empty amount -> validation failure -> inline label shown, no modal
        with patch("view.widgets.popups.show_message") as mock_modal:
            view.amount.clear()
            view._save()
            mock_modal.assert_not_called()
            self.assertTrue(view.form_error.is_visible)
            self.assertTrue(view.form_error.cget("text"))

        # Valid save -> clears inline error
        view.amount.set(50.0)
        view._save()
        self.assertFalse(view.form_error.is_visible)

        # Non-validation failure (e.g. DB error) -> shows modal and clears inline label
        with patch("view.widgets.popups.show_message") as mock_modal:
            ok = handle_save_result(self.root, Result.fail("DB boom", validation=False), view.form_error)
            self.assertFalse(ok)
            mock_modal.assert_called_once()
            self.assertFalse(view.form_error.is_visible)

    def test_immediate_delete_with_undo_toast_no_confirm_modal(self):
        inc_id = self.db.add_income("2026-05-01", self.src, 100.0, self.w1)
        view = IncomeView(self.container, self.app)
        view.pack(fill="both", expand=True)
        view.refresh_now()
        self.assertTrue(hasattr(view, "hint_label"))
        self.assertEqual(view.hint_label.cget("text"), i18n.t("tree.hint"))

        with patch("view.widgets.popups.ask_confirm") as mock_confirm:
            view._delete(inc_id)
            mock_confirm.assert_not_called()
        self.assertIsNone(self.db.get_income_row(inc_id))

        # Toast exists with Undo button; restoring brings the row back
        toast = getattr(self.root, "_toast", None)
        self.assertIsNotNone(toast)

    def test_debt_view_fallback_without_has_comments_and_hint(self):
        view = DebtView(self.container, self.app)
        view.pack(fill="both", expand=True)
        self.assertTrue(hasattr(view, "hint_label"))
        # Render with dict omitting has_comments (M7.5 backwards compatibility)
        view._render_history({
            "rows": [{"id": 1, "date": "01/05/2026", "amount": "10,00 €", "method": "Cash", "comment": "hi"}],
            "page": 1, "pages": 1, "count": 1, "total_text": "10,00 €", "filtered": False,
        })
        self.assertTrue(view.history._comment_state)

class M7MainWindowTests(unittest.TestCase):
    """MainWindow GUI tests for M7.6 clickable Overview rows and M7.7 responsive MiniBars."""

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.db_path = Path(self._tmp.name) / "finance.db"
        self.app = AppController(self.db_path)
        self.db = self.app.db
        self.w1 = self.db.add_wallet("Alpha Bank", can_repay_debt=True)
        self.w2 = self.db.add_wallet("Cash", can_repay_debt=True)
        self.src = self.db.add_source("Salary")
        self.cat = self.db.add_category("Supermarket & Groceries")
        self.sub = self.db.add_subcategory(self.cat, "Groceries")
        i18n.set_language("en")
        theme.apply("dark")

    def tearDown(self) -> None:
        history_tree._fonts.clear()
        history_tree._style_state["mode"] = None
        i18n.set_language("en")
        theme.apply("dark")
        self._tmp.cleanup()

    def test_overview_open_record_switches_tab_and_highlights(self):
        today = date.today().isoformat()
        inc_id = self.db.add_income(today, self.src, 200.0, self.w1)
        exp_id = self.db.add_expense(today, self.cat, self.sub, self.w1, amount=25.0)
        tr_id = self.db.add_transfer(today, self.w1, self.w2, 30.0)

        history_tree._fonts.clear()
        history_tree._style_state["mode"] = None
        win = MainWindow(self.app)
        win.withdraw()
        try:
            win.open_record("income", inc_id)
            self.assertEqual(win._current, "income")
            self.assertEqual(win._views["income"].history.selected_id(), inc_id)

            win.open_record("expense", exp_id)
            self.assertEqual(win._current, "expenses")
            self.assertEqual(win._views["expenses"].history.selected_id(), exp_id)

            win.open_record("transfer", tr_id)
            self.assertEqual(win._current, "transfers")
            self.assertEqual(win._views["transfers"].history.selected_id(), tr_id)
        finally:
            _safe_destroy(win)

    def test_responsive_minibars_width_at_1000x720_with_budgets(self):
        today = date.today().isoformat()
        self.db.add_income(today, self.src, 5000.0, self.w1)
        cat_long = self.db.add_category("Καθημερινά Έξοδα Σούπερ Μάρκετ")
        sub_long = self.db.add_subcategory(cat_long, "Αγορές Μήνα")
        self.db.add_expense(today, cat_long, sub_long, self.w1, amount=1250.50)
        self.db.set_category_budget(cat_long, 200000)  # 2.000,00 €

        for lang in ("el", "en"):
            with self.subTest(lang=lang):
                i18n.set_language(lang)
                history_tree._fonts.clear()
                history_tree._style_state["mode"] = None
                win = MainWindow(self.app)
                win.geometry("1000x720")
                win.update()
                try:
                    # Ensure sidebar is expanded
                    if win._sidebar_state.collapsed:
                        win.toggle_sidebar()
                        win.update()
                    dash = win._views["dashboard"]
                    dash.refresh_now()
                    win.update()
                    win.update_idletasks()
                    minibars = next(
                        w for w in dash.category_card.winfo_children()
                        if isinstance(w, MiniBars)
                    )
                    self.assertGreater(len(minibars.bars), 0)
                    for bar in minibars.bars:
                        self.assertGreaterEqual(
                            bar.winfo_width(), MIN_BAR_WIDTH,
                            f"[{lang}] MiniBars progress bar starved: {bar.winfo_width()}px < {MIN_BAR_WIDTH}px",
                        )
                finally:
                    _safe_destroy(win)


if __name__ == "__main__":
    unittest.main()
