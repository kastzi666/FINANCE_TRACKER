"""Tests for the offline legacy profile migration CLI helper (dev_tools/local_profile_migration.py)."""
from __future__ import annotations

import contextlib
import io
import json
import sqlite3
import tempfile
import unittest
from pathlib import Path

from dev_tools.local_profile_migration import migrate


def _run_migrate(database_path: Path, config_path: Path, *, apply: bool) -> Path | None:
    """Execute migrate() with stdout captured so CLI messages do not pollute unittest output."""
    with contextlib.redirect_stdout(io.StringIO()):
        return migrate(database_path, config_path, apply=apply)


class LocalProfileMigrationTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        root = Path(self.temp.name)
        self.database = root / "legacy.sqlite"
        self.config = root / "mapping.json"
        conn = sqlite3.connect(self.database)
        conn.executescript("""
            CREATE TABLE sources(id INTEGER PRIMARY KEY, name TEXT NOT NULL);
            CREATE TABLE categories(id INTEGER PRIMARY KEY, name TEXT NOT NULL);
            CREATE TABLE subcategories(
                id INTEGER PRIMARY KEY, category_id INTEGER NOT NULL, name TEXT NOT NULL,
                fixed_price_cents INTEGER, additional_wallet_id TEXT,
                group_name TEXT, comment_hint TEXT);
            CREATE TABLE income(
                id INTEGER PRIMARY KEY, date TEXT NOT NULL, source_id INTEGER NOT NULL,
                amount INTEGER NOT NULL, money_type TEXT NOT NULL CHECK(money_type IN ('old-a')));
            CREATE TABLE expenses(
                id INTEGER PRIMARY KEY AUTOINCREMENT, date TEXT NOT NULL, category_id INTEGER NOT NULL,
                subcategory_id INTEGER NOT NULL, payment_method TEXT NOT NULL
                    CHECK(payment_method IN ('old-a','old-b')),
                quantity INTEGER, unit_price INTEGER, amount INTEGER NOT NULL,
                additional_amount INTEGER DEFAULT 0, additional_wallet_id TEXT, comment TEXT);
            CREATE TABLE debt_repayments(
                id INTEGER PRIMARY KEY, date TEXT NOT NULL, amount INTEGER NOT NULL,
                money_type TEXT NOT NULL CHECK(money_type IN ('old-a')), comment TEXT);
            INSERT INTO sources VALUES (7, 'Source A');
            INSERT INTO categories VALUES (9, 'Category A');
            INSERT INTO subcategories VALUES (11, 9, 'Item A', 250, 'old-b', 'Group A', 'Note A');
            INSERT INTO income VALUES (13, '2026-01-02', 7, 1000, 'old-a');
            INSERT INTO expenses VALUES (17, '2026-01-03', 9, 11, 'old-b', 2, 250, 500, 300, 'old-b', 'note');
            INSERT INTO debt_repayments VALUES (19, '2026-01-04', 200, 'old-a', 'repayment');
        """)
        conn.commit()
        conn.close()
        self.config.write_text(json.dumps({
            "wallets": {
                "old-a": {"name": "Account A", "can_repay_debt": True},
                "old-b": {"name": "Account B"},
                "old-unused": {"name": "Account C", "can_pay_expenses": False},
            },
            "debt_source": "old-b",
            "additional_allocation": {"Item A": "old-a"},
        }), encoding="utf-8")

    def open_db(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.database)
        self.addCleanup(conn.close)
        return conn

    def test_dry_run_does_not_change_database(self) -> None:
        with self.open_db() as conn:
            before = conn.execute("SELECT id, money_type FROM income").fetchall()
        self.assertIsNone(_run_migrate(self.database, self.config, apply=False))
        with self.open_db() as conn:
            self.assertEqual(conn.execute("SELECT id, money_type FROM income").fetchall(), before)
            self.assertNotIn("wallets", {
                row[0] for row in conn.execute(
                    "SELECT name FROM sqlite_master WHERE type='table'")})

    def test_apply_preserves_rows_totals_ids_and_additional_allocation(self) -> None:
        backup = _run_migrate(self.database, self.config, apply=True)
        self.assertTrue(backup and backup.is_file())
        with self.open_db() as conn:
            conn.row_factory = sqlite3.Row
            self.assertEqual(conn.execute("PRAGMA integrity_check").fetchone()[0], "ok")
            self.assertEqual(tuple(conn.execute(
                "SELECT id, date, source_id, amount FROM income").fetchone()),
                (13, "2026-01-02", 7, 1000))
            expense = conn.execute(
                "SELECT id, date, category_id, subcategory_id, amount, additional_amount, "
                "additional_wallet_id, comment "
                "FROM expenses").fetchone()
            self.assertEqual(tuple(expense),
                             (17, "2026-01-03", 9, 11, 500, 300,
                              conn.execute("SELECT id FROM wallets WHERE name='Account B'").fetchone()[0],
                              "note"))
            self.assertEqual(conn.execute("SELECT id FROM debt_repayments").fetchone()[0], 19)
            self.assertEqual(conn.execute(
                "SELECT SUM(amount + additional_amount) FROM expenses").fetchone()[0], 800)
            self.assertEqual(tuple(conn.execute(
                "SELECT additional_wallet_id,group_name,comment_hint FROM subcategories WHERE id=11"
            ).fetchone()), (
                conn.execute("SELECT id FROM wallets WHERE name='Account B'").fetchone()[0],
                "Group A", "Note A"))
            self.assertEqual(conn.execute(
                "SELECT COUNT(*) FROM _local_profile_migration").fetchone()[0], 1)

    def test_repeat_apply_is_idempotent(self) -> None:
        _run_migrate(self.database, self.config, apply=True)
        self.assertIsNone(_run_migrate(self.database, self.config, apply=True))
        with self.open_db() as conn:
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM income").fetchone()[0], 1)
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM wallets").fetchone()[0], 3)

    def test_apply_preserves_autoincrement_sequence(self) -> None:
        with self.open_db() as conn:
            conn.execute("INSERT INTO expenses VALUES "
                         "(23, '2026-01-05', 9, 11, 'old-b', 1, 250, 250, 0, NULL, 'deleted')")
            conn.execute("DELETE FROM expenses WHERE id=23")
        _run_migrate(self.database, self.config, apply=True)
        with self.open_db() as conn:
            new_id = conn.execute(
                "INSERT INTO expenses(date,category_id,subcategory_id,payment_method,amount) "
                "VALUES ('2026-01-06',9,11,'unused',100)").lastrowid
            self.assertEqual(new_id, 24)

    def test_failed_migration_rolls_back_schema_and_data(self) -> None:
        with self.open_db() as conn:
            conn.execute("ALTER TABLE expenses ADD COLUMN unexpected_data TEXT")
            conn.execute("UPDATE expenses SET unexpected_data='keep'")
        with self.assertRaisesRegex(ValueError, "columns not safely handled"):
            _run_migrate(self.database, self.config, apply=True)
        with self.open_db() as conn:
            self.assertEqual(conn.execute(
                "SELECT id, unexpected_data FROM expenses").fetchone(), (17, "keep"))
            self.assertNotIn("wallets", {
                row[0] for row in conn.execute(
                    "SELECT name FROM sqlite_master WHERE type='table'")})
            self.assertEqual(conn.execute("SELECT id, amount, money_type FROM income").fetchone(),
                             (13, 1000, "old-a"))
        self.assertEqual(len(list(self.database.parent.glob("legacy.pre-profile-*.db"))), 1)

    def test_legacy_schema_without_wallet_metadata_keeps_configured_allocation(self) -> None:
        db_path = Path(self.temp.name) / "older.sqlite"
        config_path = Path(self.temp.name) / "older-mapping.json"
        conn = sqlite3.connect(db_path)
        conn.executescript("""
            CREATE TABLE sources(id INTEGER PRIMARY KEY, name TEXT NOT NULL);
            CREATE TABLE categories(id INTEGER PRIMARY KEY, name TEXT NOT NULL);
            CREATE TABLE subcategories(
                id INTEGER PRIMARY KEY, category_id INTEGER NOT NULL,
                name TEXT NOT NULL, fixed_price_cents INTEGER);
            CREATE TABLE income(
                id INTEGER PRIMARY KEY, date TEXT NOT NULL, source_id INTEGER NOT NULL,
                amount INTEGER NOT NULL, money_type TEXT NOT NULL);
            CREATE TABLE expenses(
                id INTEGER PRIMARY KEY, date TEXT NOT NULL, category_id INTEGER NOT NULL,
                subcategory_id INTEGER NOT NULL, payment_method TEXT NOT NULL,
                quantity INTEGER, unit_price INTEGER, amount INTEGER NOT NULL,
                voucher_amount INTEGER NOT NULL DEFAULT 0, comment TEXT);
            INSERT INTO sources VALUES (4, 'Source A');
            INSERT INTO categories VALUES (6, 'Category A');
            INSERT INTO subcategories VALUES (8, 6, 'Item A', 250);
            INSERT INTO income VALUES (10, '2026-01-02', 4, 1000, 'old-a');
            INSERT INTO expenses VALUES (12, '2026-01-03', 6, 8, 'old-b', 2, 250, 500, 300, 'note');
        """)
        conn.commit()
        conn.close()
        config_path.write_text(json.dumps({
            "wallets": {"old-a": {"name": "Account A"}, "old-b": {"name": "Account B"}},
            "additional_allocation": {"Item A": "old-a"},
        }), encoding="utf-8")

        backup = _run_migrate(db_path, config_path, apply=True)
        self.assertTrue(backup and backup.is_file())
        migrated = sqlite3.connect(db_path)
        self.addCleanup(migrated.close)
        account_a = migrated.execute(
            "SELECT id FROM wallets WHERE name='Account A'").fetchone()[0]
        account_b = migrated.execute(
            "SELECT id FROM wallets WHERE name='Account B'").fetchone()[0]
        self.assertEqual(migrated.execute(
            "SELECT additional_wallet_id FROM subcategories WHERE id=8").fetchone()[0],
            account_a)
        expense = migrated.execute(
            "SELECT additional_amount,additional_wallet_id,payment_method,comment "
            "FROM expenses WHERE id=12"
        ).fetchone()
        self.assertEqual(expense, (300, account_a, account_b, "note"))
        self.assertEqual(migrated.execute("PRAGMA integrity_check").fetchone()[0], "ok")
        self.assertEqual(migrated.execute("PRAGMA foreign_key_check").fetchall(), [])

    def test_card_cash_voucher_and_mentos_legacy_codes_migrate_safely(self) -> None:
        db_path = Path(self.temp.name) / "payment-codes.sqlite"
        config_path = Path(self.temp.name) / "payment-codes.json"
        conn = sqlite3.connect(db_path)
        conn.executescript("""
            CREATE TABLE sources(id INTEGER PRIMARY KEY, name TEXT NOT NULL);
            CREATE TABLE categories(id INTEGER PRIMARY KEY, name TEXT NOT NULL);
            CREATE TABLE subcategories(
                id INTEGER PRIMARY KEY, category_id INTEGER NOT NULL,
                name TEXT NOT NULL, fixed_price_cents INTEGER);
            CREATE TABLE income(
                id INTEGER PRIMARY KEY, date TEXT NOT NULL, source_id INTEGER NOT NULL,
                amount INTEGER NOT NULL, money_type TEXT NOT NULL
                    CHECK(money_type IN ('CARD','CASH','VOUCHER')));
            CREATE TABLE expenses(
                id INTEGER PRIMARY KEY, date TEXT NOT NULL, category_id INTEGER NOT NULL,
                subcategory_id INTEGER NOT NULL, payment_method TEXT NOT NULL
                    CHECK(payment_method IN ('CARD','CASH','VOUCHER','MENTOS')),
                quantity INTEGER, unit_price INTEGER, amount INTEGER NOT NULL,
                voucher_amount INTEGER NOT NULL DEFAULT 0, comment TEXT);
            CREATE TABLE mentos_repayments(
                id INTEGER PRIMARY KEY, date TEXT NOT NULL, amount INTEGER NOT NULL,
                money_type TEXT NOT NULL, comment TEXT);
            INSERT INTO sources VALUES (1, 'Source A');
            INSERT INTO categories VALUES (1, 'Category A');
            INSERT INTO subcategories VALUES (1, 1, 'Item A', NULL);
            INSERT INTO income VALUES
                (1, '2026-01-01', 1, 1000, 'CARD'),
                (2, '2026-01-02', 1, 500, 'CASH'),
                (3, '2026-01-03', 1, 250, 'VOUCHER');
            INSERT INTO expenses VALUES
                (1, '2026-01-04', 1, 1, 'CARD', NULL, NULL, 400, 125, 'split'),
                (2, '2026-01-05', 1, 1, 'CASH', NULL, NULL, 200, 0, 'cash'),
                (3, '2026-01-06', 1, 1, 'VOUCHER', NULL, NULL, 100, 0, 'voucher'),
                (4, '2026-01-07', 1, 1, 'MENTOS', NULL, NULL, 300, 0, 'debt');
            INSERT INTO mentos_repayments VALUES
                (7, '2026-01-08', 100, 'CASH', 'repayment');
        """)
        conn.commit()
        conn.close()
        config = {
            "wallets": {
                "CARD": {"name": "Card"},
                "CASH": {"name": "Cash"},
                "VOUCHER": {"name": "Voucher"},
                "MENTOS": {
                    "name": "Debt source", "can_receive_income": False,
                    "can_pay_expenses": True, "can_repay_debt": False,
                    "tracks_balance": False, "expense_reduces_balance": False,
                    "included_in_net": False,
                },
            },
            "debt_source": "MENTOS",
            "additional_allocation": {"Item A": "VOUCHER"},
        }
        config["wallets"]["CASH"]["can_repay_debt"] = False
        config_path.write_text(json.dumps(config), encoding="utf-8")

        before = sqlite3.connect(db_path)
        try:
            original_tables = {row[0] for row in before.execute(
                "SELECT name FROM sqlite_master WHERE type='table'")}
        finally:
            before.close()
        with self.assertRaisesRegex(ValueError, "can_repay_debt=true"):
            _run_migrate(db_path, config_path, apply=False)
        config["wallets"]["CASH"]["can_repay_debt"] = True
        config_path.write_text(json.dumps(config), encoding="utf-8")
        self.assertIsNone(_run_migrate(db_path, config_path, apply=False))
        after_dry_run = sqlite3.connect(db_path)
        try:
            self.assertEqual({row[0] for row in after_dry_run.execute(
                "SELECT name FROM sqlite_master WHERE type='table'")}, original_tables)
            self.assertEqual(after_dry_run.execute(
                "SELECT payment_method,voucher_amount FROM expenses WHERE id=1"
            ).fetchone(), ("CARD", 125))
        finally:
            after_dry_run.close()

        backup = _run_migrate(db_path, config_path, apply=True)
        self.assertTrue(backup and backup.is_file())
        migrated = sqlite3.connect(db_path)
        try:
            wallet_ids = dict(migrated.execute("SELECT name,id FROM wallets"))
            self.assertEqual(set(wallet_ids), {"Card", "Cash", "Voucher", "Debt source"})
            self.assertEqual(migrated.execute(
                "SELECT payment_method,additional_amount,additional_wallet_id "
                "FROM expenses WHERE id=1"
            ).fetchone(), (wallet_ids["Card"], 125, wallet_ids["Voucher"]))
            self.assertEqual(migrated.execute(
                "SELECT payment_method FROM expenses WHERE id=4").fetchone()[0],
                wallet_ids["Debt source"])
            self.assertEqual(migrated.execute(
                "SELECT id,money_type,comment FROM debt_repayments WHERE id=7"
            ).fetchone(), (7, wallet_ids["Cash"], "repayment"))
            self.assertEqual(migrated.execute(
                "SELECT role,expense_reduces_balance FROM wallets WHERE id=?",
                (wallet_ids["Debt source"],)).fetchone(), ("debt_source", 0))
            self.assertEqual(migrated.execute("PRAGMA integrity_check").fetchone()[0], "ok")
            self.assertEqual(migrated.execute("PRAGMA foreign_key_check").fetchall(), [])
        finally:
                migrated.close()

    def test_legacy_voucher_amount_requires_a_wallet_allocation(self) -> None:
        db_path = Path(self.temp.name) / "unallocated-voucher.sqlite"
        config_path = Path(self.temp.name) / "unallocated-voucher.json"
        conn = sqlite3.connect(db_path)
        conn.executescript("""
            CREATE TABLE sources(id INTEGER PRIMARY KEY, name TEXT NOT NULL);
            CREATE TABLE categories(id INTEGER PRIMARY KEY, name TEXT NOT NULL);
            CREATE TABLE subcategories(
                id INTEGER PRIMARY KEY, category_id INTEGER NOT NULL,
                name TEXT NOT NULL, fixed_price_cents INTEGER);
            CREATE TABLE income(
                id INTEGER PRIMARY KEY, date TEXT NOT NULL, source_id INTEGER NOT NULL,
                amount INTEGER NOT NULL, money_type TEXT NOT NULL);
            CREATE TABLE expenses(
                id INTEGER PRIMARY KEY, date TEXT NOT NULL, category_id INTEGER NOT NULL,
                subcategory_id INTEGER NOT NULL, payment_method TEXT NOT NULL,
                quantity INTEGER, unit_price INTEGER, amount INTEGER NOT NULL,
                voucher_amount INTEGER NOT NULL DEFAULT 0, comment TEXT);
            INSERT INTO sources VALUES (1, 'Source A');
            INSERT INTO categories VALUES (1, 'Category A');
            INSERT INTO subcategories VALUES (1, 1, 'Item A', NULL);
            INSERT INTO expenses VALUES
                (1, '2026-01-04', 1, 1, 'CARD', NULL, NULL, 400, 125, 'split');
        """)
        conn.commit()
        conn.close()
        config_path.write_text(json.dumps({
            "wallets": {"CARD": {"name": "Card"}},
        }), encoding="utf-8")

        with self.assertRaisesRegex(ValueError, "additional_allocation"):
            _run_migrate(db_path, config_path, apply=False)
        unchanged = sqlite3.connect(db_path)
        try:
            self.assertEqual(unchanged.execute(
                "SELECT voucher_amount FROM expenses WHERE id=1").fetchone()[0], 125)
            self.assertNotIn("wallets", {
                row[0] for row in unchanged.execute(
                    "SELECT name FROM sqlite_master WHERE type='table'")})
        finally:
            unchanged.close()


if __name__ == "__main__":
    unittest.main()
