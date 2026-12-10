"""Unit tests for Database and AppController backup and restore flows using temporary directories."""
from __future__ import annotations

import os
import sqlite3
import sys
import tempfile
import unittest
from datetime import datetime
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from controller.app_controller import AppController          # noqa: E402
from tests.profile_fixtures import C, seed_profile                # noqa: E402
from model import database as dbmod                           # noqa: E402
from model.database import Database                          # noqa: E402


class BackupTestCase(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory(prefix="finance_backup_test_")
        self.addCleanup(self._tmp.cleanup)
        self.folder = Path(self._tmp.name)
        self.db_path = self.folder / "test_finance.db"
        self.db = Database(self.db_path)
        seed_profile(self.db)
        self.source_id = self.db.get_sources()[0]["id"]
        self.backups = self.folder / "backups"

    # ---------- helpers ----------
    def add_income(self, amount=10) -> int:
        return self.db.add_income("2026-10-01", self.source_id, amount, C.WALLET_PRIMARY)

    def files(self, label: str) -> list[Path]:
        return sorted(self.backups.glob(f"test_finance.{label}-*.db"))

    @staticmethod
    def income_rows(path: Path) -> int:
        con = sqlite3.connect(path)
        try:
            return con.execute("SELECT COUNT(*) FROM income").fetchone()[0]
        finally:
            con.close()


class TestAutoBackup(BackupTestCase):
    def test_creates_one_file_per_day_with_a_full_copy(self):
        self.add_income()
        path = self.db.create_auto_backup()
        self.assertEqual(path.parent, self.backups)
        self.assertEqual(path.name, f"test_finance.auto-{datetime.now():%Y%m%d}.db")
        self.assertEqual(self.income_rows(path), 1)

    def test_second_backup_the_same_day_replaces_the_first(self):
        self.add_income()
        self.db.create_auto_backup()
        self.add_income()
        self.db.create_auto_backup()
        files = self.files("auto")
        self.assertEqual(len(files), 1)
        self.assertEqual(self.income_rows(files[0]), 2)         # reflects latest database state

    def test_no_temporary_files_are_left_behind(self):
        self.db.create_auto_backup()
        self.assertEqual(list(self.backups.glob("*.tmp")), [])

    def test_only_the_last_seven_days_are_kept(self):
        self.backups.mkdir(exist_ok=True)
        for day in range(1, 10):                                 # 9 older daily files (2020)
            (self.backups / f"test_finance.auto-2020010{day}.db").write_bytes(b"x")
        self.db.create_auto_backup()
        names = [f.name for f in self.files("auto")]
        self.assertEqual(len(names), dbmod.AUTO_BACKUP_KEEP)
        self.assertIn(f"test_finance.auto-{datetime.now():%Y%m%d}.db", names)

    def test_other_backup_kinds_are_not_pruned_by_auto_backups(self):
        self.backups.mkdir(exist_ok=True)
        for i in range(5):
            (self.backups / f"test_finance.pre-schema-2020010{i}-000000.db").write_bytes(b"x")
        self.db.create_auto_backup()
        self.assertEqual(len(self.files("pre-schema")), 5)

    def test_manual_backups_are_limited_separately(self):
        self.backups.mkdir(exist_ok=True)
        for i in range(12):
            (self.backups / f"test_finance.manual-202001{i:02d}-000000.db").write_bytes(b"x")
        self.db.create_manual_backup()
        self.assertEqual(len(self.files("manual")), dbmod.MANUAL_BACKUP_KEEP)


class TestListBackups(BackupTestCase):
    def test_empty_when_no_backups_folder(self):
        self.assertEqual(self.db.list_backups(), [])

    def test_kinds_and_order(self):
        self.backups.mkdir(exist_ok=True)
        old = self.backups / "test_finance.pre-schema-20200101-000000.db"
        mid = self.backups / "test_finance.manual-20200102-000000.db"
        odd = self.backups / "test_finance.something-else.db"
        for i, f in enumerate((old, mid, odd)):
            f.write_bytes(b"x")
            os.utime(f, (1_600_000_000 + i * 1000, 1_600_000_000 + i * 1000))
        items = self.db.list_backups()
        self.assertEqual([i["name"] for i in items], [odd.name, mid.name, old.name])   # newest first
        self.assertEqual([i["kind"] for i in items],
                         ["Άλλο", dbmod.BACKUP_KINDS["manual"], dbmod.BACKUP_KINDS["pre-schema"]])


class TestRestore(BackupTestCase):
    def test_restore_brings_back_the_old_state_and_keeps_a_safety_copy(self):
        self.add_income()
        manual = self.db.create_manual_backup()
        self.add_income()
        self.add_income()
        self.assertEqual(len(self.db.get_income()), 3)

        safety = self.db.restore_backup(manual.name)

        self.assertEqual(len(self.db.get_income()), 1)
        self.assertEqual(self.income_rows(safety), 3)            # pre-restore snapshot preserved
        self.assertEqual(len(self.files("before-restore")), 1)

    def test_restored_database_is_fully_usable(self):
        self.add_income()
        manual = self.db.create_manual_backup()
        self.db.restore_backup(manual.name)
        self.add_income()                                        # write succeeds after restore
        self.assertEqual(len(self.db.get_income()), 2)

    def test_missing_file_and_path_traversal_are_rejected(self):
        self.add_income()
        for name in ("nope.db", "../test_finance.db", ""):
            with self.subTest(name=name):
                with self.assertRaises(ValueError):
                    self.db.restore_backup(name)
        self.assertEqual(len(self.db.get_income()), 1)

    def test_garbage_file_is_rejected_and_data_untouched(self):
        self.add_income()
        self.backups.mkdir(exist_ok=True)
        bad = self.backups / "test_finance.manual-bad.db"
        bad.write_bytes(b"this is definitely not a sqlite database")
        with self.assertRaises(ValueError):
            self.db.restore_backup(bad.name)
        self.assertEqual(len(self.db.get_income()), 1)
        self.assertEqual(self.files("before-restore"), [])       # rejected before creating safety backup

    def test_foreign_sqlite_database_is_rejected(self):
        self.add_income()
        self.backups.mkdir(exist_ok=True)
        other = self.backups / "test_finance.manual-other.db"
        con = sqlite3.connect(other)
        con.execute("CREATE TABLE foo (id INTEGER)")
        con.commit()
        con.close()
        with self.assertRaises(ValueError):
            self.db.restore_backup(other.name)
        self.assertEqual(len(self.db.get_income()), 1)


class TestBackupController(BackupTestCase):
    def setUp(self) -> None:
        super().setUp()
        self.app = AppController(self.db_path)

    def test_auto_backup_on_exit_succeeds(self):
        res = self.app.auto_backup_on_exit()
        self.assertTrue(res.ok, res.message)
        self.assertEqual(len(self.files("auto")), 1)

    def test_auto_backup_on_exit_never_raises(self):
        for error in (OSError("disk full"), sqlite3.OperationalError("locked")):
            with self.subTest(error=type(error).__name__):
                with mock.patch.object(self.app.db, "create_auto_backup", side_effect=error):
                    res = self.app.auto_backup_on_exit()
                self.assertFalse(res.ok)
                self.assertTrue(res.message)

    def test_manual_backup_failure_becomes_a_failed_result(self):
        with mock.patch.object(self.app.db, "create_manual_backup", side_effect=OSError("disk full")):
            res = self.app.create_backup()
        self.assertFalse(res.ok)
        self.assertIn("disk full", res.message)

    def test_list_backups_returns_display_strings(self):
        self.assertTrue(self.app.create_backup().ok)
        (item,) = self.app.list_backups()
        self.assertEqual(item["kind"], dbmod.BACKUP_KINDS["manual"])
        self.assertRegex(item["date_text"], r"^\d{2}/\d{2}/\d{4} \d{2}:\d{2}$")
        self.assertRegex(item["size_text"], r"^\d+ KB$")

    def test_restore_via_controller(self):
        self.add_income()
        self.app.create_backup()
        name = self.app.list_backups()[0]["name"]
        self.add_income()
        res = self.app.restore_backup(name)
        self.assertTrue(res.ok, res.message)
        self.assertEqual(len(self.app.db.get_income()), 1)

    def test_restore_errors_become_failed_results(self):
        self.assertFalse(self.app.restore_backup("").ok)
        self.assertFalse(self.app.restore_backup("nope.db").ok)


if __name__ == "__main__":
    unittest.main(verbosity=2)