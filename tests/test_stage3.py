"""Tests for Pillow icons and clickable rail, Ctrl+N quick-add with last-used defaults, and 14-day upcoming recurring projection."""
from __future__ import annotations

import ast
import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock

from datetime import date
import shutil
from controller.app_controller import AppController
from model.database import Database, next_occurrence, to_cents
from services import i18n
from view import icons, theme
from view.main_window import MainWindow, NAV_ICONS, NAV_ITEMS, RAIL_W
from view.shortcuts import build_registry, keycode_combo, nav_combo, tk_sequences
from view.widgets import history_tree
from tests.profile_fixtures import (
    WALLET_CREDIT, WALLET_EXTRA, WALLET_OTHER, WALLET_PRIMARY, WALLET_SECONDARY,
    seed_profile,
)

def _safe_destroy_root(win) -> None:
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


PROJECT_ROOT = Path(__file__).resolve().parent.parent


class Stage3IconsAndRailTests(unittest.TestCase):
    def setUp(self) -> None:
        self._prev_lang = i18n.get_language()
        self.addCleanup(i18n.set_language, self._prev_lang)

    def test_icons_module_is_tk_free(self):
        path = PROJECT_ROOT / "view" / "icons.py"
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        imported: set[str] = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                imported.update(alias.name.split(".")[0] for alias in node.names)
            elif isinstance(node, ast.ImportFrom) and node.module:
                imported.add(node.module.split(".")[0])
        self.assertNotIn("tkinter", imported)
        self.assertNotIn("customtkinter", imported)

    def test_every_nav_item_and_rail_action_renders_non_empty_rgba_icon(self):
        self.assertTrue(all(len(item) == 3 for item in NAV_ITEMS))  # 3-tuple contract kept
        nav_keys = [key for key, _, _ in NAV_ITEMS]
        self.assertEqual(set(nav_keys), set(NAV_ICONS.keys()))

        for name in (*NAV_ICONS.values(), "backup", "excel"):
            dark_img = icons.draw(name, "#e6e8ee")
            light_img = icons.draw(name, "#1f2937")
            self.assertEqual(dark_img.mode, "RGBA", name)
            self.assertEqual(dark_img.size, (96, 96), name)
            alpha = dark_img.getchannel("A")
            self.assertIsNotNone(alpha.getbbox(), f"Icon {name!r} has empty alpha")
            self.assertNotEqual(dark_img.tobytes(), light_img.tobytes(), name)

        self.assertNotIn("dot", icons.ICON_DRAWERS)
        with self.assertRaises(KeyError):
            icons.draw("unknown_icon_name", "#ffffff")

    def test_nav_combo_matches_shortcut_registry(self):
        reg = build_registry(MagicMock(), NAV_ITEMS)
        for idx, (_key, _label, _cls) in enumerate(NAV_ITEMS, start=1):
            combo = nav_combo(idx)
            self.assertIn(combo, reg.all_combos())

    def test_clickable_rail_switches_tabs_updates_tooltips_and_aligns_sidebar_footer(self):
        with tempfile.TemporaryDirectory(prefix="finance_m3_rail_") as folder:
            app = AppController(Path(folder) / "rail.db")
            app.db.set_settings({"language": "en", "sidebar_collapsed": "true"})
            i18n.set_language("en")
            try:
                theme.apply("dark")
                win = MainWindow(app)
                win.withdraw()
            except Exception as error:
                raise unittest.SkipTest(f"Tk display unavailable: {error}")

            try:
                self.assertEqual(RAIL_W, 56)
                self.assertTrue(win._sidebar_state.collapsed)
                self.assertEqual(set(win._rail_buttons.keys()), {k for k, _, _ in NAV_ITEMS})
                self.assertFalse(hasattr(win, "_rail_debt_btn"))

                # Tooltips are right-sided and display "Name · Ctrl+N"
                self.assertEqual(win._rail_tooltips["income"].side, "right")
                self.assertEqual(win._rail_tooltips["income"].text, "Income · Ctrl+2")
                self.assertEqual(win._rail_tooltips["backup"].text, "Backups · Ctrl+Shift+B")
                self.assertEqual(
                    win._rail_tooltips["excel"].text, "Export to Excel (full history)"
                )

                # Clicking a rail button switches active view and highlights that rail button
                win._rail_buttons["stats"].invoke()
                self.assertEqual(win._current, "stats")
                self.assertEqual(win._rail_buttons["stats"].cget("fg_color"), theme.NAV_ACTIVE)
                self.assertEqual(win._rail_buttons["dashboard"].cget("fg_color"), "transparent")

                # Open sidebar: Backup & Excel buttons use anchor="w" and 20x20 icons like nav tabs
                win.toggle_sidebar()
                self.assertFalse(win._sidebar_state.collapsed)
                self.assertEqual(win._sb_backup_btn.cget("anchor"), "w")
                self.assertEqual(win._sb_excel_btn.cget("anchor"), "w")
                self.assertEqual(win._sb_backup_img._size, (20, 20))
                self.assertEqual(win._sb_excel_img._size, (20, 20))

                # Dark -> Light rebuild with open sidebar never raises Canvas.focus TclError
                app.db.set_settings({"theme": "light"})
                win._rebuild_ui_now()
                self.assertEqual(theme.CURRENT_MODE, "light")
                app.db.set_settings({"theme": "dark"})
                win._rebuild_ui_now()
                self.assertEqual(theme.CURRENT_MODE, "dark")

                win.toggle_sidebar()
                self.assertTrue(win._sidebar_state.collapsed)
            finally:
                _safe_destroy_root(win)

    def test_safe_focus_guards_destroyed_tk_canvas_focus_and_transfer_actions_never_overlap_amount(self):
        import tkinter as tk
        import customtkinter as ctk
        from view.transfer_view import TransferView
        from view.widgets.utils import install_safe_focus

        install_safe_focus()
        try:
            theme.apply("dark")
            root = ctk.CTk()
            root.geometry("1100x760")
        except Exception as error:
            raise unittest.SkipTest(f"Tk display unavailable: {error}")

        try:
            # 1. Destroyed tk.Canvas.focus must return None without raising TclError
            canvas = tk.Canvas(root)
            canvas.pack()
            root.update_idletasks()
            canvas.destroy()
            self.assertIsNone(canvas.focus())
            self.assertIsNone(canvas.focus(""))

            # 2. TransferView with hidden comment column: floating _actions never overlap 'amount'
            with tempfile.TemporaryDirectory(prefix="finance_tr_overlap_") as folder:
                app = AppController(Path(folder) / "tr.db")
                w1 = app.db.add_wallet("Checking")
                w2 = app.db.add_wallet("Savings")
                tid = app.db.add_transfer("2026-12-08", w1, w2, 1234.56, comment="")
                tv = TransferView(root, app)
                tv.pack(fill="both", expand=True)
                tv.refresh_now()
                root.update_idletasks()
                root.update()

                self.assertNotIn("comment", tv.history.tree.cget("displaycolumns"))
                tv.history.highlight(tid)
                root.update_idletasks()
                root.update()
                tv.history._place_actions()
                root.update_idletasks()

                amt_box = tv.history.tree.bbox(str(tid), "amount")
                act_box = tv.history.tree.bbox(str(tid), "_actions")
                self.assertTrue(amt_box, "Expected visible bbox for amount cell")
                self.assertTrue(act_box, "Expected visible bbox for _actions cell")
                amt_right = amt_box[0] + amt_box[2]
                actions_left = tv.history._actions.winfo_x()
                self.assertGreaterEqual(
                    actions_left, amt_right,
                    f"Floating action buttons (x={actions_left}) overlapped amount cell (right={amt_right})",
                )
        finally:
            _safe_destroy_root(root)


class Stage3QuickAddAndLastUsedTests(unittest.TestCase):
    CTRL = 0x4

    def setUp(self) -> None:
        self._prev_lang = i18n.get_language()
        self.addCleanup(i18n.set_language, self._prev_lang)
        self.temp = tempfile.TemporaryDirectory(prefix="finance_m4_")
        self.addCleanup(self.temp.cleanup)
        self.app = AppController(Path(self.temp.name) / "m4.db")
        self.subs = seed_profile(self.app.db)

    def test_ctrl_n_greek_nu_and_windows_keycode_78(self):
        seqs = tk_sequences("Ctrl+N")
        self.assertIn("<Control-n>", seqs)
        self.assertIn("<Control-N>", seqs)
        self.assertIn("<Control-Greek_nu>", seqs)
        self.assertIn("<Control-Greek_NU>", seqs)
        self.assertEqual(keycode_combo(78, self.CTRL), "Ctrl+N")

        actions = MagicMock()
        reg = build_registry(actions, NAV_ITEMS)
        self.assertIn("Ctrl+N", reg.all_combos())
        # Text-editing shortcuts remain untouched
        for letter in "CVXAZ":
            self.assertIsNone(keycode_combo(ord(letter), self.CTRL))
        # Modal dialog blocks Ctrl+N
        self.assertIsNone(reg.dispatch(reg.find("Ctrl+N"), None, True))
        actions.shortcut_quick_add.assert_not_called()
        # Normal state dispatches Ctrl+N (including Windows keycode 78 fallback)
        self.assertEqual(reg.dispatch_keycode(78, self.CTRL, None, False, windows=True), "break")
        actions.shortcut_quick_add.assert_called_once()

    def test_last_used_expense_and_income_persist_validate_and_skip_edits(self):
        sources = {r["name"]: r["id"] for r in self.app.db.get_sources()}
        cat_a, sub_1 = self.subs["Item 1"]   # free amount
        cat_b, sub_9 = self.subs["Item 9"]   # free amount under Category B

        # Save a new expense -> remembers category, subcategory, and wallet
        res_e = self.app.expenses.save_expense(
            "07/12/2026", cat_b, sub_9, WALLET_SECONDARY,
            amount_text="12,50", confirm_negative=True,
        )
        self.assertTrue(res_e.ok, res_e.message)
        exp_id = res_e.data
        self.assertEqual(
            self.app.expenses.get_last_defaults(),
            {"payment_method": WALLET_SECONDARY, "category_id": cat_b, "subcategory_id": sub_9},
        )

        # Editing an existing expense does NOT overwrite last-used defaults
        edit_e = self.app.expenses.save_expense(
            "07/12/2026", cat_a, sub_1, WALLET_PRIMARY,
            amount_text="9,00", expense_id=exp_id, confirm_negative=True,
        )
        self.assertTrue(edit_e.ok, edit_e.message)
        self.assertEqual(
            self.app.expenses.get_last_defaults(),
            {"payment_method": WALLET_SECONDARY, "category_id": cat_b, "subcategory_id": sub_9},
        )

        # Save a new income -> remembers source and wallet; edit does not overwrite
        res_i = self.app.income.save(
            "07/12/2026", sources["Source B"], "150,00", WALLET_EXTRA,
        )
        self.assertTrue(res_i.ok, res_i.message)
        inc_id = res_i.data
        self.assertEqual(
            self.app.income.get_last_defaults(),
            {"money_type": WALLET_EXTRA, "source_id": sources["Source B"]},
        )
        edit_i = self.app.income.save(
            "07/12/2026", sources["Source A"], "160,00", WALLET_PRIMARY,
            income_id=inc_id, confirm_negative=True,
        )
        self.assertTrue(edit_i.ok, edit_i.message)
        self.assertEqual(
            self.app.income.get_last_defaults(),
            {"money_type": WALLET_EXTRA, "source_id": sources["Source B"]},
        )

        # Invalid/stale stored IDs fall back gracefully to first valid options
        self.app.db.set_settings({
            "last_expense_wallet": "nonexistent_wallet",
            "last_expense_category": "999999",
            "last_expense_subcategory": "999999",
            "last_income_wallet": "nonexistent_wallet",
            "last_income_source": "999999",
        })
        exp_fallback = self.app.expenses.get_last_defaults()
        self.assertEqual(
            exp_fallback["payment_method"],
            self.app.expenses.get_form_data()["payment_methods"][0][0],
        )
        self.assertEqual(
            exp_fallback["category_id"],
            self.app.expenses.get_form_data()["categories"][0][0],
        )
        self.assertIsNotNone(exp_fallback["subcategory_id"])

        inc_fallback = self.app.income.get_last_defaults()
        self.assertEqual(
            inc_fallback["money_type"],
            self.app.income.get_form_data()["money_types"][0][0],
        )
        self.assertEqual(
            inc_fallback["source_id"],
            self.app.income.get_form_data()["sources"][0][0],
        )

    def test_ctrl_n_opens_expenses_preselects_last_used_and_preserves_edit_mode(self):
        cat_b, sub_9 = self.subs["Item 9"]
        res = self.app.expenses.save_expense(
            "07/12/2026", cat_b, sub_9, WALLET_SECONDARY,
            amount_text="20,00", confirm_negative=True,
        )
        self.assertTrue(res.ok, res.message)
        saved_id = res.data

        i18n.set_language("en")
        try:
            theme.apply("dark")
            win = MainWindow(self.app)
            win.withdraw()
        except Exception as error:
            raise unittest.SkipTest(f"Tk display unavailable: {error}")

        try:
            self.assertEqual(win._current, "dashboard")
            win.shortcut_quick_add()
            self.assertEqual(win._current, "expenses")

            exp_view = win._views["expenses"]
            self.assertEqual(exp_view.cat_box.get(), "Category B")
            self.assertEqual(exp_view.sub_box.get(), "Item 9")
            self.assertEqual(exp_view.method_picker.get(), WALLET_SECONDARY)
            self.assertIsNotNone(exp_view._amount)

            # Entering edit mode and invoking Ctrl+N from another tab never wipes edit state
            exp_view._start_edit(saved_id)
            self.assertEqual(exp_view._editing_id, saved_id)
            win.show_view("income")
            win.shortcut_quick_add()
            self.assertEqual(win._current, "expenses")
            self.assertEqual(exp_view._editing_id, saved_id)
            self.assertEqual(exp_view._amount.get(), "20,00")
        finally:
            _safe_destroy_root(win)


class Stage3UpcomingRecurringTests(unittest.TestCase):
    def setUp(self) -> None:
        self._prev_lang = i18n.get_language()
        self.addCleanup(i18n.set_language, self._prev_lang)
        self.temp = tempfile.TemporaryDirectory(prefix="finance_m5_")
        self.addCleanup(self.temp.cleanup)
        self.db_path = Path(self.temp.name) / "m5.db"
        self.app = AppController(self.db_path)
        self.subs = seed_profile(self.app.db)

    def test_next_occurrence_clamps_month_end_and_advances_weekly(self):
        # Jan 31 -> Feb 28 (non-leap) and Feb 29 (leap year) -> Mar 31
        start = date(2026, 1, 31)
        feb_2026 = next_occurrence(date(2026, 1, 31), start, "monthly")
        self.assertEqual(feb_2026, date(2026, 2, 28))
        mar_2026 = next_occurrence(feb_2026, start, "monthly")
        self.assertEqual(mar_2026, date(2026, 3, 31))

        leap_start = date(2028, 1, 31)
        feb_2028 = next_occurrence(date(2028, 1, 31), leap_start, "monthly")
        self.assertEqual(feb_2028, date(2028, 2, 29))

        # Weekly
        self.assertEqual(
            next_occurrence(date(2026, 12, 7), date(2026, 12, 7), "weekly"),
            date(2026, 12, 14),
        )

    def test_upcoming_projection_matches_actual_generate_due_invariant(self):
        """Invariant: projected_net_cents for today+14 equals actual net_available
        after running generate_due_recurring(today+14) on an identical DB copy."""
        sources = {r["name"]: r["id"] for r in self.app.db.get_sources()}
        cat_fixed, sub_fixed = self.subs["Item 4"]   # fixed price 7.50
        cat_free, sub_free = self.subs["Item 2"]     # free amount
        cat_dbl, sub_dbl = self.subs["Item 3"]       # double allocation -> WALLET_EXTRA

        # Seed initial balances (including tracked, excluded-from-net, and debt surplus)
        self.app.db.add_income("2026-11-25", sources["Source A"], 500.0, WALLET_PRIMARY)
        self.app.db.add_debt_repayment("2026-11-26", 10.0, WALLET_SECONDARY, allow_surplus=True)

        # 1. Overdue weekly fixed-price expense on primary wallet (due 2026-12-07 -> 07, 14, 21)
        self.app.db.add_recurring({
            "kind": "expense", "frequency": "weekly",
            "start_date": "2026-12-07", "end_date": None, "next_due_date": "2026-12-07",
            "active": 1, "wallet_id": WALLET_PRIMARY, "source_id": None,
            "category_id": cat_fixed, "subcategory_id": sub_fixed,
            "amount": None, "quantity": 2, "additional_amount": 0,
            "additional_wallet_id": None, "comment": "Fixed x2",
        })
        # 1b. Invalid free-amount rule with amount=None (must be skipped safely by both)
        self.app.db.add_recurring({
            "kind": "expense", "frequency": "weekly",
            "start_date": "2026-12-08", "end_date": None, "next_due_date": "2026-12-08",
            "active": 1, "wallet_id": WALLET_PRIMARY, "source_id": None,
            "category_id": cat_free, "subcategory_id": sub_free,
            "amount": None, "quantity": None, "additional_amount": 0,
            "additional_wallet_id": None, "comment": "Invalid free amount",
        })
        # 2. Weekly income with end_date cutting off third occurrence (due 09, 16; end 18)
        self.app.db.add_recurring({
            "kind": "income", "frequency": "weekly",
            "start_date": "2026-12-09", "end_date": "2026-12-18", "next_due_date": "2026-12-09",
            "active": 1, "wallet_id": WALLET_SECONDARY, "source_id": sources["Source B"],
            "category_id": None, "subcategory_id": None,
            "amount": 12000, "quantity": None, "additional_amount": 0,
            "additional_wallet_id": None, "comment": None,
        })
        # 3. Double expense (primary on WALLET_PRIMARY + additional on WALLET_EXTRA excluded from net!)
        self.app.db.add_recurring({
            "kind": "expense", "frequency": "monthly",
            "start_date": "2026-12-12", "end_date": None, "next_due_date": "2026-12-12",
            "active": 1, "wallet_id": WALLET_PRIMARY, "source_id": None,
            "category_id": cat_dbl, "subcategory_id": sub_dbl,
            "amount": 3000, "quantity": None, "additional_amount": 1500,
            "additional_wallet_id": WALLET_EXTRA, "comment": "Double",
        })
        # 4. Expense on debt_source wallet (crosses from -10€ surplus into +15€ debt!)
        self.app.db.add_recurring({
            "kind": "expense", "frequency": "monthly",
            "start_date": "2026-12-15", "end_date": None, "next_due_date": "2026-12-15",
            "active": 1, "wallet_id": WALLET_CREDIT, "source_id": None,
            "category_id": cat_free, "subcategory_id": sub_free,
            "amount": 2500, "quantity": None, "additional_amount": 0,
            "additional_wallet_id": None, "comment": "Credit charge",
        })
        # 5. Expense on untracked wallet (WALLET_OTHER: tracks_balance=False -> 0 net effect)
        self.app.db.add_recurring({
            "kind": "expense", "frequency": "monthly",
            "start_date": "2026-12-18", "end_date": None, "next_due_date": "2026-12-18",
            "active": 1, "wallet_id": WALLET_OTHER, "source_id": None,
            "category_id": cat_free, "subcategory_id": sub_free,
            "amount": 4000, "quantity": None, "additional_amount": 0,
            "additional_wallet_id": None, "comment": "Untracked",
        })
        # 6. Paused rule (must be ignored)
        self.app.db.add_recurring({
            "kind": "expense", "frequency": "weekly",
            "start_date": "2026-12-08", "end_date": None, "next_due_date": "2026-12-08",
            "active": 0, "wallet_id": WALLET_PRIMARY, "source_id": None,
            "category_id": cat_free, "subcategory_id": sub_free,
            "amount": 9900, "quantity": None, "additional_amount": 0,
            "additional_wallet_id": None, "comment": "Paused",
        })
        # 7. Beyond 14-day horizon (2026-12-22 > 2026-12-21 -> must be excluded)
        self.app.db.add_recurring({
            "kind": "income", "frequency": "monthly",
            "start_date": "2026-12-22", "end_date": None, "next_due_date": "2026-12-22",
            "active": 1, "wallet_id": WALLET_PRIMARY, "source_id": sources["Source A"],
            "category_id": None, "subcategory_id": None,
            "amount": 50000, "quantity": None, "additional_amount": 0,
            "additional_wallet_id": None, "comment": "Out of window",
        })

        projection = self.app.recurring.upcoming(days=14, today="2026-12-07")
        self.assertEqual(projection["horizon"], "2026-12-21")
        items = projection["items"]
        # Expected occurrences: Dec 07 (overdue), 09, 12, 14, 15, 16, 18, 21 -> 8 items
        self.assertEqual(len(items), 8)
        self.assertTrue(items[0]["overdue"])
        self.assertEqual(items[0]["date"], "2026-12-07")
        self.assertFalse(any(i["overdue"] for i in items[1:]))
        self.assertEqual(
            projection["current_net_cents"] + sum(i["net_effect_cents"] for i in items),
            projection["projected_net_cents"],
        )

        # Clone DB and actually generate due rules through 2026-12-21
        clone_path = Path(self.temp.name) / "clone.db"
        shutil.copy2(self.db_path, clone_path)
        clone_db = Database(clone_path)
        generated = clone_db.generate_due_recurring(today="2026-12-21")
        self.assertEqual(generated, 8)
        actual_net_cents = to_cents(clone_db.get_balances()["net_available"])
        self.assertEqual(projection["projected_net_cents"], actual_net_cents)

    def test_dashboard_upcoming_card_renders_items_overflow_and_empty_state(self):
        import customtkinter as ctk
        from view.dashboard_view import DashboardView

        i18n.set_language("en")
        try:
            theme.apply("dark")
            root = ctk.CTk()
            root.withdraw()
        except Exception as error:
            raise unittest.SkipTest(f"Tk display unavailable: {error}")

        try:
            view = DashboardView(root, self.app)
            view.refresh()

            def texts_in(widget) -> list[str]:
                out = []
                for child in widget.winfo_children():
                    if isinstance(child, ctk.CTkLabel):
                        out.append(str(child.cget("text")))
                    out.extend(texts_in(child))
                return out

            empty_texts = " | ".join(texts_in(view.upcoming_card))
            self.assertIn("Upcoming (14 days)", empty_texts)
            self.assertIn("No upcoming transactions", empty_texts)
            self.assertIn("Projected net", empty_texts)

            # Add two weekly rules producing > 6 occurrences within 14 days
            today_iso = date.today().isoformat()
            cat_id, sub_id = self.subs["Item 2"]
            for idx in range(3):
                self.app.db.add_recurring({
                    "kind": "expense", "frequency": "weekly",
                    "start_date": today_iso, "end_date": None, "next_due_date": today_iso,
                    "active": 1, "wallet_id": WALLET_PRIMARY, "source_id": None,
                    "category_id": cat_id, "subcategory_id": sub_id,
                    "amount": 1000 * (idx + 1), "quantity": None, "additional_amount": 0,
                    "additional_wallet_id": None, "comment": None,
                })
            view.refresh()
            populated_texts = " | ".join(texts_in(view.upcoming_card))
            self.assertIn("Item 2", populated_texts)
            self.assertIn("more", populated_texts)  # 9 occurrences -> 6 shown + "+3 more"
        finally:
            _safe_destroy_root(root)


if __name__ == "__main__":
    unittest.main(verbosity=2)
