"""M1 cleanup & housekeeping verification tests (v1.1.0).

Covers:
  - M1.1: `services.app_info` version/name exports and startup banner logging.
  - M1.2: `Database.update_subcategory_properties` preserves stored `group_name`
          when omitted, while still honoring explicit updates or clears.
  - M1.3: AST guard ensuring no `test_*` method in `tests/` starts with a bare `return`.
  - M1.6: Verification that legacy `mentos` identifiers are absent from code/tests/dev_tools.
"""
from __future__ import annotations

import ast
import tempfile
import unittest
from pathlib import Path

from model.database import Database
from services import app_info, app_logging

PROJECT_ROOT = Path(__file__).resolve().parent.parent


class AppInfoAndLoggingTests(unittest.TestCase):
    """Verify M1.1 single-source version metadata and English startup banner."""

    def test_app_info_exports_name_and_version(self) -> None:
        self.assertEqual(app_info.APP_NAME, "Finance Tracker")
        self.assertRegex(app_info.__version__, r"^\d+\.\d+\.\d+$")

    def test_startup_log_includes_version_in_english(self) -> None:
        with tempfile.TemporaryDirectory(prefix="ft_appinfo_log_") as tmp:
            log_path = app_logging.setup_logging(Path(tmp), console=False)
            self.addCleanup(app_logging.shutdown_logging)
            app_logging.log_startup_info()
            app_logging.shutdown_logging()
            content = log_path.read_text(encoding="utf-8")
        self.assertIn(app_info.APP_NAME, content)
        self.assertIn(app_info.__version__, content)
        self.assertIn("Starting", content)
        self.assertIn("Data directory:", content)


class SubcategoryGroupPreservationTests(unittest.TestCase):
    """Verify M1.2 data-preservation requirement for `group_name`."""

    def test_update_subcategory_properties_preserves_group_name_when_omitted(self) -> None:
        with tempfile.TemporaryDirectory(prefix="ft_group_keep_") as tmp:
            db = Database(Path(tmp) / "finance.db")
            w_extra = db.add_wallet("Extra")
            cat_id = db.add_category("Subscriptions")
            sub_id = db.add_subcategory(cat_id, "Music", fixed_price=9.99)
            db.update_subcategory_properties(sub_id, group_name="Media", comment_hint="Monthly")

            # Omitting group_name must leave the stored value untouched even when
            # additional_wallet_id and comment_hint change.
            db.update_subcategory_properties(
                sub_id, additional_wallet_id=w_extra, comment_hint="Family plan"
            )
            row = db.get_subcategory(sub_id)
            self.assertEqual(row["group_name"], "Media")
            self.assertEqual(row["additional_wallet_id"], w_extra)
            self.assertEqual(row["comment_hint"], "Family plan")

            # Explicitly passing group_name=None still clears it.
            db.update_subcategory_properties(
                sub_id, additional_wallet_id=w_extra, group_name=None, comment_hint="Family plan"
            )
            row = db.get_subcategory(sub_id)
            self.assertIsNone(row["group_name"])


class DisabledTestGuardTests(unittest.TestCase):
    """Verify M1.3: no test function or method body begins with a bare `return`."""

    def test_no_test_function_starts_with_bare_return(self) -> None:
        offenders: list[str] = []
        tests_dir = PROJECT_ROOT / "tests"
        for path in sorted(tests_dir.glob("test_*.py")):
            tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
            for node in ast.walk(tree):
                if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name.startswith("test_"):
                    body = node.body
                    # Skip an optional leading docstring before inspecting the first executable statement.
                    first_idx = 0
                    if (
                        body
                        and isinstance(body[0], ast.Expr)
                        and isinstance(body[0].value, ast.Constant)
                        and isinstance(body[0].value.value, str)
                    ):
                        first_idx = 1
                    if first_idx < len(body):
                        stmt = body[first_idx]
                        if isinstance(stmt, ast.Return) and stmt.value is None:
                            rel = path.relative_to(PROJECT_ROOT).as_posix()
                            offenders.append(f"{rel}:{stmt.lineno} ({node.name})")
        self.assertEqual(
            offenders,
            [],
            "Disabled test(s) starting with bare return found:\n" + "\n".join(offenders),
        )


class LegacyTraceCleanupTests(unittest.TestCase):
    """Verify M1.6: legacy personal migration files and `mentos` traces are absent."""

    def test_legacy_migration_files_removed(self) -> None:
        self.assertFalse((PROJECT_ROOT / "dev_tools" / "local_profile_migration.py").exists())
        self.assertFalse((PROJECT_ROOT / "tests" / "test_local_profile_migration.py").exists())

    def test_no_mentos_identifiers_in_code_or_dev_tools(self) -> None:
        search_roots = ("main.py", "model", "controller", "services", "view", "dev_tools", "tests")
        hits: list[str] = []
        for entry in search_roots:
            target = PROJECT_ROOT / entry
            paths = [target] if target.is_file() else sorted(target.rglob("*.py"))
            for path in paths:
                if path.name == Path(__file__).name:
                    continue
                text = path.read_text(encoding="utf-8")
                for lineno, line in enumerate(text.splitlines(), 1):
                    if "mentos" in line.lower():
                        rel = path.relative_to(PROJECT_ROOT).as_posix()
                        hits.append(f"{rel}:{lineno}")
        self.assertEqual(hits, [], "Legacy 'mentos' references found:\n" + "\n".join(hits))


if __name__ == "__main__":
    unittest.main()
