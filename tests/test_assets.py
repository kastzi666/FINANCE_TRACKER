"""Headless tests for bundled assets, PyInstaller path resolution, and splash animation math."""
from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from PIL import Image                                                        # noqa: E402

from services import resources                                               # noqa: E402
from services.splash import (BAR_SPEED, FLOAT_PERIOD, fade_alpha,            # noqa: E402
                             float_phase, progress_segment)

ASSETS = ROOT / "assets"


class TestAssetFiles(unittest.TestCase):
    def test_all_required_files_exist(self):
        for name in ("splash.png", "app.ico", "app.png"):
            with self.subTest(name=name):
                self.assertTrue((ASSETS / name).is_file(), f"λείπει το assets/{name}")

    def test_ico_contains_all_windows_sizes(self):
        with Image.open(ASSETS / "app.ico") as ico:
            sizes = set(ico.info["sizes"])
        for size in (16, 24, 32, 48, 64, 128, 256):
            with self.subTest(size=size):
                self.assertIn((size, size), sizes)

    def test_png_files_are_square_and_have_transparency(self):
        for name in ("splash.png", "app.png"):
            with self.subTest(name=name):
                with Image.open(ASSETS / name) as img:
                    self.assertEqual(img.size[0], img.size[1])
                    self.assertIn("A", img.getbands())

    def test_spec_packages_assets_and_sets_the_exe_icon(self):
        spec = (ROOT / "FinanceTracker.spec").read_text(encoding="utf-8")
        self.assertIn('("assets", "assets")', spec)
        self.assertIn('icon="assets/app.ico"', spec)
        self.assertIn('["main.py"]', spec)
        self.assertNotIn("local_profile_migration", spec)

    def test_local_migration_helper_is_not_imported_by_runtime_modules(self):
        import ast

        for path in ROOT.rglob("*.py"):
            if "tests" in path.parts or ".venv" in path.parts:
                continue
            with self.subTest(path=path.relative_to(ROOT)):
                tree = ast.parse(path.read_text(encoding="utf-8"))
                for node in ast.walk(tree):
                    if isinstance(node, ast.ImportFrom):
                        self.assertNotIn(node.module or "", ("tools.local_profile_migration",
                                                           "dev_tools.local_profile_migration"))
                    elif isinstance(node, ast.Import):
                        self.assertNotIn(
                            "tools.local_profile_migration",
                            {alias.name for alias in node.names})


class TestAssetPath(unittest.TestCase):
    def test_development_path_points_into_the_project(self):
        self.assertEqual(resources.asset_path("splash.png"), ASSETS / "splash.png")

    def test_frozen_build_uses_the_pyinstaller_folder(self):
        with tempfile.TemporaryDirectory() as tmp:
            with mock.patch.object(sys, "frozen", True, create=True), \
                 mock.patch.object(sys, "_MEIPASS", tmp, create=True):
                self.assertEqual(resources.asset_path("app.ico"), Path(tmp) / "assets" / "app.ico")


class TestSplashAnimationMath(unittest.TestCase):
    def test_fade_goes_from_zero_to_one_and_stays_in_range(self):
        self.assertEqual(fade_alpha(0, 0.4), 0.0)
        self.assertAlmostEqual(fade_alpha(0.2, 0.4), 0.5)
        self.assertEqual(fade_alpha(5, 0.4), 1.0)
        self.assertEqual(fade_alpha(-1, 0.4), 0.0)
        self.assertEqual(fade_alpha(0.1, 0), 1.0)

    def test_float_phase_is_periodic_and_bounded(self):
        self.assertAlmostEqual(float_phase(0), 0.0)
        self.assertAlmostEqual(float_phase(FLOAT_PERIOD / 4), 1.0)
        self.assertAlmostEqual(float_phase(FLOAT_PERIOD), 0.0, places=6)
        for i in range(500):
            self.assertLessEqual(abs(float_phase(i / 37)), 1.0 + 1e-9)

    def test_progress_segment_always_stays_inside_the_track(self):
        for i in range(2000):
            left, right = progress_segment(i / 100, 200.0, 64.0)
            self.assertGreaterEqual(left, 0.0)
            self.assertLessEqual(left, right)
            self.assertLessEqual(right, 200.0)

    def test_progress_segment_repeats_every_cycle(self):
        cycle = 1 / BAR_SPEED
        a, b = progress_segment(0.3, 200.0, 64.0), progress_segment(0.3 + cycle, 200.0, 64.0)
        self.assertAlmostEqual(a[0], b[0])
        self.assertAlmostEqual(a[1], b[1])

    def test_splash_palettes_and_theme_peek_and_subtitle(self):
        from model.database import Database
        from services import i18n
        from services.splash import splash_palette

        dark = splash_palette("dark")
        light = splash_palette("light")
        self.assertEqual(dark["BG"], "#14161b")
        self.assertEqual(light["BG"], "#f4f6f8")
        self.assertEqual(light["BORDER"], "#cbd2dc")
        self.assertEqual(light["TRACK"], "#dce3eb")
        self.assertEqual(light["ACCENT"], "#2563eb")
        self.assertEqual(light["TEXT"], "#1f2937")
        self.assertEqual(light["MUTED"], "#596579")
        self.assertEqual(splash_palette("unknown"), dark)

        prev_lang = i18n.get_language()
        self.addCleanup(i18n.set_language, prev_lang)
        i18n.set_language("el")
        self.assertEqual(i18n.t("splash.subtitle"), "Έσοδα · Έξοδα · Υπόλοιπα")
        i18n.set_language("en")
        self.assertEqual(i18n.t("splash.subtitle"), "Income · Expenses · Balances")

        with tempfile.TemporaryDirectory(prefix="finance_splash_theme_") as folder:
            missing_db = Path(folder) / "missing.db"
            self.assertEqual(i18n.peek_theme(missing_db), "dark")
            self.assertFalse(missing_db.exists())

            db_path = Path(folder) / "theme.db"
            db = Database(db_path)
            self.assertEqual(i18n.peek_theme(db_path), "dark")
            db.set_settings({"theme": "light"})
            self.assertEqual(i18n.peek_theme(db_path), "light")


if __name__ == "__main__":
    unittest.main(verbosity=2)
