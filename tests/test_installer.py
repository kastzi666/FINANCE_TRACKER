"""Static verification tests for the Windows Inno Setup installer.

Does not execute ISCC.exe or PyInstaller and never touches user data.
"""
from __future__ import annotations

import re
import unittest
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
ISS_PATH = PROJECT_ROOT / "installer" / "FinanceTracker.iss"
BAT_PATH = PROJECT_ROOT / "installer" / "build_installer.bat"


def _non_comment_lines(text: str) -> list[str]:
    return [
        line.strip()
        for line in text.splitlines()
        if line.strip() and not line.lstrip().startswith(";")
    ]


class InstallerScriptStaticTests(unittest.TestCase):
    def test_iss_and_build_script_exist(self):
        self.assertTrue(ISS_PATH.is_file(), f"Missing {ISS_PATH}")
        self.assertTrue(BAT_PATH.is_file(), f"Missing {BAT_PATH}")

    def test_iss_metadata_version_privileges_and_bundle_source(self):
        from services import app_info

        raw = ISS_PATH.read_text(encoding="utf-8")
        lines = _non_comment_lines(raw)
        joined = "\n".join(lines)

        self.assertIn(f'#define AppVersion "{app_info.__version__}"', joined)
        self.assertRegex(joined, r"AppId=\{\{[0-9A-Fa-f-]{36}\}")
        self.assertIn("PrivilegesRequired=lowest", joined)
        self.assertIn("PrivilegesRequiredOverridesAllowed=dialog", joined)
        self.assertIn("OutputBaseFilename=FinanceTracker-Setup", joined)
        self.assertIn("OutputDir=Output", joined)
        self.assertIn(r"SetupIconFile=..\assets\app.ico", joined)
        self.assertIn("CloseApplications=yes", joined)

        # Packages the PyInstaller onedir output recursively
        self.assertIn(r'Source: "..\dist\FinanceTracker\*"; DestDir: "{app}"', joined)
        self.assertIn("recursesubdirs", joined)
        self.assertIn("ignoreversion", joined)

        # Desktop shortcut task is opt-in (unchecked by default)
        desktop_tasks = [l for l in lines if 'Name: "desktopicon"' in l]
        self.assertEqual(len(desktop_tasks), 1)
        self.assertIn("unchecked", desktop_tasks[0])

    def test_iss_never_touches_or_deletes_appdata_user_directory(self):
        raw = ISS_PATH.read_text(encoding="utf-8")
        lines = _non_comment_lines(raw)
        joined = "\n".join(lines)

        # No [InstallDelete] or [UninstallDelete] sections and no active AppData references
        self.assertNotIn("[InstallDelete]", joined)
        self.assertNotIn("[UninstallDelete]", joined)
        forbidden = re.compile(
            r"(\{userappdata\}|\{commonappdata\}|\{appdata\}|\{localappdata\}|%appdata%)",
            re.IGNORECASE,
        )
        violations = [line for line in lines if forbidden.search(line)]
        self.assertEqual(
            violations,
            [],
            "Installer directives must never reference user AppData:\n" + "\n".join(violations),
        )

    def test_build_installer_bat_locates_iscc_and_checks_dist_exe(self):
        bat = BAT_PATH.read_text(encoding="utf-8")
        self.assertIn(r"dist\FinanceTracker\FinanceTracker.exe", bat)
        self.assertIn("ISCC.exe", bat)
        self.assertIn("Inno Setup 6", bat)
        self.assertIn("FinanceTracker.iss", bat)
        self.assertIn("nopause", bat)

    def test_windows_app_user_model_id_matches_main_and_all_iss_shortcuts(self):
        import main as app_main

        self.assertEqual(app_main.APP_USER_MODEL_ID, "FinanceTracker.App.1")
        raw = ISS_PATH.read_text(encoding="utf-8")
        lines = _non_comment_lines(raw)
        joined = "\n".join(lines)
        self.assertIn(f'#define AppUserModelId "{app_main.APP_USER_MODEL_ID}"', joined)

        in_icons = False
        icon_lines = []
        for line in lines:
            if line.startswith("[") and line.endswith("]"):
                in_icons = line.lower() == "[icons]"
                continue
            if in_icons:
                icon_lines.append(line)
        self.assertGreaterEqual(len(icon_lines), 2)
        for line in icon_lines:
            self.assertIn('AppUserModelID: "{#AppUserModelId}"', line)

    def test_pyinstaller_spec_bundles_and_sets_windows_app_ico(self):
        spec_path = PROJECT_ROOT / "FinanceTracker.spec"
        spec = spec_path.read_text(encoding="utf-8")
        self.assertIn('icon="assets/app.ico"', spec)
        self.assertIn('("assets", "assets")', spec)
        self.assertTrue((PROJECT_ROOT / "assets" / "app.ico").is_file())

    def test_configure_windows_process_sets_app_user_model_id_safely(self):
        from unittest.mock import MagicMock, patch
        import main as app_main

        fake_ctypes = MagicMock()
        with patch.object(app_main.sys, "platform", "win32"), patch.dict(
            "sys.modules", {"ctypes": fake_ctypes}
        ):
            app_main._configure_windows_process()
        fake_ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID.assert_called_once_with(
            app_main.APP_USER_MODEL_ID
        )

        # Safe no-op on non-Windows platforms
        fake_ctypes.reset_mock()
        with patch.object(app_main.sys, "platform", "linux"), patch.dict(
            "sys.modules", {"ctypes": fake_ctypes}
        ):
            app_main._configure_windows_process()
        fake_ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID.assert_not_called()

    def test_apply_window_icon_sets_app_ico_and_default_on_windows(self):
        from unittest.mock import MagicMock, patch
        from view.widgets import utils as widget_utils

        win = MagicMock()
        win.winfo_exists.return_value = True
        with patch.object(widget_utils.sys, "platform", "win32"):
            widget_utils.apply_window_icon(win)

        expected_ico = str(PROJECT_ROOT / "assets" / "app.ico")
        win.iconbitmap.assert_any_call(expected_ico)
        win.iconbitmap.assert_any_call(default=expected_ico)

    def test_splash_screen_uses_toolwindow_on_windows_and_cleans_up_root(self):
        import sys
        from services.splash import SplashScreen

        try:
            splash = SplashScreen(min_seconds=0.0)
        except Exception as error:
            raise unittest.SkipTest(f"Tk display unavailable: {error}")

        try:
            self.assertIsNotNone(splash.root)
            if sys.platform == "win32":
                self.assertEqual(int(splash.root.attributes("-toolwindow")), 1)
        finally:
            splash.destroy()
        self.assertIsNone(splash.root)


if __name__ == "__main__":
    unittest.main(verbosity=2)
