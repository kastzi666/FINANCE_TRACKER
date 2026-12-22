"""Tests for M5: 3 clean account types over existing wallet flags, dynamic descriptions,
legacy Custom preservation, and flag-to-preset recomputation."""
from __future__ import annotations

from pathlib import Path
import tempfile
import unittest

import customtkinter as ctk

from controller.app_controller import AppController
from model import constants as C
from services import i18n
from view import theme
from view.settings_view import SettingsView
from view.widgets import history_tree


class AccountTypesHeadlessTests(unittest.TestCase):
    """Tk-free checks for bilingual account-type labels, descriptions, and preset detection."""

    def setUp(self) -> None:
        self._prev_lang = i18n.get_language()
        self.addCleanup(i18n.set_language, self._prev_lang)

    def test_preset_labels_and_descriptions_exist_in_el_and_en(self):
        expected_labels = {
            "en": {
                C.WALLET_PRESET_STANDARD: "Regular account",
                C.WALLET_PRESET_TRACKING: "Tracking only (excluded from net)",
                C.WALLET_PRESET_DEBT: "Credit / debt source",
                C.WALLET_PRESET_CUSTOM: "Custom",
            },
            "el": {
                C.WALLET_PRESET_STANDARD: "Κανονικός λογαριασμός",
                C.WALLET_PRESET_TRACKING: "Μόνο παρακολούθηση (εκτός καθαρού)",
                C.WALLET_PRESET_DEBT: "Πίστωση / πηγή οφειλής",
                C.WALLET_PRESET_CUSTOM: "Προσαρμοσμένος",
            },
        }
        for lang, expected in expected_labels.items():
            i18n.set_language(lang)
            labels = C.wallet_preset_labels()
            self.assertEqual(labels, expected)
            descs = C.wallet_preset_descriptions()
            self.assertEqual(set(descs), set(expected))
            for code, desc in descs.items():
                self.assertTrue(desc.strip(), f"Empty description for {lang}:{code}")
            # Greek and English descriptions must be distinct
            if lang == "el":
                el_descs = dict(descs)
            else:
                en_descs = dict(descs)
        for code in expected_labels["en"]:
            self.assertNotEqual(el_descs[code], en_descs[code])


class AccountTypesViewTests(unittest.TestCase):
    """UI tests for SettingsView wallet type dropdown, description, and advanced flags."""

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
        self.temp = tempfile.TemporaryDirectory(prefix="finance_m5_types_")
        self.addCleanup(self.temp.cleanup)
        self.app = AppController(Path(self.temp.name) / "m5.db")

    def _make_view(self, lang: str = "en") -> SettingsView:
        i18n.set_language(lang)
        view = SettingsView(self.root, self.app)
        self.addCleanup(view.destroy)
        return view

    def test_new_wallet_defaults_to_regular_with_three_types_and_collapsed_advanced(self):
        view = self._make_view("en")
        labels = C.wallet_preset_labels()
        descs = C.wallet_preset_descriptions()

        self.assertEqual(view.advanced_frame.winfo_manager(), "")
        self.assertEqual(view.advanced_toggle.cget("text"), "Advanced (individual flags) ▾")
        self.assertEqual(
            list(view.wallet_preset.cget("values")),
            [labels[c] for c in C.WALLET_BASE_PRESETS],
        )
        self.assertNotIn(labels[C.WALLET_PRESET_CUSTOM], view.wallet_preset.cget("values"))
        self.assertEqual(view.wallet_preset.get(), labels[C.WALLET_PRESET_STANDARD])
        self.assertEqual(view.wallet_preset_desc.cget("text"), descs[C.WALLET_PRESET_STANDARD])
        self.assertEqual(
            self.app.settings.detect_wallet_preset(view._wallet_values()),
            C.WALLET_PRESET_STANDARD,
        )

    def test_dropdown_hides_custom_for_standard_and_shows_custom_for_legacy_custom_wallet(self):
        # Create one standard wallet and one legacy custom wallet (non-preset flags)
        std_res = self.app.settings.save_wallet(None, "Checking", {
            "can_receive_income": True, "can_pay_expenses": True,
            "can_repay_debt": True, "tracks_balance": True,
            "expense_reduces_balance": True, "included_in_net": True,
            "debt_source": False, "opening_balance": "0",
        })
        custom_res = self.app.settings.save_wallet(None, "Legacy Special", {
            "can_receive_income": True, "can_pay_expenses": False,
            "can_repay_debt": False, "tracks_balance": True,
            "expense_reduces_balance": False, "included_in_net": True,
            "debt_source": False, "opening_balance": "0",
        })
        self.assertTrue(std_res.ok and custom_res.ok)

        view = self._make_view("en")
        labels = C.wallet_preset_labels()
        descs = C.wallet_preset_descriptions()

        # Selecting the standard wallet shows only the 3 clean types
        view._select_wallet(std_res.data)
        self.assertEqual(
            list(view.wallet_preset.cget("values")),
            [labels[c] for c in C.WALLET_BASE_PRESETS],
        )
        self.assertEqual(view.wallet_preset.get(), labels[C.WALLET_PRESET_STANDARD])
        self.assertEqual(view.wallet_preset_desc.cget("text"), descs[C.WALLET_PRESET_STANDARD])

        # Selecting the legacy custom wallet includes Custom and preserves its flags
        view._select_wallet(custom_res.data)
        self.assertEqual(
            list(view.wallet_preset.cget("values")),
            [labels[c] for c in (*C.WALLET_BASE_PRESETS, C.WALLET_PRESET_CUSTOM)],
        )
        self.assertEqual(view.wallet_preset.get(), labels[C.WALLET_PRESET_CUSTOM])
        self.assertEqual(view.wallet_preset_desc.cget("text"), descs[C.WALLET_PRESET_CUSTOM])
        self.assertEqual(view.checks["can_pay_expenses"].get(), 0)
        self.assertEqual(view.checks["included_in_net"].get(), 1)

    def test_description_updates_per_type_in_el_and_en(self):
        for lang in ("el", "en"):
            view = self._make_view(lang)
            labels = C.wallet_preset_labels()
            descs = C.wallet_preset_descriptions()
            for code in C.WALLET_BASE_PRESETS:
                view._apply_wallet_preset(labels[code])
                self.assertEqual(view.wallet_preset.get(), labels[code])
                self.assertEqual(view.wallet_preset_desc.cget("text"), descs[code])

    def test_toggling_individual_flag_recomputes_preset_and_updates_dropdown(self):
        view = self._make_view("el")
        labels = C.wallet_preset_labels()
        descs = C.wallet_preset_descriptions()

        # Starts as Regular (3 items in dropdown)
        self.assertEqual(view.wallet_preset.get(), labels[C.WALLET_PRESET_STANDARD])
        self.assertNotIn(labels[C.WALLET_PRESET_CUSTOM], view.wallet_preset.cget("values"))

        # Uncheck `can_receive_income` -> no preset matches -> flips to Custom
        view.checks["can_receive_income"].deselect()
        view._on_wallet_flag_toggled()
        self.assertEqual(view.wallet_preset.get(), labels[C.WALLET_PRESET_CUSTOM])
        self.assertIn(labels[C.WALLET_PRESET_CUSTOM], view.wallet_preset.cget("values"))
        self.assertEqual(view.wallet_preset_desc.cget("text"), descs[C.WALLET_PRESET_CUSTOM])

        # Re-check `can_receive_income` -> matches Regular again -> Custom disappears
        view.checks["can_receive_income"].select()
        view._on_wallet_flag_toggled()
        self.assertEqual(view.wallet_preset.get(), labels[C.WALLET_PRESET_STANDARD])
        self.assertNotIn(labels[C.WALLET_PRESET_CUSTOM], view.wallet_preset.cget("values"))
        self.assertEqual(view.wallet_preset_desc.cget("text"), descs[C.WALLET_PRESET_STANDARD])


if __name__ == "__main__":
    unittest.main(verbosity=2)
