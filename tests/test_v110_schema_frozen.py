"""Schema freeze guard for v1.1.0 (UPGRADE_SPEC section 0.1).

Captures the exact table list, per-table column lists, explicit index list,
trigger list, `PRAGMA user_version`, and `PRAGMA journal_mode` of a freshly
created v1.0.2 database. This test must stay green across every v1.1.0
milestone to guarantee zero schema changes.
"""
from __future__ import annotations

import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path

from model.database import Database

# Frozen baseline schema captured from unmodified v1.0.2.
EXPECTED_USER_VERSION = 2
EXPECTED_JOURNAL_MODE = "delete"

EXPECTED_TABLES: dict[str, tuple[str, ...]] = {
    "app_settings": ("key", "value"),
    "categories": ("id", "name"),
    "category_budgets": ("category_id", "monthly_limit_cents"),
    "debt_repayments": ("id", "date", "amount", "money_type", "comment"),
    "expenses": (
        "id",
        "date",
        "category_id",
        "subcategory_id",
        "payment_method",
        "quantity",
        "unit_price",
        "amount",
        "additional_amount",
        "additional_wallet_id",
        "comment",
    ),
    "income": ("id", "date", "source_id", "amount", "money_type"),
    "recurring_transactions": (
        "id",
        "kind",
        "frequency",
        "start_date",
        "end_date",
        "next_due_date",
        "active",
        "wallet_id",
        "source_id",
        "category_id",
        "subcategory_id",
        "amount",
        "quantity",
        "additional_amount",
        "additional_wallet_id",
        "comment",
    ),
    "sources": ("id", "name"),
    "subcategories": (
        "id",
        "category_id",
        "name",
        "fixed_price_cents",
        "additional_wallet_id",
        "group_name",
        "comment_hint",
    ),
    "subcategory_budgets": ("subcategory_id", "monthly_limit_cents"),
    "transfers": (
        "id",
        "date",
        "from_wallet_id",
        "to_wallet_id",
        "amount",
        "comment",
    ),
    "wallets": (
        "id",
        "name",
        "can_receive_income",
        "can_pay_expenses",
        "can_repay_debt",
        "tracks_balance",
        "expense_reduces_balance",
        "included_in_net",
        "role",
        "opening_balance_cents",
    ),
}

EXPECTED_INDEXES: tuple[str, ...] = (
    "idx_expenses_date",
    "idx_expenses_method",
    "idx_income_date",
    "idx_transfers_date",
    "idx_wallet_single_debt_source",
)

EXPECTED_TRIGGERS: tuple[str, ...] = ()


class FrozenSchemaTests(unittest.TestCase):
    """Ensure no tables, columns, indexes, triggers, or pragmas drift in v1.1.0."""

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.db_path = Path(self._tmp.name) / "finance.db"
        self.db = Database(self.db_path)

    def test_user_version_and_journal_mode_unchanged(self) -> None:
        with closing(sqlite3.connect(self.db_path)) as conn:
            user_version = conn.execute("PRAGMA user_version").fetchone()[0]
            journal_mode = conn.execute("PRAGMA journal_mode").fetchone()[0]
        self.assertEqual(user_version, EXPECTED_USER_VERSION)
        self.assertEqual(str(journal_mode).lower(), EXPECTED_JOURNAL_MODE)

    def test_tables_and_columns_match_baseline(self) -> None:
        with closing(sqlite3.connect(self.db_path)) as conn:
            table_rows = conn.execute(
                "SELECT name FROM sqlite_master "
                "WHERE type='table' AND name NOT LIKE 'sqlite_%' "
                "ORDER BY name"
            ).fetchall()
            actual_tables = [r[0] for r in table_rows]
            self.assertEqual(actual_tables, sorted(EXPECTED_TABLES))

            for table_name, expected_cols in EXPECTED_TABLES.items():
                col_rows = conn.execute(f"PRAGMA table_info({table_name})").fetchall()
                actual_cols = tuple(r[1] for r in col_rows)
                self.assertEqual(
                    actual_cols,
                    expected_cols,
                    f"Column mismatch in table {table_name!r}",
                )

    def test_indexes_and_triggers_match_baseline(self) -> None:
        with closing(sqlite3.connect(self.db_path)) as conn:
            idx_rows = conn.execute(
                "SELECT name FROM sqlite_master "
                "WHERE type='index' AND sql IS NOT NULL "
                "ORDER BY name"
            ).fetchall()
            trig_rows = conn.execute(
                "SELECT name FROM sqlite_master "
                "WHERE type='trigger' "
                "ORDER BY name"
            ).fetchall()
        self.assertEqual(tuple(r[0] for r in idx_rows), EXPECTED_INDEXES)
        self.assertEqual(tuple(r[0] for r in trig_rows), EXPECTED_TRIGGERS)


if __name__ == "__main__":
    unittest.main()
