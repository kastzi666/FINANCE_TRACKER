"""M2 currency selection, formatting, parsing, export, and regression scan tests (v1.1.0).

Covers:
  - Format matrix across EUR / USD / GBP (positive, negative, zero, large, signed, 0-decimals).
  - Parse matrix with `€`, `$`, `£` and mixed separators in `parse_amount`,
    `parse_import_amount`, and `to_cents`.
  - `SettingsController.save_preferences`: accepts valid, rejects invalid, preserves when omitted.
  - Persistence round-trip and restoring a v1.0.2 backup lacking the `currency` key -> `EUR`.
  - Excel exporter applies the active currency's number format while keeping `MONEY_FORMAT` stable.
  - AST regression scan: zero `€` string literals in runtime modules outside `services/currency.py`
    (docstrings, comments, and `services/locale/` excluded).
"""
from __future__ import annotations

import ast
import sqlite3
import tempfile
import unittest
from contextlib import closing
from decimal import Decimal
from pathlib import Path

from openpyxl import load_workbook

from controller.app_controller import AppController
from controller.common import format_eur, parse_amount
from model.database import Database, to_cents
from services import currency, exporter, i18n
from services.csv_importer import parse_import_amount

PROJECT_ROOT = Path(__file__).resolve().parent.parent


def _docstring_node_ids(tree: ast.AST) -> set[int]:
    """Return AST node IDs for module, class, and function docstrings."""
    ids: set[int] = set()
    for node in ast.walk(tree):
        if isinstance(node, (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)):
            if (
                node.body
                and isinstance(node.body[0], ast.Expr)
                and isinstance(node.body[0].value, ast.Constant)
                and isinstance(node.body[0].value.value, str)
            ):
                ids.add(id(node.body[0].value))
    return ids


class CurrencyFormatAndParseTests(unittest.TestCase):
    """Verify Greek-style number formatting and multi-symbol parsing across EUR/USD/GBP."""

    def setUp(self) -> None:
        self._prev_currency = currency.get_currency()
        self.addCleanup(currency.set_currency, self._prev_currency)

    def test_format_matrix_all_currencies(self) -> None:
        cases = [
            # (code, value, decimals, signed, expected)
            ("EUR", 0.0, 2, False, "0,00 €"),
            ("EUR", 1234.56, 2, False, "1.234,56 €"),
            ("EUR", -5.0, 2, False, "-5,00 €"),
            ("EUR", 12.0, 2, True, "+12,00 €"),
            ("EUR", -12.0, 2, True, "-12,00 €"),
            ("EUR", 1234.56, 0, False, "1.235 €"),
            ("USD", 0.0, 2, False, "$0,00"),
            ("USD", 1234.56, 2, False, "$1.234,56"),
            ("USD", -5.0, 2, False, "-$5,00"),
            ("USD", 12.0, 2, True, "+$12,00"),
            ("USD", -12.0, 2, True, "-$12,00"),
            ("USD", 1234.56, 0, False, "$1.235"),
            ("GBP", 0.0, 2, False, "£0,00"),
            ("GBP", 1234.56, 2, False, "£1.234,56"),
            ("GBP", -5.0, 2, False, "-£5,00"),
            ("GBP", 12.0, 2, True, "+£12,00"),
            ("GBP", -12.0, 2, True, "-£12,00"),
            ("GBP", 1234.56, 0, False, "£1.235"),
        ]
        for code, value, decimals, signed, expected in cases:
            with self.subTest(code=code, value=value, decimals=decimals, signed=signed):
                currency.set_currency(code)
                self.assertEqual(
                    currency.format_money(value, decimals=decimals, signed=signed),
                    expected,
                )
                if decimals == 2 and not signed:
                    self.assertEqual(format_eur(value), expected)

    def test_unknown_currency_falls_back_to_eur(self) -> None:
        self.assertEqual(currency.set_currency("JPY"), "EUR")
        self.assertEqual(currency.get_currency(), "EUR")
        self.assertEqual(currency.set_currency(None), "EUR")

    def test_parse_matrix_strips_all_supported_symbols(self) -> None:
        for sym in currency.all_symbols():
            with self.subTest(sym=sym):
                self.assertEqual(parse_amount(f"{sym}12,50"), Decimal("12.50"))
                self.assertEqual(parse_amount(f"12.50 {sym}"), Decimal("12.50"))
                self.assertEqual(to_cents(f"{sym}12,50"), 1250)
                self.assertEqual(to_cents(f"12.50 {sym}"), 1250)
                self.assertEqual(parse_import_amount(f"{sym}1.234,56"), 123456)
                self.assertEqual(parse_import_amount(f"{sym}1,234.56"), 123456)
                self.assertEqual(parse_import_amount(f"1.234,56 {sym}"), 123456)


class CurrencySettingsPersistenceTests(unittest.TestCase):
    """Verify preference validation, omission preservation, persistence, and backup restore fallback."""

    def setUp(self) -> None:
        self._prev_currency = currency.get_currency()
        self._prev_lang = i18n.get_language()
        self.addCleanup(currency.set_currency, self._prev_currency)
        self.addCleanup(i18n.set_language, self._prev_lang)
        self._tmp = tempfile.TemporaryDirectory(prefix="ft_currency_")
        self.addCleanup(self._tmp.cleanup)
        self.db_path = Path(self._tmp.name) / "finance.db"
        self.app = AppController(self.db_path)

    def _base_prefs(self, **overrides: str) -> dict[str, str]:
        prefs = {
            "language": "en",
            "theme": "dark",
            "initial_tab": "dashboard",
            "auto_backup": "true",
            "backup_retention": "7",
            "warn_negative_balance": "true",
        }
        prefs.update(overrides)
        return prefs

    def test_save_preferences_accepts_valid_rejects_invalid_and_preserves_when_omitted(self) -> None:
        self.assertEqual(self.app.settings.get_preferences()["currency"], "EUR")

        for valid in ("USD", "GBP", "EUR"):
            res = self.app.settings.save_preferences(self._base_prefs(currency=valid))
            self.assertTrue(res.ok, res.message)
            self.assertEqual(self.app.settings.get_preferences()["currency"], valid)

        # Persist USD, then submit preferences omitting "currency" -> must preserve USD
        self.assertTrue(self.app.settings.save_preferences(self._base_prefs(currency="USD")).ok)
        res_omitted = self.app.settings.save_preferences(self._base_prefs())
        self.assertTrue(res_omitted.ok, res_omitted.message)
        self.assertEqual(self.app.settings.get_preferences()["currency"], "USD")

        # Invalid currency rejected without mutating stored value
        res_bad = self.app.settings.save_preferences(self._base_prefs(currency="CHF"))
        self.assertFalse(res_bad.ok)
        self.assertEqual(self.app.settings.get_preferences()["currency"], "USD")

        # Re-opening DB preserves persisted currency
        reopened = Database(self.db_path)
        self.assertEqual(reopened.get_settings()["currency"], "USD")

    def test_restoring_v102_backup_without_currency_key_yields_eur(self) -> None:
        # Create a backup, remove its "currency" row to simulate a v1.0.2 backup
        self.assertTrue(self.app.settings.save_preferences(self._base_prefs(currency="GBP")).ok)
        backup_path = self.app.db.create_manual_backup()
        with closing(sqlite3.connect(backup_path)) as conn:
            conn.execute("DELETE FROM app_settings WHERE key='currency'")
            conn.commit()

        # Current DB is GBP; restoring the v1.0.2-like backup must yield default EUR
        self.assertEqual(self.app.settings.get_preferences()["currency"], "GBP")
        res = self.app.restore_backup(backup_path.name)
        self.assertTrue(res.ok, res.message)
        self.assertEqual(self.app.settings.get_preferences()["currency"], "EUR")


class CurrencyExporterTests(unittest.TestCase):
    """Verify Excel export applies the active currency's number format across all sheets."""

    def setUp(self) -> None:
        self._prev_currency = currency.get_currency()
        self.addCleanup(currency.set_currency, self._prev_currency)

    def test_money_format_constant_stays_eur_and_export_uses_active_currency(self) -> None:
        self.assertEqual(exporter.MONEY_FORMAT, '#,##0.00 "€"')
        rows = [
            {
                "date": "2026-10-01",
                "type": exporter.TYPE_INCOME,
                "category": "Salary",
                "subcategory": None,
                "amount": 1500.0,
                "wallet": "Bank",
                "comment": "",
            },
            {
                "date": "2026-10-02",
                "type": exporter.TYPE_EXPENSE,
                "category": "Food",
                "subcategory": "Groceries",
                "amount": 42.5,
                "wallet": "Bank",
                "comment": "Weekly",
            },
        ]
        transfers = [
            {
                "date": "2026-10-03",
                "from_wallet": "Bank",
                "to_wallet": "Cash",
                "amount": 100.0,
                "comment": "ATM",
            }
        ]
        wallets = [{"name": "Bank", "opening_balance": 500.0, "balance": 1857.5}]

        with tempfile.TemporaryDirectory(prefix="ft_export_curr_") as tmp:
            for code in ("EUR", "USD", "GBP"):
                with self.subTest(code=code):
                    currency.set_currency(code)
                    out = Path(tmp) / f"export_{code}.xlsx"
                    exporter.export_history(rows, out, transfers=transfers, wallets=wallets)
                    wb = load_workbook(out)
                    try:
                        expected_fmt = currency.get_excel_format(code)
                        ws_hist = wb.worksheets[0]
                        self.assertEqual(ws_hist["D2"].number_format, expected_fmt)
                        self.assertEqual(ws_hist["E3"].number_format, expected_fmt)
                        ws_tr = wb.worksheets[1]
                        self.assertEqual(ws_tr["D2"].number_format, expected_fmt)
                        ws_w = wb.worksheets[2]
                        self.assertEqual(ws_w["B2"].number_format, expected_fmt)
                        self.assertEqual(ws_w["C2"].number_format, expected_fmt)
                    finally:
                        wb.close()


class HardcodedEuroRegressionScanTests(unittest.TestCase):
    """AST regression guard: no hard-coded `€` literal in runtime modules outside `services/currency.py`."""

    def test_no_hardcoded_euro_in_runtime_modules(self) -> None:
        files = [PROJECT_ROOT / "main.py"]
        for folder in ("model", "controller", "services", "view"):
            files.extend(sorted((PROJECT_ROOT / folder).rglob("*.py")))

        violations: list[str] = []
        for path in files:
            rel = path.relative_to(PROJECT_ROOT).as_posix()
            if rel == "services/currency.py" or rel.startswith("services/locale/"):
                continue
            tree = ast.parse(path.read_text(encoding="utf-8"), filename=rel)
            docstrings = _docstring_node_ids(tree)
            for node in ast.walk(tree):
                if (
                    isinstance(node, ast.Constant)
                    and isinstance(node.value, str)
                    and id(node) not in docstrings
                    and "€" in node.value
                ):
                    violations.append(f"{rel}:{node.lineno} -> {node.value!r}")
        self.assertEqual(
            violations,
            [],
            "Hard-coded '€' literal(s) found outside services/currency.py:\n"
            + "\n".join(violations),
        )


if __name__ == "__main__":
    unittest.main()
