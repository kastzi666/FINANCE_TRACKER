"""Tests for schema v2 migrations, subcategory budgets, CSV import pipeline, sidebar state, and keyboard shortcuts."""
from __future__ import annotations

import sqlite3
import tempfile
import unittest
from contextlib import closing
from unittest.mock import MagicMock, patch
from pathlib import Path

from controller.budget_controller import BudgetController
from controller.common import ChangeNotifier
from controller.expense_controller import ExpenseController
from controller.import_controller import ImportController
from model.database import Database
from tests.profile_fixtures import WALLET_EXTRA, WALLET_PRIMARY, seed_profile
from view.main_window import NAV_ITEMS
from view.shortcuts import build_registry, keycode_combo, tk_sequences
from types import SimpleNamespace

from view.debt_view import DebtView
from view.history_view import HistoryView
from view.settings_view import SettingsView, widget_is_inside
from view.sidebar_state import SidebarState
from view.stats_view import StatsView
from view.transfer_view import TransferView

def _tables(path: Path) -> set[str]:
    with closing(sqlite3.connect(path)) as conn:
        return {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}


class Stage2MigrationTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory(prefix="finance_stage2_mig_")
        self.addCleanup(self.temp.cleanup)
        self.path = Path(self.temp.name) / "mig.db"

    def test_fresh_database_has_subcategory_budgets(self):
        Database(self.path)
        self.assertIn("subcategory_budgets", _tables(self.path))

    def test_existing_database_migrates_with_backup_and_preserves_budgets(self):
        db = Database(self.path)
        subs = seed_profile(db)
        cat_id, _ = subs["Item 1"]
        db.set_category_budget(cat_id, 5000)
        backups_before = len(db.list_backups())
        with closing(sqlite3.connect(self.path)) as conn:      # simulate a pre-Stage-2 database
            conn.execute("DROP TABLE subcategory_budgets")
            conn.execute("PRAGMA user_version=1")
            conn.commit()

        migrated = Database(self.path)
        self.assertIn("subcategory_budgets", _tables(self.path))
        self.assertEqual(migrated.get_budget_limits()[0], {cat_id: 5000})
        backups_after = len(migrated.list_backups())
        self.assertGreater(backups_after, backups_before)

        again = Database(self.path)                              # idempotent: no new backup, no error
        self.assertEqual(len(again.list_backups()), backups_after)
        self.assertEqual(again.get_budget_limits()[0], {cat_id: 5000})


class Stage2BudgetTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory(prefix="finance_stage2_")
        self.addCleanup(self.temp.cleanup)
        self.db = Database(Path(self.temp.name) / "stage2.db")
        self.subs = seed_profile(self.db)
        self.cat_id = self.subs["Item 1"][0]
        self.budgets = BudgetController(self.db, ChangeNotifier())
        self.expenses = ExpenseController(self.db, ChangeNotifier())

    def _add(self, item: str, day: str, amount: float, additional: float = 0) -> None:
        cat_id, sub_id = self.subs[item]
        extra = {"additional_amount": additional, "additional_wallet_id": WALLET_EXTRA} if additional else {}
        self.db.add_expense(day, cat_id, sub_id, WALLET_PRIMARY, amount=amount, **extra)

    def _status(self, month="2026-10"):
        return {c["name"]: c for c in self.budgets.get_budget_status(month)}

    # ---------- budget cleanup ----------
    def test_deleting_subcategory_removes_its_budget(self):
        sub_id = self.subs["Item 2"][1]
        self.assertTrue(self.budgets.set_subcategory_limit(sub_id, "10").ok)
        self.db.delete_subcategory(sub_id)
        self.assertNotIn(sub_id, self.db.get_budget_limits()[1])

    def test_deleting_category_removes_subcategory_budgets(self):
        cat_id, sub_id = self.subs["Item 9"]
        self.assertTrue(self.budgets.set_subcategory_limit(sub_id, "10").ok)
        self.db.delete_category(cat_id)
        self.assertEqual(self.db.get_budget_limits()[1].get(sub_id), None)
        with self.db._conn() as c:
            self.assertEqual(c.execute("SELECT COUNT(*) FROM subcategory_budgets "
                                       "WHERE subcategory_id=?", (sub_id,)).fetchone()[0], 0)

    # ---------- limit validation ----------
    def test_set_subcategory_limit_validation(self):
        sub_id = self.subs["Item 1"][1]
        for bad in ("0", "-5", "abc", ""):
            with self.subTest(bad=bad):
                self.assertFalse(self.budgets.set_subcategory_limit(sub_id, bad).ok)
        self.assertFalse(self.budgets.set_subcategory_limit(999999, "5").ok)
        self.assertTrue(self.budgets.set_subcategory_limit(sub_id, "7,50").ok)
        self.assertEqual(self.db.get_budget_limits()[1], {sub_id: 750})
        self.assertTrue(self.budgets.clear_subcategory_limit(sub_id).ok)
        self.assertEqual(self.db.get_budget_limits()[1], {})

    # ---------- budget status ----------
    def test_status_uses_effective_amounts_including_double_allocation(self):
        self._add("Item 1", "2026-10-05", 10)
        self._add("Item 3", "2026-10-06", 10, additional=5)      # double: effective 15
        self._add("Item 1", "2026-11-02", 100)                   # other month
        cat_id, item1 = self.subs["Item 1"]
        item3 = self.subs["Item 3"][1]
        self.db.set_category_budget(cat_id, 3000)
        self.budgets.set_subcategory_limit(item1, "8")
        self.budgets.set_subcategory_limit(item3, "20")

        cat = self._status()["Category A"]
        self.assertEqual((cat["limit_cents"], cat["spent_cents"]), (3000, 2500))
        self.assertEqual((cat["remaining_cents"], cat["overspend_cents"]), (500, 0))
        self.assertAlmostEqual(cat["ratio"], 2500 / 3000)
        kids = {s["name"]: s for s in cat["subcategories"]}
        self.assertEqual((kids["Item 1"]["spent_cents"], kids["Item 1"]["overspend_cents"]), (1000, 200))
        self.assertEqual((kids["Item 3"]["spent_cents"], kids["Item 3"]["remaining_cents"]), (1500, 500))
        self.assertFalse(kids["Item 2"]["has_limit"])
        self.assertEqual(kids["Item 2"]["spent_cents"], 0)
        self.assertIsNone(kids["Item 2"]["ratio"])
        self.assertFalse(self._status()["Category B"]["has_limit"])
        # same calculation as the category budgets used by the Overview mini-bars
        legacy = {b["category_id"]: b for b in self.db.get_category_budgets("2026-10")}
        self.assertEqual(legacy[cat_id]["spent_cents"], cat["spent_cents"])

    def test_sum_exceeds_category_warning(self):
        cat_id, item1 = self.subs["Item 1"]
        item2, item3 = self.subs["Item 2"][1], self.subs["Item 3"][1]
        self.assertFalse(self.budgets.subcategory_limits_sum_exceeds_category(cat_id))   # no limits
        self.db.set_category_budget(cat_id, 3000)
        self.budgets.set_subcategory_limit(item1, "8")
        self.budgets.set_subcategory_limit(item3, "20")
        self.assertFalse(self.budgets.subcategory_limits_sum_exceeds_category(cat_id))   # 28 <= 30
        self.budgets.set_subcategory_limit(item2, "5")
        self.assertTrue(self.budgets.subcategory_limits_sum_exceeds_category(cat_id))    # 33 > 30
        self.budgets.clear_subcategory_limit(item2)
        self.assertFalse(self.budgets.subcategory_limits_sum_exceeds_category(cat_id))

    # ---------- expense save is never blocked ----------
    def _save(self, amount: str, day="2026-10-10", check=True):
        cat_id, sub_id = self.subs["Item 1"]
        return self.expenses.save_expense(day, cat_id, sub_id, WALLET_PRIMARY, amount_text=amount,
                                          confirm_negative=True, check_budgets=check)

    def test_save_expense_returns_exact_overspend_and_never_blocks(self):
        cat_id, item1 = self.subs["Item 1"]
        self.db.set_category_budget(cat_id, 1200)
        self.budgets.set_subcategory_limit(item1, "8")

        first = self._save("10")
        self.assertTrue(first.ok, first.message)
        self.assertEqual([(i["scope"], i["overspend_cents"]) for i in first.info["items"]],
                         [("subcategory", 200)])
        self.assertEqual(first.info["text"], "Ξεπεράστηκε το όριο «Item 1»: +2,00 €")

        second = self._save("5")
        self.assertTrue(second.ok, second.message)
        self.assertEqual([(i["scope"], i["name"], i["overspend_cents"]) for i in second.info["items"]],
                         [("category", "Category A", 300), ("subcategory", "Item 1", 700)])
        self.assertIn("+3,00 €", second.info["text"])
        self.assertIsNotNone(self.db.get_expense(second.data))

    def test_no_notice_when_not_over_not_set_or_disabled(self):
        cat_id, item1 = self.subs["Item 1"]
        self.assertIsNone(self._save("10").info)                       # no limits set
        self.db.set_category_budget(cat_id, 100000)
        self.budgets.set_subcategory_limit(item1, "500")
        self.assertIsNone(self._save("10").info)                       # limits not exceeded
        self.budgets.set_subcategory_limit(item1, "1")
        self.assertIsNone(self._save("10", check=False).info)          # check disabled (recurring/import path)

    def test_notice_evaluates_the_expense_month_only(self):
        item1 = self.subs["Item 1"][1]
        self.budgets.set_subcategory_limit(item1, "8")
        self._add("Item 1", "2026-10-01", 50)                          # October already over
        result = self._save("5", day="2026-11-03")                     # November: 5 <= 8
        self.assertTrue(result.ok)
        self.assertIsNone(result.info)


class Stage2CsvTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory(prefix="finance_stage2_csv_")
        self.addCleanup(self.temp.cleanup)
        self.db = Database(Path(self.temp.name) / "csv.db")
        seed_profile(self.db)
        self.importer = ImportController(self.db, ChangeNotifier())

    def _plan(self, kind, rows, resolutions=None):
        indices = ({"date": 0, "amount": 1, "wallet": 2, "source": 3} if kind == "income" else
                   {"date": 0, "amount": 1, "wallet": 2, "category": 3, "subcategory": 4, "quantity": 5})
        parsed = self.importer.parse_rows(kind, rows, indices)
        return parsed, self.importer.build_plan(kind, parsed, resolutions or {})

    def _one(self, sql, args=()):
        with self.db._conn() as c:
            return c.execute(sql, args).fetchone()

    def _count(self, table):
        return self._one(f"SELECT COUNT(*) FROM {table}")[0]

    def _source_id(self, name):
        return self._one("SELECT id FROM sources WHERE name=?", (name,))[0]

    def _seed_income(self, date, cents, name="Source A"):
        sid = self._source_id(name)
        with self.db._conn() as c:
            c.execute("INSERT INTO income(date,source_id,amount,money_type) VALUES (?,?,?,?)",
                      (date, sid, cents, WALLET_PRIMARY))

    @staticmethod
    def _statuses(plan):
        return [r["status"] for r in plan["rows"]]

    # ---------- status classification ----------
    def test_income_status_classification(self):
        rows = [["05/10/2026", "10,00", "Account A", "Source A"],
                ["xx", "10", "Account A", "Source A"],               # bad date
                ["05/10/2026", "10", "Nope", "Source A"],            # unknown wallet
                ["05/10/2026", "10", "Credit account", "Source A"],  # debt source can't receive income
                ["05/10/2026", "10", "Account A", "Unknown src"]]    # unresolved source
        _, plan = self._plan("income", rows)
        self.assertEqual(self._statuses(plan), ["valid", "error", "error", "error", "error"])

    # ---------- duplicates ----------
    def test_duplicates_vs_db_and_within_file(self):
        self._seed_income("2026-10-05", 1000)
        rows = [["05/10/2026", "10,00", "Account A", "source a"],    # duplicate of DB (case-insensitive)
                ["06/10/2026", "10,00", "Account A", "Source A"],
                ["06/10/2026", "10.00", "Account A", "Source A"],    # duplicate inside the file
                ["06/10/2026", "11,00", "Account A", "Source A"]]
        _, plan = self._plan("income", rows)
        self.assertEqual(self._statuses(plan), ["duplicate", "valid", "duplicate", "valid"])
        self.assertNotEqual(plan["rows"][0]["reason"], plan["rows"][2]["reason"])

    def test_apply_respects_selection_and_reports_counts(self):
        self._seed_income("2026-10-05", 1000)
        rows = [["05/10/2026", "10,00", "Account A", "Source A"],    # 0 duplicate
                ["06/10/2026", "11,00", "Account A", "Source A"],    # 1 valid
                ["07/10/2026", "12,00", "Account A", "Source A"],    # 2 valid
                ["bad", "12,00", "Account A", "Source A"]]           # 3 error
        _, plan = self._plan("income", rows)
        backups = len(self.db.list_backups())
        result = self.importer.apply_plan(plan, {1, 2, 3})           # error row can't be included
        self.assertTrue(result.ok, result.message)
        self.assertEqual((result.data["imported"], result.data["skipped_duplicates"],
                          result.data["errors"]), (2, 1, 1))
        self.assertEqual(self._count("income"), 3)
        self.assertGreater(len(self.db.list_backups()), backups)
        # explicitly including a duplicate imports it
        again = self.importer.apply_plan(plan, {0})
        self.assertTrue(again.ok)
        self.assertEqual(self._count("income"), 4)

    # ---------- expenses ----------
    def test_expense_rules_fixed_price_and_category_mismatch(self):
        fixed = self._one("SELECT fixed_price_cents FROM subcategories WHERE name='Item 4'")[0]
        rows = [["05/10/2026", "12,00", "Account A", "Category A", "Item 1", ""],
                ["06/10/2026", "1", "Account A", "Category A", "Item 4", "2"],
                ["07/10/2026", "5", "Account A", "Category B", "Item 1", ""],   # wrong category
                ["08/10/2026", "5", "Account E", "Category A", "Item 1", ""]]   # wallet can't pay
        _, plan = self._plan("expense", rows)
        self.assertEqual(self._statuses(plan), ["valid", "valid", "error", "error"])
        self.assertTrue(self.importer.apply_plan(plan, {0, 1}).ok)
        self.assertEqual(self._one("SELECT amount FROM expenses WHERE date='2026-10-05'")[0], 1200)
        self.assertEqual(tuple(self._one("SELECT amount,quantity FROM expenses WHERE date='2026-10-06'")),
                         (fixed * 2, 2))

    # ---------- mapping step ----------
    def test_unknown_values_are_unique_and_resolved_once(self):
        rows = [["01/10/2026", "5", "Account A", "New Src"],
                ["02/10/2026", "6", "Account A", "new src"],
                ["03/10/2026", "7", "Account A", "Other"]]
        parsed, _ = self._plan("income", rows)
        self.assertEqual(list(self.importer.find_unknowns("income", parsed)["source"]),
                         ["new src", "other"])
        sources = self._count("sources")
        plan = self.importer.build_plan("income", parsed, {
            "source": {"new src": "new", "other": self._source_id("Source A")}})
        self.assertEqual(self._statuses(plan), ["valid"] * 3)
        self.assertTrue(self.importer.apply_plan(plan, {0, 1, 2}).ok)
        self.assertEqual(self._count("sources"), sources + 1)
        self.assertEqual(self._count("income"), 3)
        self.assertEqual(self._one("SELECT COUNT(*) FROM income WHERE source_id="
                                   "(SELECT id FROM sources WHERE name='New Src')")[0], 2)

    def test_new_subcategory_is_free_under_new_category(self):
        rows = [["01/10/2026", "9,50", "Account A", "Brand Cat", "Brand Sub", ""]]
        parsed, _ = self._plan("expense", rows)
        unknowns = self.importer.find_unknowns("expense", parsed)
        self.assertEqual((list(unknowns["category"]), list(unknowns["subcategory"])),
                         (["brand cat"], ["brand sub"]))
        plan = self.importer.build_plan("expense", parsed, {
            "category": {"brand cat": "new"}, "subcategory": {"brand sub": "new"}})
        self.assertTrue(self.importer.apply_plan(plan, {0}).ok)
        fixed, cat = self._one("SELECT s.fixed_price_cents,c.name FROM subcategories s "
                               "JOIN categories c ON c.id=s.category_id WHERE s.name='Brand Sub'")
        self.assertIsNone(fixed)
        self.assertEqual(cat, "Brand Cat")
        self.assertEqual(self._one("SELECT amount FROM expenses")[0], 950)

    def test_wallets_are_never_created(self):
        rows = [["01/10/2026", "5", "Ghost", "Source A"],
                ["02/10/2026", "6", "Account A", "Source A"]]
        parsed, plan = self._plan("income", rows)
        self.assertEqual(self.importer.find_unknowns("income", parsed)["wallet"], {"ghost": "Ghost"})
        self.assertEqual(self._statuses(plan), ["error", "valid"])
        wallets = self._count("wallets")
        skipped = self.importer.build_plan("income", parsed, {"wallet": {"ghost": None}})
        self.assertEqual(self._statuses(skipped), ["error", "valid"])
        self.assertTrue(self.importer.apply_plan(skipped, {0, 1}).ok)
        self.assertEqual(self._count("wallets"), wallets)
        mapped = self.importer.build_plan("income", parsed, {"wallet": {"ghost": WALLET_PRIMARY}})
        # row 1 was imported by the previous apply -> now a DB duplicate
        self.assertEqual(self._statuses(mapped), ["valid", "duplicate"])

    # ---------- atomicity ----------
    def test_failure_rolls_back_rows_and_new_entities(self):
        rows = [["01/10/2026", "5", "Account A", "Brand New"],
                ["02/10/2026", "6", "Account A", "Brand New"]]
        parsed, _ = self._plan("income", rows)
        plan = self.importer.build_plan("income", parsed, {"source": {"brand new": "new"}})
        sources, income = self._count("sources"), self._count("income")
        with patch.object(ImportController, "_insert_row", side_effect=[None, RuntimeError("boom")]):
            try:
                result = self.importer.apply_plan(plan, {0, 1})
            except RuntimeError:           # in case `safe` re-raises unexpected errors
                result = None
        if result is not None:
            self.assertFalse(result.ok)
        self.assertEqual((self._count("sources"), self._count("income")), (sources, income))


class _Clock:
    def __init__(self):
        self.jobs, self._n = {}, 0

    def schedule(self, ms, fn):
        self._n += 1
        self.jobs[self._n] = (ms, fn)
        return self._n

    def cancel(self, handle):
        self.jobs.pop(handle, None)

    def fire(self):
        jobs, self.jobs = self.jobs, {}
        for _ms, fn in jobs.values():
            fn()


class Stage2SidebarStateTests(unittest.TestCase):
    def _make(self, collapsed=True):
        self.saved, self.changes = [], []
        self.state = SidebarState(
            collapsed=collapsed, save=self.saved.append,
            on_change=lambda: self.changes.append(1))
        return self.state

    def test_toggle_flips_state_persists_and_notifies(self):
        s = self._make(collapsed=False)
        s.toggle()
        self.assertEqual((s.collapsed, self.saved, len(self.changes)), (True, [True], 1))
        s.toggle()
        self.assertEqual((s.collapsed, self.saved, len(self.changes)), (False, [True, False], 2))

    def test_set_collapsed_is_idempotent_when_unchanged(self):
        s = self._make(collapsed=True)
        s.set_collapsed(True)
        self.assertEqual((s.collapsed, self.saved, self.changes), (True, [], []))
        s.set_collapsed(False)
        self.assertEqual((s.collapsed, self.saved, len(self.changes)), (False, [False], 1))

    def test_no_hover_overlay_methods_remain(self):
        s = self._make(collapsed=True)
        for removed in ("overlay_visible", "hover_enter", "hover_leave", "tab_selected"):
            self.assertFalse(hasattr(s, removed), removed)


class Stage2ViewHookTests(unittest.TestCase):
    def test_widget_is_inside_walks_master_chain(self):
        root = SimpleNamespace(master=None)
        card = SimpleNamespace(master=root)
        entry = SimpleNamespace(master=card)
        other = SimpleNamespace(master=root)
        self.assertTrue(widget_is_inside(entry, card))
        self.assertTrue(widget_is_inside(card, card))
        self.assertFalse(widget_is_inside(other, card))
        self.assertFalse(widget_is_inside(None, card))

    def test_views_expose_shortcut_hooks(self):
        for name in ("shortcut_save", "shortcut_cancel", "shortcut_focus_search", "shortcut_export"):
            self.assertTrue(callable(getattr(HistoryView, name, None)), name)
        for cls, names in ((DebtView, ("shortcut_export", "shortcut_focus_search")),
                           (StatsView, ("shortcut_export", "shortcut_focus_search")),
                           (SettingsView, ("shortcut_save", "shortcut_cancel"))):
            for name in names:
                self.assertTrue(callable(getattr(cls, name, None)), f"{cls.__name__}.{name}")
        self.assertTrue(callable(getattr(TransferView, "_reset_form", None)))   # Esc / delete-while-editing

    def test_budget_dirty_detection(self):
        dirty = SettingsView._budget_dirty
        self.assertFalse(dirty("", None))
        self.assertFalse(dirty("30,00", 3000))
        self.assertTrue(dirty("31", 3000))
        self.assertTrue(dirty("abc", 3000))
        self.assertTrue(dirty("", 3000))


class Stage2ShortcutTests(unittest.TestCase):
    EXPECTED = ({f"Ctrl+{i}" for i in range(1, 8)} |
                {"Ctrl+N", "Ctrl+B", "Ctrl+S", "Ctrl+Enter", "Esc", "Ctrl+F", "Enter", "Delete",
                 "Ctrl+R", "Ctrl+E", "Ctrl+Shift+B", "F1", "Ctrl+/"})

    def setUp(self):
        self.actions = MagicMock()
        self.reg = build_registry(self.actions, NAV_ITEMS)

    def test_registry_covers_spec_with_labels_and_handlers(self):
        self.assertEqual(self.reg.all_combos(), self.EXPECTED)
        for e in self.reg.entries:
            self.assertTrue(callable(e.handler))
            self.assertTrue(any("\u0370" <= ch <= "\u03ff" for ch in e.label), e.label)   # Greek label

    def test_greek_layout_aliases_registered(self):
        seqs = self.reg.all_sequences()
        for letter, greek in {"S": "Greek_sigma", "B": "Greek_beta", "F": "Greek_phi",
                              "R": "Greek_rho", "E": "Greek_epsilon"}.items():
            self.assertIn(f"<Control-{greek}>", tk_sequences(f"Ctrl+{letter}"))
            self.assertIn(f"<Control-{greek}>", seqs)
        self.assertIn("<Control-Shift-Greek_BETA>", seqs)
        self.assertIn("<Control-Key-1>", seqs)

    def test_text_editing_shortcuts_never_bound(self):
        seqs = self.reg.all_sequences()
        for letter in "cvxaz":
            self.assertNotIn(f"<Control-{letter}>", seqs)
            self.assertNotIn(f"<Control-{letter.upper()}>", seqs)

    def test_plain_enter_delete_ignored_in_text_widgets(self):
        for combo in ("Enter", "Delete", "Ctrl+R"):
            for cls in ("Entry", "TEntry", "Text", "TCombobox", None):
                self.assertIsNone(self.reg.dispatch(self.reg.find(combo), cls, False))
        self.actions.shortcut_tree_action.assert_not_called()

    def test_tree_actions_dispatch_when_tree_focused(self):
        for combo, action in (("Enter", "edit"), ("Delete", "delete"), ("Ctrl+R", "repeat")):
            self.assertEqual(self.reg.dispatch(self.reg.find(combo), "Treeview", False), "break")
            self.actions.shortcut_tree_action.assert_called_with(action)

    def test_modal_open_blocks_all_but_esc_and_f1(self):
        for combo in ("Ctrl+B", "Ctrl+S", "Ctrl+E", "Ctrl+3", "Ctrl+Shift+B"):
            self.assertIsNone(self.reg.dispatch(self.reg.find(combo), "Treeview", True))
        self.assertEqual(self.reg.dispatch(self.reg.find("Esc"), None, True), "break")
        self.assertEqual(self.reg.dispatch(self.reg.find("F1"), None, True), "break")
        self.actions.shortcut_escape.assert_called_once()
        self.actions.show_shortcut_help.assert_called_once()
        self.actions.toggle_sidebar.assert_not_called()
        self.actions.shortcut_export.assert_not_called()

    CTRL, SHIFT, CAPS, ALT = 0x4, 0x1, 0x2, 0x20000

    def test_keycode_combo_separates_shift_and_ignores_others(self):
        self.assertEqual(keycode_combo(66, self.CTRL), "Ctrl+B")
        self.assertEqual(keycode_combo(66, self.CTRL | self.SHIFT), "Ctrl+Shift+B")
        self.assertEqual(keycode_combo(66, self.CTRL | self.CAPS), "Ctrl+B")          # CapsLock != Shift
        self.assertIsNone(keycode_combo(66, self.CTRL | self.ALT))                    # AltGr ignored
        self.assertIsNone(keycode_combo(66, 0))                                       # without Ctrl
        for letter in "CVXAZ":                                                        # never override text-editing
            self.assertIsNone(keycode_combo(ord(letter), self.CTRL))
        for code, combo in {83: "Ctrl+S", 70: "Ctrl+F", 82: "Ctrl+R", 69: "Ctrl+E"}.items():
            self.assertEqual(keycode_combo(code, self.CTRL), combo)

    def test_keycode_fallback_dispatch(self):
        r, a = self.reg, self.actions
        self.assertEqual(r.dispatch_keycode(66, self.CTRL, None, False, windows=True), "break")
        a.toggle_sidebar.assert_called_once()
        a.shortcut_backup.assert_not_called()
        self.assertEqual(r.dispatch_keycode(66, self.CTRL | self.SHIFT, None, False, windows=True), "break")
        a.shortcut_backup.assert_called_once()
        self.assertEqual(a.toggle_sidebar.call_count, 1)                              # Ctrl+Shift+B ≠ Ctrl+B
        self.assertIsNone(r.dispatch_keycode(83, self.CTRL | self.SHIFT, None, False, windows=True))   # unbound combo
        self.assertIsNone(r.dispatch_keycode(66, self.CTRL, None, False, windows=False))               # non-Windows
        self.assertIsNone(r.dispatch_keycode(66, self.CTRL, None, True, windows=True))                 # modal open
        self.assertIsNone(r.dispatch_keycode(82, self.CTRL, "Entry", False, windows=True))             # Ctrl+R requires Treeview
        self.assertEqual(r.dispatch_keycode(82, self.CTRL, "Treeview", False, windows=True), "break")
        a.shortcut_tree_action.assert_called_once_with("repeat")

    def test_keycode_handler_skips_events_handled_by_keysym_bindings(self):
        ctx = lambda: (None, False)
        ev = lambda keysym: SimpleNamespace(keysym=keysym, keycode=66, state=self.CTRL)
        for keysym in ("b", "B", "Greek_beta"):                                       # English layout / Linux keysym
            self.assertIsNone(self.reg._on_keycode(ev(keysym), ctx, windows=True))
        self.actions.toggle_sidebar.assert_not_called()
        self.assertEqual(self.reg._on_keycode(ev("??"), ctx, windows=True), "break")  # Greek layout on Windows
        self.actions.toggle_sidebar.assert_called_once()

    def test_keycode_binding_registered_only_on_windows(self):
        from unittest.mock import patch as _patch
        for platform, expected in (("win32", 1), ("linux", 0)):
            widget = MagicMock()
            with _patch("sys.platform", platform):
                self.reg.bind(widget, lambda: (None, False))
            seqs = [c.args[0] for c in widget.bind.call_args_list]
            self.assertEqual(seqs.count("<Control-Key>"), expected, platform)

    def test_navigation_follows_sidebar_order(self):
        for i, (key, _label, _cls) in enumerate(NAV_ITEMS, start=1):
            self.reg.dispatch(self.reg.find(f"Ctrl+{i}"), None, False)
            self.actions.show_view.assert_called_with(key)

    def test_help_popup_rows_come_from_registry(self):
        rows = self.reg.help_rows()
        self.assertEqual(len(rows), len([e for e in self.reg.entries if e.display]))
        self.assertTrue(all(keys and label for keys, label in rows))
        shown = " ".join(keys for keys, _ in rows)
        for token in ("Ctrl+1 … Ctrl+7", "Ctrl+B", "Ctrl+S", "Esc", "Ctrl+F", "Enter", "Delete",
                      "Ctrl+R", "Ctrl+E", "Ctrl+Shift+B", "F1"):
            self.assertIn(token, shown)


if __name__ == "__main__":
    unittest.main(verbosity=2)