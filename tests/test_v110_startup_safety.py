"""M4 tests: startup auto-backup, integrity check & recovery, custom backup_dir & external restore,
single-instance lock & busy_timeout, startup recurring toast, and recurring-rule taxonomy guards.

All tests operate strictly on temporary directories and never touch `%APPDATA%\\FinanceTracker\\`.
"""
from __future__ import annotations

import os
import sqlite3
import tempfile
import time
import unittest
from contextlib import closing
from pathlib import Path
from unittest import mock

import main as app_main
from controller.app_controller import AppController
from model.database import BACKUP_KEEP, Database, MANUAL_BACKUP_KEEP, SQLITE_TIMEOUT
from services import i18n
from services.single_instance import SingleInstanceLock, should_enforce_single_instance
from services.startup_check import (
    STATUS_CORRUPT,
    STATUS_MISSING,
    STATUS_OK,
    STATUS_UNREADABLE,
    check_database_file,
    list_backup_candidates,
    quarantine_database,
    restore_from_backup,
)


class StartupAutoBackupTests(unittest.TestCase):
    """M4.1: Startup auto-backup preconditions, 24h window, and retention copy."""

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory(prefix="ft_m4_start_bak_")
        self.addCleanup(self._tmp.cleanup)
        self.db_path = Path(self._tmp.name) / "finance.db"
        self.app = AppController(self.db_path)

    def test_has_user_data_false_on_empty_and_true_for_domain_records(self) -> None:
        self.assertFalse(self.app.db.has_user_data())
        self.app.db.add_source("Salary")
        self.assertTrue(self.app.db.has_user_data())

    def test_auto_backup_on_start_skipped_when_empty_or_disabled(self) -> None:
        res_empty = self.app.auto_backup_on_start()
        self.assertTrue(res_empty.ok)
        self.assertIsNone(res_empty.data)
        self.assertEqual(self.app.list_backups(), [])

        self.app.db.add_wallet("Cash")
        self.app.db.set_settings({"auto_backup": "false"})
        res_disabled = self.app.auto_backup_on_start()
        self.assertTrue(res_disabled.ok)
        self.assertIsNone(res_disabled.data)
        self.assertEqual(self.app.list_backups(), [])

    def test_auto_backup_on_start_respects_24h_threshold_and_never_raises(self) -> None:
        self.app.db.add_wallet("Cash")

        # First startup with user data and no auto backup -> creates one.
        first = self.app.auto_backup_on_start()
        self.assertTrue(first.ok)
        self.assertIsInstance(first.data, Path)
        self.assertTrue(first.data.is_file())

        # Second startup immediately after (< 24h) -> skipped.
        second = self.app.auto_backup_on_start()
        self.assertTrue(second.ok)
        self.assertIsNone(second.data)

        # Age the auto backup file beyond 24h -> creates/overwrites backup.
        old_ts = time.time() - (25 * 3600)
        os.utime(first.data, (old_ts, old_ts))
        third = self.app.auto_backup_on_start()
        self.assertTrue(third.ok)
        self.assertIsInstance(third.data, Path)

        # Errors are captured in Result, never raised.
        os.utime(third.data, (old_ts, old_ts))
        with mock.patch.object(self.app.db, "create_auto_backup", side_effect=OSError("disk full")):
            failed = self.app.auto_backup_on_start()
        self.assertFalse(failed.ok)
        self.assertIn("disk full", failed.message)

    def test_retention_labels_and_backup_subtitle_are_bilingual(self) -> None:
        prev = i18n.get_language()
        self.addCleanup(i18n.set_language, prev)

        i18n.set_language("en")
        self.assertEqual(i18n.t("settings.backup_retention"), "Automatic backups to keep (1–365)")
        sub_en = i18n.t(
            "backup.subtitle",
            keep=7,
            manual_keep=MANUAL_BACKUP_KEEP,
            safety_keep=BACKUP_KEEP,
        )
        self.assertIn("24 h", sub_en)
        self.assertIn(str(MANUAL_BACKUP_KEEP), sub_en)
        self.assertIn(str(BACKUP_KEEP), sub_en)

        i18n.set_language("el")
        self.assertEqual(
            i18n.t("settings.backup_retention"),
            "Αυτόματα αντίγραφα που διατηρούνται (1–365)",
        )
        sub_el = i18n.t(
            "backup.subtitle",
            keep=7,
            manual_keep=MANUAL_BACKUP_KEEP,
            safety_keep=BACKUP_KEEP,
        )
        self.assertIn("24", sub_el)
        self.assertIn(str(MANUAL_BACKUP_KEEP), sub_el)
        self.assertIn(str(BACKUP_KEEP), sub_el)


class StartupIntegrityAndRecoveryTests(unittest.TestCase):
    """M4.2: Integrity check, quarantine, candidate listing, restore, and boot gate."""

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory(prefix="ft_m4_recovery_")
        self.addCleanup(self._tmp.cleanup)
        self.data_dir = Path(self._tmp.name)
        self.db_path = self.data_dir / "finance.db"

    def test_check_database_file_statuses(self) -> None:
        # Missing file -> normal first run.
        self.assertEqual(check_database_file(self.db_path).status, STATUS_MISSING)

        # Valid database -> ok.
        db = Database(self.db_path)
        db.add_wallet("Bank")
        self.assertEqual(check_database_file(self.db_path).status, STATUS_OK)

        # Truncated valid file -> corrupt.
        raw = self.db_path.read_bytes()
        trunc_path = self.data_dir / "truncated.db"
        trunc_path.write_bytes(raw[: len(raw) // 3])
        self.assertEqual(check_database_file(trunc_path).status, STATUS_CORRUPT)

        # Garbage bytes -> corrupt.
        garbage_path = self.data_dir / "garbage.db"
        garbage_path.write_bytes(b"not a sqlite file at all" * 100)
        self.assertEqual(check_database_file(garbage_path).status, STATUS_CORRUPT)

        # Simulated locked database -> unreadable (not offered corruption recovery).
        with mock.patch(
            "services.startup_check.sqlite3.connect",
            side_effect=sqlite3.OperationalError("database is locked"),
        ):
            res = check_database_file(self.db_path)
        self.assertEqual(res.status, STATUS_UNREADABLE)

    def test_quarantine_preserves_bytes_and_moves_sidecars(self) -> None:
        payload = b"corrupt-bytes-preserved"
        self.db_path.write_bytes(payload)
        wal = Path(str(self.db_path) + "-wal")
        shm = Path(str(self.db_path) + "-shm")
        wal.write_bytes(b"wal-data")
        shm.write_bytes(b"shm-data")

        quarantined = quarantine_database(self.db_path)
        self.assertFalse(self.db_path.exists())
        self.assertTrue(quarantined.is_file())
        self.assertTrue(quarantined.name.startswith("finance.corrupt-"))
        self.assertEqual(quarantined.read_bytes(), payload)
        self.assertFalse(wal.exists())
        self.assertFalse(shm.exists())
        self.assertEqual(Path(str(quarantined) + "-wal").read_bytes(), b"wal-data")
        self.assertEqual(Path(str(quarantined) + "-shm").read_bytes(), b"shm-data")

    def test_list_backup_candidates_and_restore_from_backup_end_to_end(self) -> None:
        db = Database(self.db_path)
        wid = db.add_wallet("Main")
        sid = db.add_source("Salary")
        db.add_income("2026-05-01", sid, 1000, wid)
        good_backup = db.create_manual_backup()

        # Add an invalid backup into backups/ to verify flagging.
        bad_backup = self.data_dir / "backups" / "finance.manual-20990101-000000.db"
        bad_backup.write_bytes(b"garbage")

        candidates = list_backup_candidates(self.data_dir)
        by_name = {c["name"]: c for c in candidates}
        self.assertTrue(by_name[good_backup.name]["valid"])
        self.assertFalse(by_name[bad_backup.name]["valid"])

        # Corrupt the live database file.
        corrupt_bytes = b"CORRUPTED_HEADER_DATA" * 200
        self.db_path.write_bytes(corrupt_bytes)
        self.assertEqual(check_database_file(self.db_path).status, STATUS_CORRUPT)

        # Boot thread detects corruption and requests recovery without crashing.
        boot_corrupt = app_main._Boot(lambda _s: None, db_path=self.db_path)
        boot_corrupt._run()
        self.assertTrue(boot_corrupt.needs_recovery)
        self.assertIsNone(boot_corrupt.error)
        self.assertIsNone(boot_corrupt.app)

        # Invalid backup is rejected without touching the corrupt file.
        with self.assertRaises(ValueError):
            restore_from_backup(self.data_dir, bad_backup)
        self.assertEqual(self.db_path.read_bytes(), corrupt_bytes)

        # Restore from valid backup: corrupt DB is quarantined, restored DB opens cleanly.
        quarantined, restored = restore_from_backup(self.data_dir, good_backup)
        self.assertIsNotNone(quarantined)
        self.assertEqual(quarantined.read_bytes(), corrupt_bytes)
        self.assertEqual(restored, self.db_path)
        self.assertEqual(check_database_file(self.db_path).status, STATUS_OK)

        reopened = Database(self.db_path)
        self.assertEqual(len(reopened.get_income()), 1)

    def test_decide_startup_action_gate(self) -> None:
        self.assertEqual(app_main.decide_startup_action(STATUS_MISSING), "proceed")
        self.assertEqual(app_main.decide_startup_action(STATUS_OK), "proceed")
        self.assertEqual(app_main.decide_startup_action(STATUS_CORRUPT), "recover")
        self.assertEqual(app_main.decide_startup_action(STATUS_UNREADABLE), "fatal")


class CustomBackupFolderAndExternalRestoreTests(unittest.TestCase):
    """M4.3: Custom backup_dir setting, fallback, validation, and restore from external file."""

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory(prefix="ft_m4_bakdir_")
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)
        self.db_path = self.root / "finance.db"
        self.app = AppController(self.db_path)

    def test_custom_backup_dir_lifecycle_and_save_preferences_isolation(self) -> None:
        custom_dir = self.root / "custom_backups"
        custom_dir.mkdir()

        res = self.app.settings.set_backup_dir(str(custom_dir))
        self.assertTrue(res.ok, res.message)
        self.assertEqual(self.app.get_backup_folder(), custom_dir)
        self.assertTrue(self.app.is_custom_backup_folder())

        # Saving general preferences must not wipe backup_dir.
        prefs = self.app.settings.get_preferences()
        pref_res = self.app.settings.save_preferences(prefs)
        self.assertTrue(pref_res.ok, pref_res.message)
        self.assertEqual(self.app.get_backup_folder(), custom_dir)

        # Create, list, restore, and delete all operate inside custom_dir.
        wid = self.app.db.add_wallet("Cash")
        sid = self.app.db.add_source("Job")
        self.app.db.add_income("2026-05-01", sid, 50, wid)

        created = self.app.create_backup()
        self.assertTrue(created.ok, created.message)
        self.assertEqual(created.data.parent, custom_dir)
        self.assertEqual(len(self.app.list_backups()), 1)

        self.app.db.add_income("2026-05-02", sid, 75, wid)
        self.assertEqual(len(self.app.db.get_income()), 2)

        restored = self.app.restore_backup(created.data.name)
        self.assertTrue(restored.ok, restored.message)
        self.assertEqual(len(self.app.db.get_income()), 1)
        self.assertTrue(any(custom_dir.glob("finance.before-restore-*.db")))

        # Reset back to default folder.
        reset_res = self.app.settings.set_backup_dir("")
        self.assertTrue(reset_res.ok)
        self.assertFalse(self.app.is_custom_backup_folder())
        self.assertEqual(self.app.get_backup_folder(), self.root / "backups")

    def test_set_backup_dir_validation_rejects_invalid_and_unwritable_paths(self) -> None:
        self.assertFalse(self.app.settings.set_backup_dir("relative/path").ok)
        self.assertFalse(self.app.settings.set_backup_dir(str(self.root / "does_not_exist")).ok)

        file_path = self.root / "plain_file.txt"
        file_path.write_text("hi", encoding="utf-8")
        self.assertFalse(self.app.settings.set_backup_dir(str(file_path)).ok)

        valid_dir = self.root / "ro_sim"
        valid_dir.mkdir()
        with mock.patch("controller.settings_controller.tempfile.NamedTemporaryFile",
                        side_effect=PermissionError("denied")):
            res = self.app.settings.set_backup_dir(str(valid_dir))
        self.assertFalse(res.ok)

    def test_missing_custom_folder_falls_back_to_default_on_backup(self) -> None:
        temp_dir = self.root / "vanishing_dir"
        temp_dir.mkdir()
        self.assertTrue(self.app.settings.set_backup_dir(str(temp_dir)).ok)
        temp_dir.rmdir()

        self.assertEqual(self.app.get_backup_folder(), self.root / "backups")
        res = self.app.create_backup()
        self.assertTrue(res.ok, res.message)
        self.assertEqual(res.data.parent, self.root / "backups")

    def test_restore_from_external_file_and_v102_backup_defaults(self) -> None:
        wid = self.app.db.add_wallet("Main")
        sid = self.app.db.add_source("Salary")
        self.app.db.add_income("2026-04-01", sid, 200, wid)

        # Copy DB to an arbitrary external location and strip v1.1.0 settings keys (simulate v1.0.2).
        external = self.root / "external_backup.db"
        src = sqlite3.connect(self.db_path)
        dst = sqlite3.connect(external)
        try:
            src.backup(dst)
        finally:
            dst.close()
            src.close()
        with closing(sqlite3.connect(external)) as conn:
            conn.execute("DELETE FROM app_settings WHERE key IN ('currency', 'backup_dir')")
            conn.commit()

        # Mutate current DB, then restore from external file.
        self.app.db.add_income("2026-04-02", sid, 300, wid)
        self.app.db.set_settings({"currency": "USD"})
        res = self.app.restore_backup_from_path(external)
        self.assertTrue(res.ok, res.message)
        self.assertEqual(len(self.app.db.get_income()), 1)

        prefs = self.app.settings.get_preferences()
        self.assertEqual(prefs["currency"], "EUR")
        self.assertEqual(prefs["backup_dir"], "")


class SingleInstanceAndBusyTimeoutTests(unittest.TestCase):
    """M4.4: OS-level single-instance lock, FT_ALLOW_MULTI override, and SQLite busy_timeout."""

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory(prefix="ft_m4_lock_")
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)

    def test_second_lock_fails_and_reacquire_succeeds_after_release(self) -> None:
        lock_file = self.root / "app.lock"
        lock1 = SingleInstanceLock(lock_file)
        lock2 = SingleInstanceLock(lock_file)
        self.addCleanup(lock1.release)
        self.addCleanup(lock2.release)

        self.assertTrue(lock1.acquire())
        self.assertFalse(lock2.acquire())

        lock1.release()
        self.assertTrue(lock2.acquire())
        lock2.release()

    def test_env_override_disables_single_instance_gate(self) -> None:
        self.assertTrue(should_enforce_single_instance({}))
        self.assertTrue(app_main.should_check_single_instance({}))
        self.assertFalse(should_enforce_single_instance({"FT_ALLOW_MULTI": "1"}))
        self.assertFalse(app_main.should_check_single_instance({"FT_ALLOW_MULTI": "1"}))

    def test_sqlite_busy_timeout_is_15000_ms(self) -> None:
        db = Database(self.root / "timeout.db")
        with closing(db.open_connection()) as conn:
            busy_ms = conn.execute("PRAGMA busy_timeout").fetchone()[0]
        self.assertEqual(busy_ms, SQLITE_TIMEOUT * 1000)
        self.assertEqual(busy_ms, 15000)


class StartupRecurringToastTests(unittest.TestCase):
    """M4.5: MainWindow schedules a startup info toast only when generated_recurring > 0."""

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory(prefix="ft_m4_toast_")
        self.addCleanup(self._tmp.cleanup)
        self.app = AppController(Path(self._tmp.name) / "toast.db")
        self._prev_lang = i18n.get_language()
        self.addCleanup(i18n.set_language, self._prev_lang)

    def test_main_window_shows_startup_toast_when_recurring_generated(self) -> None:
        from tests.test_i18n import _safe_destroy_root
        from view import theme
        from view.main_window import MainWindow

        i18n.set_language("en")
        theme.apply("dark")
        win = MainWindow(self.app, generated_recurring=2)
        try:
            with mock.patch("view.main_window.show_toast") as mocked_toast:
                win._show_startup_recurring_toast(2)
            mocked_toast.assert_called_once()
            args, kwargs = mocked_toast.call_args
            self.assertEqual(args[1], "Generated 2 recurring transactions")
            self.assertEqual(kwargs.get("kind"), "info")
        finally:
            _safe_destroy_root(win)


class TaxonomyRecurringGuardTests(unittest.TestCase):
    """M4.6: Refuse deleting sources, categories, and subcategories referenced by recurring rules."""

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory(prefix="ft_m4_recguard_")
        self.addCleanup(self._tmp.cleanup)
        self.db = Database(Path(self._tmp.name) / "guard.db")
        self._prev_lang = i18n.get_language()
        self.addCleanup(i18n.set_language, self._prev_lang)
        self.wid = self.db.add_wallet("Main", can_receive_income=True, can_pay_expenses=True)

    def test_delete_source_blocked_by_active_and_paused_recurring_rule(self) -> None:
        src = self.db.add_source("Salary")
        rule_id = self.db.add_recurring({
            "kind": "income", "frequency": "monthly",
            "start_date": "2026-01-01", "end_date": None, "next_due_date": "2026-06-01",
            "active": 1, "wallet_id": self.wid, "source_id": src,
            "category_id": None, "subcategory_id": None, "amount": 100000,
            "quantity": None, "additional_amount": 0, "additional_wallet_id": None, "comment": "",
        })

        i18n.set_language("en")
        with self.assertRaises(ValueError) as ctx_en:
            self.db.delete_source(src)
        self.assertIn("1 recurring rule", str(ctx_en.exception))

        # Paused rules must also block deletion.
        self.db.set_recurring_active(rule_id, False)
        i18n.set_language("el")
        with self.assertRaises(ValueError) as ctx_el:
            self.db.delete_source(src)
        self.assertIn("1 επαναλαμβανόμενη συναλλαγή", str(ctx_el.exception))

        # Removing the rule allows deletion.
        self.db.delete_recurring(rule_id)
        self.db.delete_source(src)
        self.assertEqual(self.db.get_sources(), [])

    def test_delete_subcategory_and_category_blocked_by_recurring_rules(self) -> None:
        cat = self.db.add_category("Utilities")
        sub = self.db.add_subcategory(cat, "Electricity")
        self.db.set_category_budget(cat, 200)
        self.db.set_subcategory_budget(sub, 100)

        r1 = self.db.add_recurring({
            "kind": "expense", "frequency": "monthly",
            "start_date": "2026-01-01", "end_date": None, "next_due_date": "2026-06-01",
            "active": 1, "wallet_id": self.wid, "source_id": None,
            "category_id": cat, "subcategory_id": sub, "amount": 8000,
            "quantity": None, "additional_amount": 0, "additional_wallet_id": None, "comment": "",
        })
        r2 = self.db.add_recurring({
            "kind": "expense", "frequency": "weekly",
            "start_date": "2026-01-01", "end_date": None, "next_due_date": "2026-06-01",
            "active": 0, "wallet_id": self.wid, "source_id": None,
            "category_id": cat, "subcategory_id": sub, "amount": 2000,
            "quantity": None, "additional_amount": 0, "additional_wallet_id": None, "comment": "",
        })

        i18n.set_language("en")
        with self.assertRaises(ValueError) as ctx_sub:
            self.db.delete_subcategory(sub)
        self.assertIn("2 recurring rules", str(ctx_sub.exception))

        with self.assertRaises(ValueError) as ctx_cat:
            self.db.delete_category(cat)
        self.assertIn("2 recurring rules", str(ctx_cat.exception))

        # Delete both rules -> subcategory & category deletable and budgets cleaned up.
        self.db.delete_recurring(r1)
        self.db.delete_recurring(r2)
        self.db.delete_subcategory(sub)
        cat_limits, sub_limits = self.db.get_budget_limits()
        self.assertEqual(sub_limits, {})
        self.assertIn(cat, cat_limits)

        self.db.delete_category(cat)
        cat_limits, sub_limits = self.db.get_budget_limits()
        self.assertEqual(cat_limits, {})
        self.assertEqual(sub_limits, {})
        self.assertEqual(self.db.get_categories(), [])


if __name__ == "__main__":
    unittest.main()
