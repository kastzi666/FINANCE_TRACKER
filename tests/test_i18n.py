"""Tests for M1 (i18n infrastructure, catalog integrity, safe DB seeding/restore)
and M2 (shell translation: sidebar, F1 shortcuts, Excel export, CSV round-trip, Settings, AST guard)."""
from __future__ import annotations

import ast
from contextlib import closing
import sqlite3
import string
import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock

from openpyxl import load_workbook

from controller.app_controller import AppController
from model import constants as C
from model.database import Database
from services import i18n
from services.exporter import TYPE_EXPENSE, TYPE_INCOME, TYPE_REPAYMENT, export_history
from services.locale import CATALOG, MODULES, build_catalog
from view import theme
from view.main_window import MainWindow, NAV_ITEMS
from view.shortcuts import build_registry
from view.widgets import history_tree
from view.widgets.csv_import_dialog import CsvImportDialog

PROJECT_ROOT = Path(__file__).resolve().parent.parent

# All runtime modules (everything outside services/locale/*) must have zero untranslated Greek literals
MIGRATED_MODULES = (
    "main.py",
    "model/constants.py",
    "model/database.py",
    "controller/app_controller.py",
    "controller/budget_controller.py",
    "controller/common.py",
    "controller/debt_controller.py",
    "controller/expense_controller.py",
    "controller/import_controller.py",
    "controller/income_controller.py",
    "controller/onboarding_controller.py",
    "controller/recurring_controller.py",
    "controller/settings_controller.py",
    "controller/stats_controller.py",
    "controller/transfer_controller.py",
    "services/app_info.py",
    "services/app_logging.py",
    "services/csv_importer.py",
    "services/currency.py",
    "services/diagnostics.py",
    "services/exporter.py",
    "services/i18n.py",
    "services/resources.py",
    "services/single_instance.py",
    "services/splash.py",
    "services/starter_packs.py",
    "services/startup_check.py",
    "view/base_view.py",
    "view/dashboard_view.py",
    "view/debt_actions.py",
    "view/debt_view.py",
    "view/expense_view.py",
    "view/history_view.py",
    "view/icons.py",
    "view/income_view.py",
    "view/main_window.py",
    "view/settings_view.py",
    "view/shortcuts.py",
    "view/sidebar_state.py",
    "view/stats_view.py",
    "view/theme.py",
    "view/transfer_view.py",
    "view/widgets/__init__.py",
    "view/widgets/about_dialog.py",
    "view/widgets/backup_dialog.py",
    "view/widgets/charts.py",
    "view/widgets/csv_import_dialog.py",
    "view/widgets/datepicker.py",
    "view/widgets/debt_strip.py",
    "view/widgets/error_dialog.py",
    "view/widgets/euro_entry.py",
    "view/widgets/expense_amount_fields.py",
    "view/widgets/filter_bar.py",
    "view/widgets/form_error.py",
    "view/widgets/history_tree.py",
    "view/widgets/icon_button.py",
    "view/widgets/mini_bars.py",
    "view/widgets/multi_select.py",
    "view/widgets/onboarding_wizard.py",
    "view/widgets/pager.py",
    "view/widgets/popups.py",
    "view/widgets/recurring_dialog.py",
    "view/widgets/taxonomy_dialog.py",
    "view/widgets/tooltip.py",
    "view/widgets/utils.py",
    "view/widgets/wallet_picker.py",
)

# Strings intentionally kept in their native language regardless of active UI language
NATIVE_LANGUAGE_EXCEPTIONS = frozenset(i18n.LANGUAGE_NATIVE_NAMES.values())


def _placeholders(text: str) -> set[str]:
    names: set[str] = set()
    for _, field_name, _, _ in string.Formatter().parse(text):
        if field_name is not None:
            names.add(field_name.split(".")[0].split("[")[0])
    return names


def _has_greek(text: str) -> bool:
    return any("\u0370" <= ch <= "\u03ff" for ch in text)


def _docstring_node_ids(tree: ast.AST) -> set[int]:
    ids: set[int] = set()
    for node in ast.walk(tree):
        if isinstance(node, (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)):
            if (node.body and isinstance(node.body[0], ast.Expr)
                    and isinstance(node.body[0].value, ast.Constant)
                    and isinstance(node.body[0].value.value, str)):
                ids.add(id(node.body[0].value))
    return ids


class I18nServiceAndCatalogTests(unittest.TestCase):
    def setUp(self) -> None:
        self._prev = i18n.get_language()
        self.addCleanup(i18n.set_language, self._prev)

    def test_catalog_entries_have_both_languages_and_matching_placeholders(self):
        rebuilt = build_catalog()
        self.assertEqual(rebuilt, CATALOG)
        self.assertGreater(len(CATALOG), 80)
        for mod in MODULES:
            for key, pair in mod.STRINGS.items():
                self.assertIsInstance(pair, tuple, key)
                self.assertEqual(len(pair), 2, key)
                el_text, en_text = pair
                self.assertTrue(el_text.strip(), f"Empty Greek string for {key}")
                self.assertTrue(en_text.strip(), f"Empty English string for {key}")
                self.assertEqual(
                    _placeholders(el_text), _placeholders(en_text),
                    f"Mismatched placeholders in {key}: {el_text!r} vs {en_text!r}",
                )

    def test_translation_fallback_unknown_language_and_broken_placeholders(self):
        i18n.set_language("el")
        self.assertEqual(i18n.t("nav.income"), "Έσοδα")

        i18n.set_language("en")
        self.assertEqual(i18n.t("nav.income"), "Income")

        # Unknown key falls back to the key itself without raising
        self.assertEqual(i18n.t("nonexistent.missing.key"), "nonexistent.missing.key")

        # Missing format argument never crashes the UI; returns unformatted text
        self.assertEqual(
            i18n.t("shortcuts.nav_to"),
            "Go to: {tab}",
        )
        self.assertEqual(
            i18n.t("shortcuts.nav_to", tab="Income"),
            "Go to: Income",
        )

        # Plural helper tn()
        self.assertEqual(
            i18n.tn("settings.rec_generated_toast", 1),
            "Generated 1 recurring transaction",
        )
        self.assertEqual(
            i18n.tn("settings.rec_generated_toast", 3),
            "Generated 3 recurring transactions",
        )

        # Unknown language falls back safely to DEFAULT_LANGUAGE ('en')
        chosen = i18n.set_language("fr")
        self.assertEqual(chosen, "en")
        self.assertEqual(i18n.get_language(), "en")

    def test_every_literal_t_and_tn_call_in_runtime_exists_in_catalog(self):
        runtime_dirs = ("model", "controller", "services", "view")
        files = [PROJECT_ROOT / "main.py"]
        for folder in runtime_dirs:
            files.extend((PROJECT_ROOT / folder).rglob("*.py"))

        missing: list[str] = []
        for path in files:
            tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
            for node in ast.walk(tree):
                if not isinstance(node, ast.Call):
                    continue
                func_name = None
                if isinstance(node.func, ast.Name):
                    func_name = node.func.id
                elif isinstance(node.func, ast.Attribute):
                    func_name = node.func.attr
                if func_name not in {"t", "tn"} or not node.args:
                    continue
                first = node.args[0]
                if isinstance(first, ast.Constant) and isinstance(first.value, str):
                    key = first.value
                    if func_name == "tn":
                        ok = key in CATALOG or (f"{key}.one" in CATALOG and f"{key}.other" in CATALOG)
                    else:
                        ok = key in CATALOG
                    if not ok:
                        rel = path.relative_to(PROJECT_ROOT)
                        missing.append(f"{rel}:{node.lineno} -> {func_name}({key!r})")
        self.assertEqual(missing, [], "Missing i18n keys:\n" + "\n".join(missing))

    def test_migrated_modules_cover_all_runtime_files(self):
        expected: set[str] = {"main.py"}
        for folder in ("model", "controller", "services", "view"):
            for path in (PROJECT_ROOT / folder).rglob("*.py"):
                rel = path.relative_to(PROJECT_ROOT).as_posix()
                if rel.startswith("services/locale/") or rel.endswith("__init__.py") and folder != "view":
                    continue
                if rel in {"model/__init__.py", "controller/__init__.py", "services/__init__.py", "view/__init__.py"}:
                    continue
                expected.add(rel)
        self.assertEqual(expected - set(MIGRATED_MODULES), set())

    def test_migrated_modules_have_no_untranslated_greek_string_literals(self):
        violations: list[str] = []
        for rel in MIGRATED_MODULES:
            path = PROJECT_ROOT / rel
            tree = ast.parse(path.read_text(encoding="utf-8"), filename=rel)
            ignored = _docstring_node_ids(tree)
            for node in ast.walk(tree):
                if (isinstance(node, ast.Constant)
                        and isinstance(node.value, str)
                        and id(node) not in ignored
                        and node.value not in NATIVE_LANGUAGE_EXCEPTIONS
                        and _has_greek(node.value)):
                    violations.append(f"{rel}:{node.lineno}: {node.value!r}")
        self.assertEqual(
            violations, [],
            "Untranslated Greek string literals in migrated modules:\n" + "\n".join(violations),
        )


class LanguageSeedingAndPersistenceTests(unittest.TestCase):
    def setUp(self) -> None:
        self._prev = i18n.get_language()
        self.addCleanup(i18n.set_language, self._prev)
        self.temp = tempfile.TemporaryDirectory(prefix="finance_i18n_seed_")
        self.addCleanup(self.temp.cleanup)

    def test_fresh_database_defaults_to_english(self):
        db_path = Path(self.temp.name) / "fresh.db"
        self.assertEqual(i18n.peek_language(db_path), "en")
        db = Database(db_path)
        self.assertEqual(db.get_settings()["language"], "en")
        self.assertEqual(i18n.peek_language(db_path), "en")

    def test_existing_database_without_language_key_preserves_greek(self):
        db_path = Path(self.temp.name) / "legacy.db"
        db = Database(db_path)
        with closing(sqlite3.connect(db_path)) as con:
            con.execute("DELETE FROM app_settings WHERE key='language'")
            con.commit()
        self.assertEqual(i18n.peek_language(db_path), "el")

        reopened = Database(db_path)
        self.assertEqual(reopened.get_settings()["language"], "el")

    def test_restoring_legacy_backup_without_language_key_preserves_greek(self):
        db_path = Path(self.temp.name) / "restore.db"
        app = AppController(db_path)
        backup_path = app.db.create_manual_backup()

        # Simulate a pre-Stage-3 backup that had app_settings rows but no 'language' key
        with closing(sqlite3.connect(backup_path)) as con:
            con.execute("DELETE FROM app_settings WHERE key='language'")
            con.commit()

        # Current DB is switched to English, then we restore the legacy Greek backup
        app.db.set_settings({"language": "en"})
        self.assertEqual(app.settings.get_preferences()["language"], "en")

        res = app.restore_backup(backup_path.name)
        self.assertTrue(res.ok, res.message)
        self.assertEqual(app.settings.get_preferences()["language"], "el")

    def test_save_preferences_validates_language(self):
        app = AppController(Path(self.temp.name) / "prefs.db")
        bad = app.settings.save_preferences({
            "language": "fr", "theme": "dark", "initial_tab": "dashboard",
            "backup_retention": "7", "auto_backup": "true", "warn_negative_balance": "true",
        })
        self.assertFalse(bad.ok)

        ok = app.settings.save_preferences({
            "language": "el", "theme": "dark", "initial_tab": "dashboard",
            "backup_retention": "7", "auto_backup": "true", "warn_negative_balance": "true",
        })
        self.assertTrue(ok.ok, ok.message)
        self.assertEqual(app.settings.get_preferences()["language"], "el")


class ShellTranslationTests(unittest.TestCase):
    def setUp(self) -> None:
        self._prev = i18n.get_language()
        self.addCleanup(i18n.set_language, self._prev)

    def test_f1_help_rows_translate_dynamically_without_rebinding(self):
        reg = build_registry(MagicMock(), NAV_ITEMS)

        i18n.set_language("el")
        rows_el = dict(reg.help_rows())
        self.assertIn("Εμφάνιση / απόκρυψη μενού", rows_el["Ctrl+B"])
        self.assertIn("Λίστα συντομεύσεων", rows_el["F1 / Ctrl+/"])

        i18n.set_language("en")
        rows_en = dict(reg.help_rows())
        self.assertEqual(rows_en["Ctrl+B"], "Show / hide sidebar")
        self.assertEqual(rows_en["F1 / Ctrl+/"], "Shortcuts list")
        self.assertEqual(rows_en["Ctrl+1 … Ctrl+7"], "Switch tabs in sidebar order")

    def test_exporter_writes_greek_or_english_headers_and_sheets(self):
        rows = [
            {"type": TYPE_INCOME, "date": "2026-10-01", "category": None,
             "subcategory": "Salary", "amount": 1000.0, "wallet": "Bank", "comment": None},
            {"type": TYPE_EXPENSE, "date": "2026-10-02", "category": "Food",
             "subcategory": "Coffee", "amount": 3.5, "wallet": "Cash", "comment": "Latte"},
            {"type": TYPE_REPAYMENT, "date": "2026-10-03", "category": None,
             "subcategory": None, "amount": 25.0, "wallet": "Bank", "comment": "Part 1"},
        ]
        transfers = [{"date": "2026-10-04", "from_wallet": "Bank",
                      "to_wallet": "Cash", "amount": 50.0, "comment": "ATM"}]
        wallets = [{"name": "Bank", "opening_balance": 100.0, "balance": 1025.0}]

        with tempfile.TemporaryDirectory(prefix="finance_i18n_export_") as folder:
            i18n.set_language("en")
            en_path = export_history(rows, Path(folder) / "en.xlsx",
                                     transfers=transfers, wallets=wallets)
            wb_en = load_workbook(en_path, data_only=True)
            self.assertEqual(wb_en.sheetnames, ["History", "Transfers", "Accounts"])
            ws_en = wb_en["History"]
            self.assertEqual(
                [c.value for c in ws_en[1]],
                ["Date", "Category", "Subcategory", "Income", "Expenses", "Account", "Comments"],
            )
            self.assertEqual(ws_en["B2"].value, "Income")
            self.assertEqual(ws_en["B4"].value, "Debt repayment")
            self.assertEqual(
                [c.value for c in wb_en["Transfers"][1]],
                ["Date", "From", "To", "Amount", "Comment"],
            )
            self.assertEqual(
                [c.value for c in wb_en["Accounts"][1]],
                ["Name", "Opening balance", "Current balance"],
            )
            wb_en.close()

            i18n.set_language("el")
            el_path = export_history(rows, Path(folder) / "el.xlsx",
                                     transfers=transfers, wallets=wallets)
            wb_el = load_workbook(el_path, data_only=True)
            self.assertEqual(wb_el.sheetnames, ["Ιστορικό", "Μεταφορές", "Λογαριασμοί"])
            self.assertEqual(wb_el["Ιστορικό"]["B4"].value, "Αποπληρωμή οφειλής")
            wb_el.close()

    def test_csv_header_guess_recognizes_both_english_and_greek_export_headers(self):
        en_headers = ["Date", "Category", "Subcategory", "Expenses", "Account", "Comments"]
        self.assertEqual(CsvImportDialog._header_guess(en_headers, "date"), "Date")
        self.assertEqual(CsvImportDialog._header_guess(en_headers, "category"), "Category")
        self.assertEqual(CsvImportDialog._header_guess(en_headers, "subcategory"), "Subcategory")
        self.assertEqual(CsvImportDialog._header_guess(en_headers, "amount"), "Expenses")
        self.assertEqual(CsvImportDialog._header_guess(en_headers, "wallet"), "Account")
        self.assertEqual(CsvImportDialog._header_guess(en_headers, "comment"), "Comments")

        el_headers = ["Ημερομηνία", "Κατηγορία", "Υποκατηγορία", "Έξοδα", "Λογαριασμός", "Σχόλια"]
        self.assertEqual(CsvImportDialog._header_guess(el_headers, "date"), "Ημερομηνία")
        self.assertEqual(CsvImportDialog._header_guess(el_headers, "amount"), "Έξοδα")
        self.assertEqual(CsvImportDialog._header_guess(el_headers, "wallet"), "Λογαριασμός")
        self.assertEqual(CsvImportDialog._header_guess(el_headers, "comment"), "Σχόλια")

        # Legacy Greek export header alias ("Μέθοδος") remains recognized for older CSV exports
        legacy_el_headers = ["Ημερομηνία", "Κατηγορία", "Υποκατηγορία", "Έξοδα", "Μέθοδος", "Σχόλια"]
        self.assertEqual(CsvImportDialog._header_guess(legacy_el_headers, "wallet"), "Μέθοδος")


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


class MainWindowLanguageRebuildTests(unittest.TestCase):
    def setUp(self) -> None:
        self._prev = i18n.get_language()
        self.addCleanup(i18n.set_language, self._prev)

    def test_live_language_switch_rebuilds_sidebar_and_keeps_active_tab(self):
        with tempfile.TemporaryDirectory(prefix="finance_i18n_ui_") as folder:
            app = AppController(Path(folder) / "ui.db")
            app.db.set_settings({"language": "el"})
            i18n.set_language("el")
            try:
                theme.apply("dark")
                win = MainWindow(app)
                win.withdraw()
            except Exception as error:
                raise unittest.SkipTest(f"Tk display unavailable: {error}")
            try:
                win.show_view("settings")
                self.assertEqual(win._current, "settings")
                self.assertIn("Ρυθμίσεις", win._nav_buttons["settings"].cget("text"))

                # Switch language in SettingsView and trigger live rebuild
                settings_view = win._views["settings"]
                self.assertEqual(
                    set(settings_view._language_keys.keys()),
                    {"Ελληνικά", "English"},
                )
                settings_view.language_box.set("English")
                res = app.settings.save_preferences(settings_view._preferences_form())
                self.assertTrue(res.ok, res.message)
                win._rebuild_ui_now()

                self.assertEqual(i18n.get_language(), "en")
                self.assertEqual(win._current, "settings")
                self.assertIn("Settings", win._nav_buttons["settings"].cget("text"))
                self.assertIn("Overview", win._nav_buttons["dashboard"].cget("text"))

                import customtkinter as ctk
                rebuilt_settings = win._views["settings"]
                section_titles = [
                    child.cget("text")
                    for card in rebuilt_settings.page.winfo_children()
                    for child in card.winfo_children()
                    if isinstance(child, ctk.CTkLabel)
                ]
                self.assertIn("General settings", section_titles)
                self.assertIn("Money accounts", section_titles)
            finally:
                _safe_destroy_root(win)


# Tabs verified for zero sibling overlaps, tight label/input collisions, and text/menu clipping
# in both 'el' and 'en' at default (1400x900) and minimum (1000x720) window sizes.
LAYOUT_CHECKED_TABS = ("dashboard", "income", "expenses", "transfers", "stats", "debt", "settings")


def collect_layout_violations(root, *, label: str, active_view=None) -> list[str]:
    """Walk visible widgets under `root` and detect:
    1. Bounding-box overlap between mapped sibling widgets.
    2. Zero/near-zero horizontal gap (<4px) between a text label and an adjacent input/control.
    3. Truncated single-line CTkLabel / CTkButton / CTkCheckBox (allocated width < needed width).
    4. Narrow CTkOptionMenu whose allocated width cannot fit its longest option plus arrow.
    """
    import customtkinter as ctk

    leaf_types = (
        ctk.CTkLabel, ctk.CTkButton, ctk.CTkEntry, ctk.CTkOptionMenu,
        ctk.CTkComboBox, ctk.CTkCheckBox, ctk.CTkRadioButton,
        ctk.CTkProgressBar, ctk.CTkScrollbar, ctk.CTkTextbox,
    )
    root.update_idletasks()
    root.update()
    violations: list[str] = []

    def measure(widget, text: str) -> int:
        if not text:
            return 0
        lines = text.splitlines() or [text]
        font = widget.cget("font")
        if isinstance(font, ctk.CTkFont):
            return max(int(font.measure(line)) for line in lines)
        return max(len(line) * 8 for line in lines)

    def describe(w) -> str:
        try:
            txt = w.cget("text")
            if txt:
                return f"{type(w).__name__}({txt!r})"
        except Exception:
            pass
        return type(w).__name__

    def walk(w) -> None:
        if not w.winfo_ismapped():
            return
        if isinstance(w, leaf_types):
            alloc_w = w.winfo_width()
            req_w = w.winfo_reqwidth()
            if alloc_w <= 1:
                return
            if isinstance(w, ctk.CTkOptionMenu):
                vals = list(getattr(w, "_values", None) or [])
                if vals:
                    longest = max(vals, key=lambda s: measure(w, s))
                    need = measure(w, longest) + 38
                    if need > alloc_w + 4:
                        violations.append(
                            f"[{label}] Narrow OptionMenu for {longest!r}: "
                            f"needs ~{need}px, allocated {alloc_w}px"
                        )
            elif isinstance(w, (ctk.CTkLabel, ctk.CTkButton, ctk.CTkCheckBox, ctk.CTkRadioButton)):
                txt = str(w.cget("text") or "")
                wrap = 0
                try:
                    wrap = int(w.cget("wraplength") or 0)
                except Exception:
                    pass
                if txt and txt != "☰" and not wrap:
                    pad = (14 if isinstance(w, ctk.CTkButton)
                           else (28 if isinstance(w, (ctk.CTkCheckBox, ctk.CTkRadioButton)) else 0))
                    need_text = measure(w, txt) + pad
                    if req_w > alloc_w + 3 or need_text > alloc_w + 3:
                        violations.append(
                            f"[{label}] Clipped {describe(w)}: "
                            f"req={req_w}px, text+pad={need_text}px, alloc={alloc_w}px"
                        )
            return

        kids = [c for c in w.winfo_children() if c.winfo_ismapped()]
        if active_view is not None and w is getattr(root, "content", None):
            kids = [c for c in kids if c is active_view]

        for i in range(len(kids)):
            a = kids[i]
            ax1, ay1 = a.winfo_rootx(), a.winfo_rooty()
            ax2, ay2 = ax1 + a.winfo_width(), ay1 + a.winfo_height()
            if a.winfo_width() <= 1 or a.winfo_height() <= 1:
                continue
            for j in range(i + 1, len(kids)):
                b = kids[j]
                if b.winfo_width() <= 1 or b.winfo_height() <= 1:
                    continue
                # HistoryTree intentionally overlays _empty and _actions via .place() over its Treeview
                if isinstance(w, history_tree.HistoryTree) and (
                    a in (w._empty, w._actions) or b in (w._empty, w._actions)
                ):
                    continue
                bx1, by1 = b.winfo_rootx(), b.winfo_rooty()
                bx2, by2 = bx1 + b.winfo_width(), by1 + b.winfo_height()
                ox = min(ax2, bx2) - max(ax1, bx1)
                oy = min(ay2, by2) - max(ay1, by1)
                if ox > 1 and oy > 1:
                    violations.append(
                        f"[{label}] Sibling overlap in {type(w).__name__}: "
                        f"{describe(a)} overlaps {describe(b)} by {ox}x{oy}px"
                    )
                elif (w is not root
                      and min(ay2, by2) - max(ay1, by1) > 6
                      and (isinstance(a, ctk.CTkLabel) != isinstance(b, ctk.CTkLabel))
                      and not isinstance(a, ctk.CTkScrollbar)
                      and not isinstance(b, ctk.CTkScrollbar)):
                    gap = (bx1 - ax2) if ax2 <= bx1 else (ax1 - bx2)
                    if 0 <= gap < 6:
                        violations.append(
                            f"[{label}] Label touches control ({gap}px gap) in {type(w).__name__}: "
                            f"{describe(a)} <-> {describe(b)}"
                        )
        for c in kids:
            walk(c)

    walk(root)
    return violations


class BilingualLayoutOverlapTests(unittest.TestCase):
    def setUp(self) -> None:
        self._prev = i18n.get_language()
        self.addCleanup(i18n.set_language, self._prev)

    def test_translated_views_and_f1_popup_have_no_overlaps_or_clipping_in_el_and_en(self):
        from view.widgets.popups import ShortcutHelpDialog

        with tempfile.TemporaryDirectory(prefix="finance_layout_guard_") as folder:
            from datetime import date, timedelta

            app = AppController(Path(folder) / "layout.db")
            wid = app.db.add_wallet("Primary Account")
            wid2 = app.db.add_wallet("Savings Account")
            src_id = app.db.add_source("Monthly Salary")
            cat_id = app.db.add_category("Household")
            sub_id = app.db.add_subcategory(cat_id, "Electricity")
            today_iso = date.today().isoformat()
            due_iso = (date.today() + timedelta(days=5)).isoformat()
            app.db.add_income(today_iso, src_id, 1200.0, wid)
            app.db.add_expense(today_iso, cat_id, sub_id, wid, amount=85.5)
            app.db.add_transfer(today_iso, wid, wid2, 150.0, "Monthly transfer")
            app.db.set_category_budget(cat_id, 20000)
            app.db.set_subcategory_budget(sub_id, 10000)
            app.db.add_recurring({
                "kind": "expense", "frequency": "monthly",
                "start_date": due_iso, "end_date": None, "next_due_date": due_iso,
                "active": 1, "wallet_id": wid, "source_id": None,
                "category_id": cat_id, "subcategory_id": sub_id,
                "amount": 4500, "quantity": None, "additional_amount": 0,
                "additional_wallet_id": None, "comment": "Upcoming bill",
            })
            app.db.set_settings({"language": "el"})
            i18n.set_language("el")
            try:
                theme.apply("dark")
                win = MainWindow(app)
            except Exception as error:
                raise unittest.SkipTest(f"Tk display unavailable: {error}")

            from services import currency

            prev_currency = currency.get_currency()
            self.addCleanup(currency.set_currency, prev_currency)
            all_violations: list[str] = []
            try:
                for lang, curr in (("el", "EUR"), ("en", "EUR"), ("en", "USD")):
                    app.db.set_settings({"language": lang, "currency": curr})
                    win._rebuild_ui_now()
                    pass_tag = f"{lang}:{curr}"
                    for tab in LAYOUT_CHECKED_TABS:
                        win.show_view(tab)
                        view = win._views[tab]
                        if tab == "settings":
                            view._toggle_wallet_advanced()
                            for cid in list(view._budget_sections):
                                view._set_budget_expanded(cid, True)
                        elif hasattr(view, "filters") and not getattr(view.filters, "_expanded", False):
                            view.filters._toggle_advanced()
                        sub_tabs = ("chart", "detail", "trends", "compare", "budgets") if tab == "stats" else (None,)
                        for sub_tab in sub_tabs:
                            if sub_tab is not None:
                                view._set_active_stats_tab(sub_tab)
                                if sub_tab in ("detail", "trends") and not view._stats_filter_sections[sub_tab]["expanded"]:
                                    view._toggle_stats_filter_section(sub_tab)
                                elif sub_tab == "budgets":
                                    for cid in list(view._budget_sections):
                                        view._set_budget_children(cid, True)
                            tab_tag = f"{tab}.{sub_tab}" if sub_tab else tab
                            for collapsed in (False, True):
                                win._sidebar_state.set_collapsed(collapsed)
                                for geom in ("1400x900", "1000x720"):
                                    win.geometry(geom)
                                    state_tag = "rail" if collapsed else "open"
                                    all_violations.extend(
                                        collect_layout_violations(
                                            win,
                                            label=f"{pass_tag}:{tab_tag}:{state_tag}:{geom}",
                                            active_view=view,
                                        )
                                    )
                    from view.widgets.backup_dialog import BackupDialog
                    from view.widgets.datepicker import DatePickerPopup
                    from view.widgets.error_dialog import ErrorDialog
                    from view.widgets.popups import (
                        EditSubcategoryDialog,
                        NewSubcategoryDialog,
                        RepayDebtDialog,
                    )
                    from view.widgets.recurring_dialog import RecurringDialog
                    from view.widgets.taxonomy_dialog import (
                        ManageCategoriesDialog,
                        ManageSourcesDialog,
                    )

                    dialogs_to_check = [
                        ("F1", lambda: ShortcutHelpDialog(win, win._shortcuts.help_rows())),
                        ("Backup", lambda: BackupDialog(win, app, lambda _r: None)),
                        ("Error", lambda: ErrorDialog(win, "Sample stack detail", lambda: True)),
                        ("DatePicker", lambda: DatePickerPopup(win, date.today(), lambda _d: None)),
                        ("NewSub", lambda: NewSubcategoryDialog(win, "Household")),
                        ("ManageCategories", lambda: ManageCategoriesDialog(win, app)),
                        ("ManageSources", lambda: ManageSourcesDialog(win, app)),
                        (
                            "EditSub",
                            lambda: EditSubcategoryDialog(
                                win,
                                i18n.t("expense.edit_sub_title"),
                                "Electricity",
                                "Electricity",
                                [(sub_id, i18n.t("expense.unit_price_label"), 7.5)],
                                wallet_options=[(wid, "Primary Account"), (wid2, "Savings Account")],
                            ),
                        ),
                        (
                            "Repay",
                            lambda: RepayDebtDialog(
                                win,
                                {
                                    "kind": "debt",
                                    "status_text": i18n.t(
                                        "debt.form_status_debt",
                                        amount=currency.format_money(25.0),
                                    ),
                                    "money_types": [(wid, "Primary Account"), (wid2, "Savings Account")],
                                },
                            ),
                        ),
                    ]
                    for dlg_tag, factory in dialogs_to_check:
                        dlg = factory()
                        try:
                            dlg.deiconify()
                            all_violations.extend(
                                collect_layout_violations(dlg, label=f"{pass_tag}:dlg:{dlg_tag}")
                            )
                        finally:
                            dlg.destroy()

                    rec_dlg = RecurringDialog(win, app)
                    try:
                        rec_dlg.deiconify()
                        for kind_lbl in (rec_dlg._kind_expense_lbl, rec_dlg._kind_income_lbl):
                            rec_dlg.kind_box.set(kind_lbl)
                            rec_dlg._on_kind(kind_lbl)
                            all_violations.extend(
                                collect_layout_violations(
                                    rec_dlg, label=f"{pass_tag}:dlg:Recurring:{kind_lbl}"
                                )
                            )
                    finally:
                        rec_dlg.destroy()

                    csv_dlg = CsvImportDialog(win, app)
                    try:
                        csv_dlg.deiconify()
                        csv_dlg._headers = ["Date", "Category", "Subcategory", "Amount", "Account"]
                        csv_dlg._rows = [[today_iso, "NewCat", "NewSub", "15,00", "Primary Account"]]
                        csv_dlg._build_mapping()
                        all_violations.extend(
                            collect_layout_violations(csv_dlg, label=f"{pass_tag}:dlg:CSV:file")
                        )
                        csv_dlg.kind_box.set(csv_dlg._kind_expenses_lbl)
                        csv_dlg._build_mapping()
                        csv_dlg._continue()
                        all_violations.extend(
                            collect_layout_violations(csv_dlg, label=f"{pass_tag}:dlg:CSV:entities")
                        )
                        csv_dlg._resolve_entities()
                        all_violations.extend(
                            collect_layout_violations(csv_dlg, label=f"{pass_tag}:dlg:CSV:preview")
                        )
                    finally:
                        csv_dlg.destroy()
            finally:
                _safe_destroy_root(win)

            self.assertEqual(
                all_violations, [],
                "Layout overlaps or text truncations detected:\n" + "\n".join(all_violations),
            )


class EnglishEndToEndTranslationTests(unittest.TestCase):
    def setUp(self) -> None:
        self._prev = i18n.get_language()
        self.addCleanup(i18n.set_language, self._prev)
        self.temp = tempfile.TemporaryDirectory(prefix="finance_i18n_en_e2e_")
        self.addCleanup(self.temp.cleanup)

    def test_controllers_database_debt_budgets_and_backups_speak_english(self):
        from view.stats_view import budget_row_texts, month_label

        i18n.set_language("en")
        app = AppController(Path(self.temp.name) / "en_e2e.db")

        # Database & controller validation errors in English
        bad_src = app.income.save("01/10/2026", None, "10", "")
        self.assertFalse(bad_src.ok)
        self.assertEqual(bad_src.message, "Select a source")

        wid = app.db.add_wallet("Main Bank", can_repay_debt=True)
        debt_wid = app.db.add_wallet(
            "Savings Reserve",
            can_receive_income=False,
            can_pay_expenses=True,
            tracks_balance=False,
            expense_reduces_balance=False,
            included_in_net=False,
            role=C.ROLE_DEBT_SOURCE,
        )
        src_id = app.db.add_source("Salary")
        bad_wallet = app.income.save("01/10/2026", src_id, "10", "")
        self.assertFalse(bad_wallet.ok)
        self.assertEqual(bad_wallet.message, "Select an income account")
        cat_id = app.db.add_category("Housing")
        sub_id = app.db.add_subcategory(cat_id, "Rent")

        with self.assertRaises(ValueError) as ctx:
            app.db.add_category("Housing")
        self.assertIn("already exists", str(ctx.exception))

        inc_res = app.income.save("01/10/2026", src_id, "1500", wid)
        self.assertTrue(inc_res.ok)
        self.assertEqual(inc_res.message, "Income recorded")

        with self.assertRaises(ValueError) as ctx_del:
            app.db.delete_source(src_id)
        self.assertIn("1 recorded income entry", str(ctx_del.exception))

        exp_res = app.expenses.save_expense("02/10/2026", cat_id, sub_id, debt_wid, amount_text="200")
        self.assertTrue(exp_res.ok)
        self.assertEqual(exp_res.message, "Expense recorded")

        # Debt badge & strip status in English
        badge = app.debt.get_debt_label()
        self.assertEqual(badge["text"], "Debt: 200,00 €")
        strip = app.debt.get_status()
        self.assertEqual(strip["title"], "Debt")
        self.assertEqual(strip["button_text"], "Repay")

        # Budget row texts & overspend notice in English
        app.budgets.set_limit(cat_id, "150")
        notice = app.budgets.get_overspend_notice(cat_id, sub_id, "2026-10")
        self.assertIsNotNone(notice)
        self.assertIn("Budget exceeded", notice["text"])
        st_item = app.budgets.get_budget_status("2026-10")[0]
        _, status_txt = budget_row_texts(st_item)
        self.assertTrue(status_txt.startswith("Over: +"))
        self.assertEqual(month_label("2026-10"), "October 2026")

        # Backups list kind label in English
        b_res = app.create_backup()
        self.assertTrue(b_res.ok)
        self.assertIn("Backup saved", b_res.message)
        backups = app.list_backups()
        self.assertEqual(backups[0]["kind"], "Manual")


if __name__ == "__main__":
    unittest.main(verbosity=2)
