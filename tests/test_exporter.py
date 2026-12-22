"""Tests for multi-sheet Excel history export formatting, values, and wallet preset round-trips."""
from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from openpyxl import load_workbook

from controller.app_controller import AppController
from model import constants as C
from services.exporter import (
    COLUMNS, COLUMN_WIDTHS, MONEY_FORMAT, SHEET, TYPE_EXPENSE, TYPE_INCOME,
    TYPE_REPAYMENT, export_history,
)
from tests.profile_fixtures import WALLET_CREDIT, WALLET_PRIMARY, WALLET_SECONDARY, seed_profile


class TestExportHistory(unittest.TestCase):
    def test_exports_history_columns_values_and_workbook_formatting(self):
        rows = [
            {"type": TYPE_INCOME, "date": "2026-10-01", "category": None,
             "subcategory": "", "amount": 120.5, "wallet": "Μετρητά", "comment": ""},
            {"type": TYPE_EXPENSE, "date": "2026-10-02", "category": "Category B",
             "subcategory": "Item 3", "amount": 18.25, "wallet": "Κάρτα",
             "comment": "Ψώνια"},
            {"type": TYPE_REPAYMENT, "date": "2026-10-03",
             "category": None, "subcategory": None, "amount": 6.75,
             "wallet": "Μετρητά", "comment": "Επιστροφή"},
        ]
        with tempfile.TemporaryDirectory(prefix="finance_export_test_") as folder:
            target = Path(folder) / "history"
            out = export_history(rows, target)

            self.assertEqual(out, target.with_suffix(".xlsx"))
            workbook = load_workbook(out, data_only=True)
            ws = workbook[SHEET]
            self.assertEqual([cell.value for cell in ws[1]], COLUMNS)
            self.assertEqual(ws.freeze_panes, "A2")
            self.assertEqual(
                [ws.column_dimensions[column].width for column in COLUMN_WIDTHS],
                list(COLUMN_WIDTHS.values()))
            self.assertEqual(
                [cell.value for cell in ws[2]],
                ["2026-10-01", "Έσοδα", None, 120.5, None, "Μετρητά", None])
            self.assertEqual(
                [cell.value for cell in ws[3]],
                ["2026-10-02", "Category B", "Item 3", None, 18.25, "Κάρτα", "Ψώνια"])
            self.assertEqual(
                [cell.value for cell in ws[4]],
                ["2026-10-03", "Αποπληρωμή οφειλής", None, None, 6.75,
                 "Μετρητά", "Επιστροφή"])
            workbook.close()

            workbook = load_workbook(out)
            ws = workbook[SHEET]
            self.assertEqual(ws["D2"].number_format, MONEY_FORMAT)
            self.assertEqual(ws["E3"].number_format, MONEY_FORMAT)
            self.assertTrue(ws["A1"].font.bold)
            workbook.close()

    def test_empty_export_still_writes_a_header_only_workbook(self):
        with tempfile.TemporaryDirectory(prefix="finance_export_test_") as folder:
            out = export_history([], Path(folder) / "empty.xlsx")
            workbook = load_workbook(out, data_only=True)
            ws = workbook[SHEET]
            self.assertEqual([cell.value for cell in ws[1]], COLUMNS)
            self.assertEqual(ws.max_row, 1)
            workbook.close()

    def test_full_history_golden_xlsx_and_wallet_preset_codes_roundtrip(self):
        with tempfile.TemporaryDirectory(prefix="finance_m0_golden_") as folder:
            app = AppController(Path(folder) / "golden.db")
            subs = seed_profile(app.db)
            source_id = app.db.get_sources()[0]["id"]
            cat_id, sub_id = subs["Item 2"]

            app.db.add_income("2026-11-01", source_id, 250.0, WALLET_PRIMARY)
            app.db.add_expense("2026-11-02", cat_id, sub_id, WALLET_CREDIT,
                               amount=40.0, comment="Test expense")
            app.db.add_debt_repayment("2026-11-03", 15.5, WALLET_SECONDARY,
                                      comment="Test repay")
            app.db.add_transfer("2026-11-04", WALLET_PRIMARY, WALLET_SECONDARY,
                                50.0, comment="Move")

            history = app.db.get_full_history()
            self.assertEqual(
                set(history[0].keys()),
                {"date", "type", "category", "subcategory", "amount", "wallet", "comment"},
            )
            self.assertEqual([r["type"] for r in history],
                             ["repayment", "expense", "income"])

            out = Path(folder) / "full.xlsx"
            res = app.export_history(out)
            self.assertTrue(res.ok, res.message)

            wb = load_workbook(out, data_only=True)
            self.assertEqual(wb.sheetnames, ["Ιστορικό", "Μεταφορές", "Λογαριασμοί"])
            ws = wb["Ιστορικό"]
            self.assertEqual([c.value for c in ws[1]],
                             ["Ημερομηνία", "Κατηγορία", "Υποκατηγορία",
                              "Έσοδα", "Έξοδα", "Λογαριασμός", "Σχόλια"])
            self.assertEqual([c.value for c in ws[2]],
                             ["2026-11-03", "Αποπληρωμή οφειλής", None,
                              None, 15.5, "Account B", "Test repay"])
            self.assertEqual([c.value for c in ws[3]],
                             ["2026-11-02", "Category A", "Item 2",
                              None, 40.0, "Credit account", "Test expense"])
            self.assertEqual([c.value for c in ws[4]],
                             ["2026-11-01", "Έσοδα", "Source A",
                              250.0, None, "Account A", None])
            wb.close()

            # Wallet preset codes round-trip: code -> flags -> detect/get -> code
            flag_names = ("can_receive_income", "can_pay_expenses", "can_repay_debt",
                          "tracks_balance", "expense_reduces_balance", "included_in_net")
            for code, preset in C.WALLET_PRESETS.items():
                flags_dict = {k: bool(v) for k, v in zip(flag_names, preset[:6])}
                flags_dict["debt_source"] = preset[6] == C.ROLE_DEBT_SOURCE
                self.assertEqual(app.settings.detect_wallet_preset(flags_dict), code)
                wallet_row = {k: int(v) for k, v in zip(flag_names, preset[:6])}
                wallet_row["role"] = preset[6]
                self.assertEqual(app.settings.get_wallet_preset(wallet_row), code)

            custom_flags = {k: False for k in flag_names}
            custom_flags["debt_source"] = False
            self.assertEqual(app.settings.detect_wallet_preset(custom_flags),
                             C.WALLET_PRESET_CUSTOM)
