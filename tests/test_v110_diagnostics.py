"""M9 tests: privacy-safe diagnostics report, home-path masking, and AboutDialog UI layout."""
from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from controller.app_controller import AppController
from services import app_info, currency, i18n
from services.diagnostics import build_diagnostics_report, format_file_size, mask_home_path
from tests.test_i18n import _safe_destroy_root, collect_layout_violations
from view import theme
from view.main_window import MainWindow
from view.widgets.about_dialog import AboutDialog


class DiagnosticsServiceTests(unittest.TestCase):
    """Verify `services/diagnostics.py` report contents, path masking, and strict user-data privacy."""

    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory(prefix="ft_m9_diag_")
        self.addCleanup(self.temp.cleanup)
        self.app = AppController(Path(self.temp.name) / "finance.db")

    def test_mask_home_path_handles_windows_and_posix_paths(self) -> None:
        win_home = Path(r"C:\Users\Alice")
        self.assertEqual(
            mask_home_path(r"C:\Users\Alice\AppData\Roaming\FinanceTracker", home=win_home),
            r"~\AppData\Roaming\FinanceTracker",
        )
        self.assertEqual(
            mask_home_path(r"c:\users\alice\logs", home=win_home),
            r"~\logs",
        )
        self.assertEqual(mask_home_path(r"C:\Users\Alice", home=win_home), "~")
        # Unrelated path with similar prefix must not be partially masked
        self.assertEqual(
            mask_home_path(r"C:\Users\Alice2\data", home=win_home),
            r"C:\Users\Alice2\data",
        )

        posix_home = Path("/home/bob")
        self.assertEqual(
            mask_home_path("/home/bob/.local/share/FinanceTracker", home=posix_home),
            "~/.local/share/FinanceTracker",
        )
        self.assertEqual(mask_home_path("", home=posix_home), "")
        self.assertEqual(mask_home_path(None, home=posix_home), "")

    def test_format_file_size(self) -> None:
        self.assertEqual(format_file_size(0), "0 B")
        self.assertEqual(format_file_size(512), "512 B")
        self.assertEqual(format_file_size(2048), "2.0 KB")
        self.assertEqual(format_file_size(2 * 1024 * 1024), "2.00 MB")

    def test_report_contains_versions_schema_counts_and_never_leaks_user_content(self) -> None:
        sentinels = {
            "wallet": "SECRET_WALLET_ZEBRA_991",
            "source": "SECRET_SOURCE_ORION_772",
            "category": "SECRET_CAT_PHOENIX_334",
            "subcategory": "SECRET_SUB_QUARTZ_556",
            "comment": "SECRET_COMMENT_PRIVATE_NOTE_889",
        }
        wid = self.app.db.add_wallet(sentinels["wallet"], opening_balance_cents=12345)
        sid = self.app.db.add_source(sentinels["source"])
        cid = self.app.db.add_category(sentinels["category"])
        sub_id = self.app.db.add_subcategory(cid, sentinels["subcategory"])
        self.app.db.add_income("2026-06-01", sid, 987.65, wid)
        self.app.db.add_expense("2026-06-02", cid, sub_id, wid, amount=42.10, comment=sentinels["comment"])
        self.app.db.create_manual_backup()

        info = self.app.get_diagnostics_info()
        report = build_diagnostics_report(info)

        # Structural metadata present
        self.assertIn(app_info.__version__, report)
        self.assertIn("Schema version (PRAGMA user_version): 2", report)
        self.assertIn("wallets: 1", report)
        self.assertIn("sources: 1", report)
        self.assertIn("categories: 1", report)
        self.assertIn("subcategories: 1", report)
        self.assertIn("income: 1", report)
        self.assertIn("expenses: 1", report)
        self.assertIn("Backups count: 1", report)

        # Zero leakage of user-entered names, comments, or amounts
        for label, secret in sentinels.items():
            self.assertNotIn(secret, report, f"Diagnostics leaked {label} value")
        self.assertNotIn("987.65", report)
        self.assertNotIn("42.10", report)


class AboutDialogUiTests(unittest.TestCase):
    """GUI tests for AboutDialog layout in both languages/themes and clipboard copy action."""

    def setUp(self) -> None:
        self._prev_lang = i18n.get_language()
        self._prev_curr = currency.get_currency()
        self.addCleanup(i18n.set_language, self._prev_lang)
        self.addCleanup(currency.set_currency, self._prev_curr)
        self.temp = tempfile.TemporaryDirectory(prefix="ft_m9_ui_")
        self.addCleanup(self.temp.cleanup)

    def test_about_dialog_layout_both_languages_and_themes_and_copy(self) -> None:
        app = AppController(Path(self.temp.name) / "about.db")
        app.onboarding.mark_done()
        all_violations: list[str] = []
        for mode in ("dark", "light"):
            theme.apply(mode)
            win = MainWindow(app)
            win.geometry("1000x720")
            win.withdraw()
            try:
                for lang in ("el", "en"):
                    i18n.set_language(lang)
                    dlg = AboutDialog(win, app)
                    try:
                        dlg.deiconify()
                        all_violations.extend(
                            collect_layout_violations(dlg, label=f"{mode}:{lang}:about")
                        )
                        if mode == "dark" and lang == "en":
                            dlg._copy_diagnostics()
                            clip = dlg.clipboard_get()
                            self.assertIn(app_info.__version__, clip)
                            self.assertIn("Schema version (PRAGMA user_version): 2", clip)
                    finally:
                        dlg.destroy()
            finally:
                _safe_destroy_root(win)
        self.assertEqual(all_violations, [], "\n".join(all_violations))


if __name__ == "__main__":
    unittest.main()
