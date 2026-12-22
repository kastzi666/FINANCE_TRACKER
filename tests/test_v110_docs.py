"""M10 tests: release version sync, required docs presence, and README relative image-link verification."""
from __future__ import annotations

import re
import unittest
from pathlib import Path

from services import app_info

PROJECT_ROOT = Path(__file__).resolve().parent.parent

_HTML_COMMENT_RE = re.compile(r"<!--.*?-->", re.DOTALL)
_MD_IMAGE_RE = re.compile(r"!\[[^\]]*\]\(([^)]+)\)")


class ReleaseDocsTests(unittest.TestCase):
    """Verify v1.1.0 release documentation deliverables and link integrity."""

    def test_version_is_bumped_to_1_1_0(self) -> None:
        self.assertEqual(app_info.__version__, "1.1.0")
        iss_text = (PROJECT_ROOT / "installer" / "FinanceTracker.iss").read_text(encoding="utf-8")
        self.assertIn('#define AppVersion "1.1.0"', iss_text)

    def test_required_release_documents_exist(self) -> None:
        for rel in (
            "README.md",
            "APP_REPORT.md",
            "CHANGELOG.md",
            "CONTRIBUTING.md",
            "docs/screenshots/README.md",
        ):
            path = PROJECT_ROOT / rel
            self.assertTrue(path.is_file(), f"Missing release document: {rel}")
            self.assertTrue(path.read_text(encoding="utf-8").strip(), f"Empty document: {rel}")

    def test_every_live_relative_image_link_in_readme_resolves(self) -> None:
        readme_text = (PROJECT_ROOT / "README.md").read_text(encoding="utf-8")
        # Strip HTML comments (commented screenshot placeholder block is intentionally inactive)
        active_text = _HTML_COMMENT_RE.sub("", readme_text)
        broken: list[str] = []
        for match in _MD_IMAGE_RE.finditer(active_text):
            target = match.group(1).strip().split()[0]
            if target.startswith(("http://", "https://", "data:")):
                continue
            resolved = (PROJECT_ROOT / target).resolve()
            if not resolved.is_file():
                broken.append(target)
        self.assertEqual(
            broken,
            [],
            f"Broken relative image link(s) in README.md: {broken}",
        )


if __name__ == "__main__":
    unittest.main()
