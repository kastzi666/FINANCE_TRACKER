"""Tests for M6: ManageCategoriesDialog, ManageSourcesDialog, decluttered Expense/Income forms,
on-close notification/selection preservation, and bilingual dark/light layout checks."""
from __future__ import annotations

from datetime import date
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import customtkinter as ctk

from controller.app_controller import AppController
from services import i18n
from tests.test_i18n import collect_layout_violations
from view import theme
from view.expense_view import ExpenseView
from view.income_view import IncomeView
from view.widgets import history_tree
from view.widgets import taxonomy_dialog as td_mod
from view.widgets.taxonomy_dialog import ManageCategoriesDialog, ManageSourcesDialog


class TaxonomyDialogsTests(unittest.TestCase):
    """End-to-end UI tests for M6 taxonomy dialogs and decluttered ExpenseView/IncomeView."""

    @classmethod
    def setUpClass(cls) -> None:
        theme.apply("dark")
        cls.root = ctk.CTk()
        cls.root.withdraw()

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
        self.addCleanup(i18n.set_language, self._prev_lang)
        i18n.set_language("en")
        self.temp = tempfile.TemporaryDirectory(prefix="finance_m6_taxonomy_")
        self.addCleanup(self.temp.cleanup)
        self.app = AppController(Path(self.temp.name) / "m6.db")
        self.wallet_id = self.app.db.add_wallet("Main Bank")

    def test_manage_categories_add_rename_delete_and_errors(self):
        c1 = self.app.db.add_category("Food")
        s1 = self.app.db.add_subcategory(c1, "Groceries")
        self.app.db.add_expense(date.today().isoformat(), c1, s1, self.wallet_id, amount=20.0)

        closed_flags: list[bool] = []
        dlg = ManageCategoriesDialog(
            self.root, self.app, initial_category_id=c1, initial_subcategory_id=s1,
            on_close=closed_flags.append,
        )
        self.addCleanup(lambda: dlg.winfo_exists() and dlg.destroy())

        errors: list[str] = []
        with patch.object(td_mod, "show_message",
                          lambda _p, msg, *_a, **_kw: errors.append(msg)):
            # 1. Add category immediately prompts for first subcategory
            with patch.object(td_mod, "ask_text", return_value="Transport"), \
                 patch.object(td_mod, "ask_new_subcategory", return_value=("Fuel", "")):
                dlg._add_category()
            cats = dict(self.app.expenses.get_form_data()["categories"])
            self.assertIn("Transport", cats.values())
            transport_id = next(cid for cid, n in cats.items() if n == "Transport")
            subs = self.app.expenses.get_subcategory_options(transport_id)
            self.assertEqual([o["label"] for o in subs], ["Fuel"])

            # 2. Rename to duplicate category name -> error dialog shown
            with patch.object(td_mod, "ask_text", return_value="Food"):
                dlg._rename_category()
            self.assertEqual(len(errors), 1)

            # 3. Rename Transport -> Commute succeeds
            with patch.object(td_mod, "ask_text", return_value="Commute"):
                dlg._rename_category()
            self.assertIn("Commute", dict(self.app.expenses.get_form_data()["categories"]).values())

            # 4. Delete in-use category (Food) -> blocked with error message
            dlg._select_category(c1)
            with patch.object(td_mod, "ask_confirm", return_value=True):
                dlg._delete_category()
            self.assertEqual(len(errors), 2)
            self.assertIn(c1, dict(self.app.expenses.get_form_data()["categories"]))

            # 5. Delete in-use subcategory (Groceries) -> blocked with error message
            dlg._select_subcategory(s1)
            with patch.object(td_mod, "ask_confirm", return_value=True):
                dlg._delete_subcategory()
            self.assertEqual(len(errors), 3)

            # 6. Delete unused subcategory (Fuel) & unused category (Commute) -> succeeds
            dlg._select_category(transport_id)
            with patch.object(td_mod, "ask_confirm", return_value=True):
                dlg._delete_subcategory()
            self.assertEqual(self.app.expenses.get_subcategory_options(transport_id), [])
            with patch.object(td_mod, "ask_confirm", return_value=True):
                dlg._delete_category()
            self.assertNotIn(transport_id, dict(self.app.expenses.get_form_data()["categories"]))

        # Closing after changes notifies once and invokes on_close(True)
        notified: list[int] = []
        self.app.notifier.subscribe(lambda: notified.append(1))
        dlg._cancel()
        self.assertEqual(len(notified), 1)
        self.assertEqual(closed_flags, [True])

    def test_manage_categories_no_change_skips_notify_on_close(self):
        closed_flags: list[bool] = []
        notified: list[int] = []
        self.app.notifier.subscribe(lambda: notified.append(1))

        dlg = ManageCategoriesDialog(self.root, self.app, on_close=closed_flags.append)
        dlg._cancel()
        self.assertEqual(notified, [])
        self.assertEqual(closed_flags, [False])

    def test_manage_sources_add_rename_delete_and_in_use_errors(self):
        src_used = self.app.db.add_source("Salary")
        self.app.db.add_income(date.today().isoformat(), src_used, 1000.0, self.wallet_id)

        closed_flags: list[bool] = []
        dlg = ManageSourcesDialog(
            self.root, self.app, initial_source_id=src_used,
            on_close=closed_flags.append,
        )
        self.addCleanup(lambda: dlg.winfo_exists() and dlg.destroy())

        errors: list[str] = []
        with patch.object(td_mod, "show_message",
                          lambda _p, msg, *_a, **_kw: errors.append(msg)):
            # 1. Add source
            with patch.object(td_mod, "ask_text", return_value="Bonus"):
                dlg._add_source()
            sources = dict(self.app.income.get_form_data()["sources"])
            self.assertIn("Bonus", sources.values())
            bonus_id = next(sid for sid, n in sources.items() if n == "Bonus")

            # 2. Duplicate rename rejected
            with patch.object(td_mod, "ask_text", return_value="Salary"):
                dlg._rename_source()
            self.assertEqual(len(errors), 1)

            # 3. Valid rename
            with patch.object(td_mod, "ask_text", return_value="Freelance"):
                dlg._rename_source()
            self.assertEqual(
                dict(self.app.income.get_form_data()["sources"])[bonus_id], "Freelance"
            )

            # 4. Deleting in-use source (Salary) fails with error
            dlg._select_source(src_used)
            with patch.object(td_mod, "ask_confirm", return_value=True):
                dlg._delete_source()
            self.assertEqual(len(errors), 2)
            self.assertIn(src_used, dict(self.app.income.get_form_data()["sources"]))

            # 5. Deleting unused source (Freelance) succeeds
            dlg._select_source(bonus_id)
            with patch.object(td_mod, "ask_confirm", return_value=True):
                dlg._delete_source()
            self.assertNotIn(bonus_id, dict(self.app.income.get_form_data()["sources"]))

        notified: list[int] = []
        self.app.notifier.subscribe(lambda: notified.append(1))
        dlg._cancel()
        self.assertEqual(len(notified), 1)
        self.assertEqual(closed_flags, [True])

    def test_expense_and_income_forms_decluttered_and_preserve_selection_on_close(self):
        c1 = self.app.db.add_category("Housing")
        s1 = self.app.db.add_subcategory(c1, "Rent")
        c2 = self.app.db.add_category("Food")
        s2 = self.app.db.add_subcategory(c2, "Cafe")
        src1 = self.app.db.add_source("Salary")
        src2 = self.app.db.add_source("Dividends")

        exp_view = ExpenseView(self.root, self.app)
        self.addCleanup(exp_view.destroy)
        inc_view = IncomeView(self.root, self.app)
        self.addCleanup(inc_view.destroy)

        # ExpenseView: no +, ✎, ✕ buttons in cat_frame or sub_frame; single Manage… button
        cat_children = exp_view.cat_frame.winfo_children()
        sub_children = exp_view.sub_frame.winfo_children()
        self.assertEqual(len(cat_children), 1)
        self.assertIs(cat_children[0], exp_view.cat_box)
        self.assertEqual(len(sub_children), 2)
        self.assertIs(sub_children[0], exp_view.sub_box)
        self.assertIs(sub_children[1], exp_view.manage_categories_btn)
        for btn_text in ("+", "✎", "✕"):
            self.assertFalse(any(
                isinstance(w, ctk.CTkButton) and w.cget("text") == btn_text
                for w in (*cat_children, *sub_children)
            ))

        # IncomeView: no +, ✎, ✕ buttons in source_frame; single Manage… button
        src_children = inc_view.source_frame.winfo_children()
        self.assertEqual(len(src_children), 2)
        self.assertIs(src_children[0], inc_view.source_box)
        self.assertIs(src_children[1], inc_view.manage_sources_btn)
        for btn_text in ("+", "✎", "✕"):
            self.assertFalse(any(
                isinstance(w, ctk.CTkButton) and w.cget("text") == btn_text
                for w in src_children
            ))

        # Select Food / Cafe, open ManageCategoriesDialog, add another category, close -> Food / Cafe preserved
        exp_view._load_categories(select_id=c2, select_sub_id=s2)
        self.assertEqual(exp_view.cat_box.get(), "Food")
        self.assertEqual(exp_view.sub_box.get(), "Cafe")

        created_dialogs: list[ManageCategoriesDialog] = []
        orig_present = ManageCategoriesDialog.present

        def capture_cat(dlg_self):
            created_dialogs.append(dlg_self)

        with patch.object(ManageCategoriesDialog, "present", capture_cat):
            exp_view._open_manage_categories()
        self.assertEqual(len(created_dialogs), 1)
        cat_dlg = created_dialogs[0]
        with patch.object(td_mod, "ask_text", return_value="Travel"), \
             patch.object(td_mod, "ask_new_subcategory", return_value=None):
            cat_dlg._add_category()
        cat_dlg._cancel()
        self.assertEqual(exp_view.cat_box.get(), "Food")
        self.assertEqual(exp_view.sub_box.get(), "Cafe")
        self.assertIn("Travel", exp_view.cat_box.cget("values"))
        self.assertIsNotNone(orig_present)

        # Select Dividends, open ManageSourcesDialog, add another source, close -> Dividends preserved
        inc_view._load_sources(select_id=src2)
        self.assertEqual(inc_view.source_box.get(), "Dividends")

        src_dialogs: list[ManageSourcesDialog] = []
        with patch.object(ManageSourcesDialog, "present", lambda d: src_dialogs.append(d)):
            inc_view._open_manage_sources()
        self.assertEqual(len(src_dialogs), 1)
        src_dlg = src_dialogs[0]
        with patch.object(td_mod, "ask_text", return_value="Gift"):
            src_dlg._add_source()
        src_dlg._cancel()
        self.assertEqual(inc_view.source_box.get(), "Dividends")
        self.assertIn("Gift", inc_view.source_box.cget("values"))
        self.assertNotEqual(c1, c2)
        self.assertNotEqual(s1, s2)
        self.assertNotEqual(src1, src2)

    def test_dialogs_layout_zero_violations_in_el_en_and_dark_light(self):
        c1 = self.app.db.add_category("Στέγαση")
        self.app.db.add_subcategory(c1, "Ενοίκιο", fixed_price=500.0)
        self.app.db.add_source("Μισθός")

        violations: list[str] = []
        for mode in ("dark", "light"):
            theme.apply(mode)
            for lang in ("el", "en"):
                i18n.set_language(lang)
                for tag, factory in (
                    ("ManageCategories", lambda: ManageCategoriesDialog(self.root, self.app)),
                    ("ManageSources", lambda: ManageSourcesDialog(self.root, self.app)),
                ):
                    dlg = factory()
                    try:
                        dlg.deiconify()
                        violations.extend(
                            collect_layout_violations(dlg, label=f"{mode}:{lang}:{tag}")
                        )
                    finally:
                        dlg.destroy()
        theme.apply("dark")
        self.assertEqual(
            violations, [],
            "Taxonomy dialog layout violations:\n" + "\n".join(violations),
        )


if __name__ == "__main__":
    unittest.main(verbosity=2)
