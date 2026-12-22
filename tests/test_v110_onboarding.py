"""M8 tests: OS first-run language detection, starter packs, onboarding controller, empty states, and wizard UI."""
from __future__ import annotations

import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import main as app_main
from controller.app_controller import AppController
from controller.onboarding_controller import should_show_onboarding
from model import constants as C
from services import currency, i18n
from services.starter_packs import (
    PACK_ESSENTIAL,
    PACK_MINIMAL,
    PACK_NONE,
    get_expense_pack,
    get_starter_sources,
    get_suggested_accounts,
    pack_counts,
)
from tests.test_i18n import _safe_destroy_root, collect_layout_violations
from view import theme
from view.main_window import MainWindow
from view.widgets.onboarding_wizard import OnboardingWizard


class OsLanguageDetectionTests(unittest.TestCase):
    """Verify Tk-free `detect_os_language()` and first-run persistence in `main.py`."""

    def test_detect_os_language_windows_win32_greek_and_english(self) -> None:
        def _make_windll(locale_name: str):
            windll = mock.MagicMock()

            def _get_locale(buf, size):
                buf.value = locale_name
                return len(locale_name) + 1

            windll.kernel32.GetUserDefaultLocaleName.side_effect = _get_locale
            return windll

        with mock.patch("services.i18n.sys.platform", "win32"):
            with mock.patch("ctypes.windll", _make_windll("el-GR"), create=True):
                self.assertEqual(i18n.detect_os_language(), "el")
            with mock.patch("ctypes.windll", _make_windll("en-US"), create=True):
                self.assertEqual(i18n.detect_os_language(), "en")
            with mock.patch("ctypes.windll", _make_windll("de-DE"), create=True):
                self.assertEqual(i18n.detect_os_language(), "en")

    def test_detect_os_language_posix_env_and_locale_fallback(self) -> None:
        with mock.patch("services.i18n.sys.platform", "linux"):
            with mock.patch.dict(os.environ, {"LC_ALL": "el_GR.UTF-8"}, clear=True):
                self.assertEqual(i18n.detect_os_language(), "el")
            with mock.patch.dict(os.environ, {"LANG": "en_US.UTF-8"}, clear=True):
                self.assertEqual(i18n.detect_os_language(), "en")
            with mock.patch.dict(os.environ, {}, clear=True):
                with mock.patch("services.i18n.locale.getlocale", return_value=("el_GR", "UTF-8")):
                    self.assertEqual(i18n.detect_os_language(), "el")
                with mock.patch("services.i18n.locale.getlocale", return_value=("fr_FR", "UTF-8")):
                    self.assertEqual(i18n.detect_os_language(), "en")
                with mock.patch("services.i18n.locale.getlocale", side_effect=ValueError("bad")):
                    self.assertEqual(i18n.detect_os_language(), "en")

    def test_first_run_helper_sets_language_only_when_db_was_new(self) -> None:
        with tempfile.TemporaryDirectory(prefix="ft_m8_firstrun_") as folder:
            db_path = Path(folder) / "finance.db"
            self.assertFalse(db_path.exists())
            app = AppController(db_path)

            # First run persists detected language
            applied = app_main.apply_first_run_language(app, first_run=True, detected_lang="el")
            self.assertEqual(applied, "el")
            self.assertEqual(app.settings.get_preferences()["language"], "el")

            # Subsequent run does not overwrite user's stored preference
            ignored = app_main.apply_first_run_language(app, first_run=False, detected_lang="en")
            self.assertIsNone(ignored)
            self.assertEqual(app.settings.get_preferences()["language"], "el")


class StarterPackValidityTests(unittest.TestCase):
    """Ensure starter pack definitions are bilingual, non-empty, and globally unique per language."""

    def test_both_languages_present_and_subcategories_unique_within_and_across_packs(self) -> None:
        for lang in ("el", "en"):
            accounts = get_suggested_accounts(lang)
            self.assertEqual(len(accounts), 3)
            # Debt-source accounts must not be offered in onboarding
            for acc in accounts:
                self.assertNotEqual(acc["preset"], C.WALLET_PRESET_DEBT)
                self.assertIn(acc["preset"], C.WALLET_PRESETS)
                self.assertTrue(acc["name"].strip())

            sources = get_starter_sources(lang)
            self.assertEqual(len(sources), 2)
            self.assertEqual(len({s.casefold() for s in sources}), 2)

            seen_subs_across_packs: set[str] = set()
            for pack in (PACK_ESSENTIAL, PACK_MINIMAL):
                entries = get_expense_pack(pack, lang)
                self.assertGreater(len(entries), 0)
                seen_cats: set[str] = set()
                for cat, subs in entries:
                    self.assertTrue(cat.strip())
                    self.assertNotIn(cat.casefold(), seen_cats)
                    seen_cats.add(cat.casefold())
                    self.assertGreater(len(subs), 0)
                    for sub in subs:
                        self.assertTrue(sub.strip())
                        key = sub.casefold()
                        self.assertNotIn(
                            key,
                            seen_subs_across_packs,
                            f"Duplicate subcategory {sub!r} in lang={lang}",
                        )
                        seen_subs_across_packs.add(key)

            self.assertEqual(get_expense_pack(PACK_NONE, lang), [])
            self.assertEqual(pack_counts(PACK_ESSENTIAL, lang), (7, 19))
            self.assertEqual(pack_counts(PACK_MINIMAL, lang), (4, 4))
            self.assertEqual(pack_counts(PACK_NONE, lang), (0, 0))


class OnboardingControllerTests(unittest.TestCase):
    """Verify `should_show_onboarding` truthiness matrix and idempotent `OnboardingController.apply`."""

    def setUp(self) -> None:
        self._prev_lang = i18n.get_language()
        self._prev_curr = currency.get_currency()
        self.addCleanup(i18n.set_language, self._prev_lang)
        self.addCleanup(currency.set_currency, self._prev_curr)
        self.temp = tempfile.TemporaryDirectory(prefix="ft_m8_ctrl_")
        self.addCleanup(self.temp.cleanup)
        self.app = AppController(Path(self.temp.name) / "finance.db")

    def test_should_show_onboarding_truthiness_matrix(self) -> None:
        # Fresh empty DB -> True
        self.assertTrue(should_show_onboarding(self.app))

        # DB with onboarding_done = true -> False
        self.app.onboarding.mark_done()
        self.assertFalse(should_show_onboarding(self.app))

        # DB with a wallet -> False even if onboarding_done is false
        app_w = AppController(Path(self.temp.name) / "with_wallet.db")
        app_w.db.add_wallet("Cash")
        self.assertFalse(should_show_onboarding(app_w))

        # DB with only a source -> False
        app_s = AppController(Path(self.temp.name) / "with_source.db")
        app_s.db.add_source("Salary")
        self.assertFalse(should_show_onboarding(app_s))

        # DB with only a category -> False
        app_c = AppController(Path(self.temp.name) / "with_cat.db")
        app_c.db.add_category("Food")
        self.assertFalse(should_show_onboarding(app_c))

    def test_apply_creates_expected_rows_and_second_run_is_idempotent(self) -> None:
        plan = {
            "language": "en",
            "currency": "USD",
            "accounts": [
                {"name": "Bank account", "preset": C.WALLET_PRESET_STANDARD, "opening_balance": "1250,50"},
                {"name": "Cash", "preset": C.WALLET_PRESET_STANDARD, "opening_balance": "-15,00"},
                {"name": "Savings", "preset": C.WALLET_PRESET_TRACKING, "opening_balance": ""},
            ],
            "category_pack": PACK_MINIMAL,
            "include_sources": True,
        }
        res = self.app.onboarding.apply(plan)
        self.assertTrue(res.ok, res.message)
        self.assertEqual(
            res.data["created"],
            {"wallets": 3, "categories": 4, "subcategories": 4, "sources": 2},
        )
        self.assertEqual(
            res.data["skipped"],
            {"wallets": 0, "categories": 0, "subcategories": 0, "sources": 0},
        )
        self.assertEqual(self.app.settings.get_preferences()["onboarding_done"], "true")
        self.assertEqual(self.app.settings.get_preferences()["currency"], "USD")
        self.assertFalse(should_show_onboarding(self.app))

        wallets = {w["name"]: w for w in self.app.settings.get_wallets()}
        self.assertEqual(self.app.settings.get_wallet_preset(wallets["Bank account"]), C.WALLET_PRESET_STANDARD)
        self.assertEqual(wallets["Bank account"]["opening_balance_cents"], 125050)
        self.assertEqual(wallets["Cash"]["opening_balance_cents"], -1500)
        self.assertEqual(self.app.settings.get_wallet_preset(wallets["Savings"]), C.WALLET_PRESET_TRACKING)
        self.assertEqual(wallets["Savings"]["included_in_net"], 0)

        # Second run with the same plan creates nothing and reports skips
        res2 = self.app.onboarding.apply(plan)
        self.assertTrue(res2.ok, res2.message)
        self.assertEqual(
            res2.data["created"],
            {"wallets": 0, "categories": 0, "subcategories": 0, "sources": 0},
        )
        self.assertEqual(
            res2.data["skipped"],
            {"wallets": 3, "categories": 4, "subcategories": 4, "sources": 2},
        )

    def test_apply_skips_preexisting_items_case_insensitively_without_error(self) -> None:
        self.app.db.add_wallet("bank account")
        self.app.db.add_source("SALARY")
        cat_id = self.app.db.add_category("housing")
        self.app.db.add_subcategory(cat_id, "BILLS")

        res = self.app.onboarding.apply({
            "language": "en",
            "currency": "EUR",
            "accounts": [
                {"name": "Bank account", "preset": C.WALLET_PRESET_STANDARD},
                {"name": "Cash", "preset": C.WALLET_PRESET_STANDARD},
            ],
            "category_pack": PACK_MINIMAL,
            "include_sources": True,
        })
        self.assertTrue(res.ok, res.message)
        self.assertEqual(res.data["created"], {"wallets": 1, "categories": 3, "subcategories": 3, "sources": 1})
        self.assertEqual(res.data["skipped"], {"wallets": 1, "categories": 1, "subcategories": 1, "sources": 1})

    def test_apply_validation_rejects_empty_and_duplicate_account_names(self) -> None:
        bad_empty = self.app.onboarding.apply({
            "accounts": [{"name": "   ", "preset": C.WALLET_PRESET_STANDARD}],
            "category_pack": PACK_NONE,
        })
        self.assertFalse(bad_empty.ok)
        self.assertTrue(bad_empty.validation)

        bad_dup = self.app.onboarding.apply({
            "accounts": [
                {"name": "Cash", "preset": C.WALLET_PRESET_STANDARD},
                {"name": "cash", "preset": C.WALLET_PRESET_STANDARD},
            ],
            "category_pack": PACK_NONE,
        })
        self.assertFalse(bad_dup.ok)
        self.assertTrue(bad_dup.validation)
        self.assertEqual(self.app.settings.get_wallets(), [])


class OnboardingWizardAndEmptyStateUiTests(unittest.TestCase):
    """GUI tests for OnboardingWizard steps/layout/actions and M8.2 empty-state CTAs."""

    def setUp(self) -> None:
        self._prev_lang = i18n.get_language()
        self._prev_curr = currency.get_currency()
        self.addCleanup(i18n.set_language, self._prev_lang)
        self.addCleanup(currency.set_currency, self._prev_curr)
        self.temp = tempfile.TemporaryDirectory(prefix="ft_m8_ui_")
        self.addCleanup(self.temp.cleanup)

    def test_wizard_layout_all_steps_both_languages_and_themes(self) -> None:
        app = AppController(Path(self.temp.name) / "layout.db")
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
                    app.db.set_settings({"language": lang})
                    dlg = OnboardingWizard(win, app)
                    try:
                        dlg.deiconify()
                        for step in (1, 2, 3):
                            dlg._show_step(step)
                            all_violations.extend(
                                collect_layout_violations(
                                    dlg, label=f"{mode}:{lang}:onboarding:step{step}"
                                )
                            )
                    finally:
                        dlg._finished = True
                        dlg.destroy()
            finally:
                _safe_destroy_root(win)
        self.assertEqual(all_violations, [], "\n".join(all_violations))

    def test_wizard_finish_applies_language_currency_and_skip_sets_done(self) -> None:
        # Skip path
        app_skip = AppController(Path(self.temp.name) / "skip.db")
        i18n.set_language("en")
        theme.apply("dark")
        win_skip = MainWindow(app_skip)
        win_skip.withdraw()
        try:
            dlg = OnboardingWizard(win_skip, app_skip)
            dlg._skip()
            self.assertEqual(app_skip.settings.get_preferences()["onboarding_done"], "true")
            self.assertEqual(app_skip.settings.get_wallets(), [])
        finally:
            _safe_destroy_root(win_skip)

        # Finish path with language & currency change + Step 2 validation check
        app_fin = AppController(Path(self.temp.name) / "finish.db")
        i18n.set_language("en")
        currency.set_currency("EUR")
        theme.apply("dark")
        win_fin = MainWindow(app_fin)
        win_fin.withdraw()
        try:
            dlg = OnboardingWizard(win_fin, app_fin, on_finish=win_fin._after_onboarding)
            # Step 1: switch language to Greek and currency to USD
            dlg._on_language_selected(i18n.LANGUAGE_NATIVE_NAMES["el"])
            usd_label = currency.currency_labels()["USD"]
            dlg._on_currency_selected(usd_label)

            # Step 2: duplicate name blocks Next with inline FormError
            dlg._show_step(2)
            dlg._account_rows[1]["name_entry"].delete(0, "end")
            dlg._account_rows[1]["name_entry"].insert(0, dlg._account_rows[0]["name_entry"].get())
            dlg._go_next()
            self.assertEqual(dlg._step, 2)
            self.assertTrue(dlg.form_error.cget("text"))

            # Fix duplicate name and proceed to Step 3 -> Finish
            dlg._account_rows[1]["name_entry"].delete(0, "end")
            dlg._account_rows[1]["name_entry"].insert(0, "Μετρητά")
            dlg._go_next()
            self.assertEqual(dlg._step, 3)
            dlg._pack_var.set(PACK_MINIMAL)
            dlg._go_next()

            self.assertEqual(i18n.get_language(), "el")
            self.assertEqual(currency.get_currency(), "USD")
            self.assertEqual(app_fin.settings.get_preferences()["onboarding_done"], "true")
            self.assertEqual(len(app_fin.settings.get_wallets()), 2)
            self.assertEqual(len(app_fin.db.get_categories()), 4)
            self.assertEqual(len(app_fin.db.get_sources()), 2)
        finally:
            _safe_destroy_root(win_fin)

    def test_empty_state_ctas_on_dashboard_income_and_expenses(self) -> None:
        app = AppController(Path(self.temp.name) / "empty_cta.db")
        app.onboarding.mark_done()
        i18n.set_language("en")
        theme.apply("dark")
        win = MainWindow(app)
        win.geometry("1000x720")
        win.withdraw()
        try:
            # Dashboard empty-wallets card CTA navigates to Settings new-wallet form
            win.show_view("dashboard")
            dash = win._views["dashboard"]
            self.assertIsNotNone(getattr(dash, "add_first_account_btn", None))
            dash._open_new_wallet()
            self.assertEqual(win._current, "settings")
            self.assertIsNone(win._views["settings"]._current_wallet_id)

            # Income empty sources bar is mapped when no sources exist
            win.show_view("income")
            inc = win._views["income"]
            win.update_idletasks()
            self.assertTrue(inc.no_sources_bar.winfo_manager())

            # Expense empty categories CTA exists inside dyn when no categories exist
            win.show_view("expenses")
            exp = win._views["expenses"]
            self.assertGreater(len(exp.dyn.winfo_children()), 0)
        finally:
            _safe_destroy_root(win)


if __name__ == "__main__":
    unittest.main()
