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
        raw = ISS_PATH.read_text(encoding="utf-8")
        lines = _non_comment_lines(raw)
        joined = "\n".join(lines)

        self.assertIn('#define AppVersion "1.0.0"', joined)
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


if __name__ == "__main__":
    unittest.main(verbosity=2)
