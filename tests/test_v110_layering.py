"""M3 tests: SQL latest-transactions query, AST view layering guard, controller facades, and public DB APIs."""
from __future__ import annotations

import ast
import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest import mock

from controller.app_controller import AppController
from model.database import Database

ROOT = Path(__file__).resolve().parent.parent
VIEW_DIR = ROOT / "view"
IMPORT_CONTROLLER_PATH = ROOT / "controller" / "import_controller.py"


def _legacy_latest_transactions(db: Database, limit: int = 5) -> list[dict]:
    """Reference implementation matching the pre-M3 Python merge-and-sort algorithm."""
    income = [dict(r) for r in db.get_income()]
    expenses = [dict(r) for r in db.get_expenses()]
    transfers = [dict(r) for r in db.get_transfers()]
    rows = []
    for r in income:
        rows.append({
            "date": r["date"], "id": r["id"], "type": "income",
            "label": r["source"], "amount": r["amount"], "signed": r["amount"],
        })
    for r in expenses:
        rows.append({
            "date": r["date"], "id": r["id"], "type": "expense",
            "label": r["subcategory"], "amount": r["amount"] + r["additional_amount"],
            "signed": -(r["amount"] + r["additional_amount"]),
        })
    for r in transfers:
        rows.append({
            "date": r["date"], "id": r["id"], "type": "transfer",
            "label": f"{r['from_wallet']} ⇄ {r['to_wallet']}",
            "amount": r["amount"], "signed": 0,
        })
    rows.sort(key=lambda r: (r["date"], r["id"]), reverse=True)
    return rows[:limit]


class LatestTransactionsSqlTests(unittest.TestCase):
    """Verify `Database.get_latest_transactions` matches the legacy Python sort on all edge cases."""

    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory(prefix="ft_m3_latest_")
        self.addCleanup(self.temp.cleanup)
        self.db_path = Path(self.temp.name) / "finance.db"
        self.app = AppController(self.db_path)
        self.db = self.app.db

    def test_empty_database_returns_empty_list(self) -> None:
        self.assertEqual(self.db.get_latest_transactions(5), [])
        self.assertEqual(self.app.get_latest_transactions(5), [])

    def test_equivalence_with_same_date_and_same_id_ties_and_additional_amounts(self) -> None:
        cash = self.db.add_wallet("Cash", can_receive_income=True, can_pay_expenses=True,
                                  can_repay_debt=True, tracks_balance=True,
                                  expense_reduces_balance=True, included_in_net=True)
        bank = self.db.add_wallet("Bank", can_receive_income=True, can_pay_expenses=True,
                                  can_repay_debt=True, tracks_balance=True,
                                  expense_reduces_balance=True, included_in_net=True)
        salary = self.db.add_source("Salary")
        bonus = self.db.add_source("Bonus")
        food = self.db.add_category("Food")
        groceries = self.db.add_subcategory(food, "Groceries")
        coffee = self.db.add_subcategory(food, "Coffee", additional_wallet_id=bank)

        # All three tables start at id=1 on the exact same date -> tie order must be income, expense, transfer.
        inc1 = self.db.add_income("2026-05-10", salary, 1000, bank)
        exp1 = self.db.add_expense("2026-05-10", food, groceries, cash, amount=25.50)
        tr1 = self.db.add_transfer("2026-05-10", bank, cash, 100)
        self.assertEqual((inc1, exp1, tr1), (1, 1, 1))

        # Newer and older entries, plus an expense with additional_amount to verify effective total.
        self.db.add_expense("2026-05-12", food, coffee, cash, amount=4.00,
                            additional_amount=1.50, additional_wallet_id=bank)
        self.db.add_income("2026-05-09", bonus, 200, bank)
        self.db.add_transfer("2026-05-12", cash, bank, 50)
        self.db.add_income("2026-05-11", salary, 500, cash)

        for limit in (0, 1, 3, 5, 10):
            expected = _legacy_latest_transactions(self.db, limit)
            actual_db = self.db.get_latest_transactions(limit)
            actual_app = self.app.get_latest_transactions(limit)
            self.assertEqual(actual_db, expected, f"Mismatch for limit={limit}")
            self.assertEqual(actual_app, expected, f"AppController mismatch for limit={limit}")

        # Explicitly verify the same-date/same-id tie order on 2026-05-10.
        same_day = [r for r in self.db.get_latest_transactions(10) if r["date"] == "2026-05-10"]
        self.assertEqual([r["type"] for r in same_day], ["income", "expense", "transfer"])

        # Negative limit returns an empty list rather than unbounded SQLite LIMIT -1.
        self.assertEqual(self.db.get_latest_transactions(-3), [])

    def test_app_controller_delegates_to_database(self) -> None:
        sentinel = [{"date": "2026-05-01", "id": 1, "type": "income",
                     "label": "Salary", "amount": 100, "signed": 100}]
        with mock.patch.object(self.app.db, "get_latest_transactions",
                               return_value=sentinel) as mocked:
            result = self.app.get_latest_transactions(7)
        mocked.assert_called_once_with(7)
        self.assertEqual(result, sentinel)


class ViewLayeringAstTests(unittest.TestCase):
    """AST guard ensuring no module under `view/` reaches into `app.db` directly."""

    @staticmethod
    def _is_app_db_access(node: ast.Attribute) -> bool:
        if node.attr != "db":
            return False
        target = node.value
        if isinstance(target, ast.Name) and target.id in {"app", "_app"}:
            return True
        if isinstance(target, ast.Attribute) and target.attr in {"app", "_app"}:
            return True
        return False

    def test_views_never_access_app_db(self) -> None:
        violations: list[str] = []
        for path in sorted(VIEW_DIR.rglob("*.py")):
            source = path.read_text(encoding="utf-8")
            tree = ast.parse(source, filename=str(path))
            for node in ast.walk(tree):
                if isinstance(node, ast.Attribute) and self._is_app_db_access(node):
                    rel = path.relative_to(ROOT).as_posix()
                    violations.append(f"{rel}:{node.lineno}")
        self.assertEqual(
            violations,
            [],
            f"Direct app.db access found in view layer: {', '.join(violations)}",
        )


class ControllerFacadeAndPublicDbApiTests(unittest.TestCase):
    """Verify the new M3 controller facades and `ImportController`'s public `Database` usage."""

    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory(prefix="ft_m3_facades_")
        self.addCleanup(self.temp.cleanup)
        self.db_path = Path(self.temp.name) / "finance.db"
        self.app = AppController(self.db_path)

    def test_app_controller_read_only_path_properties_and_backup_folder(self) -> None:
        self.assertEqual(self.app.db_path, self.db_path)
        self.assertEqual(self.app.data_dir, self.db_path.parent)
        self.assertEqual(self.app.get_backup_folder(), self.db_path.parent / "backups")
        with self.assertRaises(AttributeError):
            self.app.db_path = Path("other.db")  # type: ignore[misc]
        with self.assertRaises(AttributeError):
            self.app.data_dir = Path("other")  # type: ignore[misc]

    def test_settings_wallets_with_balances_and_expense_all_subcategories(self) -> None:
        cash = self.app.db.add_wallet("Cash", opening_balance_cents=5000)
        cat_a = self.app.db.add_category("Food")
        cat_b = self.app.db.add_category("Transport")
        sub_a = self.app.db.add_subcategory(cat_a, "Bread")
        sub_b = self.app.db.add_subcategory(cat_b, "Metro")

        wallets = self.app.settings.get_wallets_with_balances()
        self.assertEqual(len(wallets), 1)
        self.assertEqual(wallets[0]["id"], cash)
        self.assertAlmostEqual(wallets[0]["balance"], 50.0)

        subs = self.app.expenses.get_all_subcategories_by_id()
        self.assertEqual(set(subs.keys()), {sub_a, sub_b})
        self.assertEqual(subs[sub_a]["name"], "Bread")
        self.assertEqual(subs[sub_b]["category_id"], cat_b)

    def test_stats_get_full_history_optional_month_filter(self) -> None:
        cash = self.app.db.add_wallet("Cash")
        src = self.app.db.add_source("Salary")
        self.app.db.add_income("2026-04-05", src, 100, cash)
        self.app.db.add_income("2026-05-05", src, 200, cash)

        all_rows = self.app.stats.get_full_history()
        may_rows = self.app.stats.get_full_history("2026-05")
        self.assertEqual(len(all_rows), 2)
        self.assertEqual(len(may_rows), 1)
        self.assertEqual(may_rows[0]["date"], "2026-05-05")

    def test_database_open_connection_configures_row_factory_fk_and_fold(self) -> None:
        with closing(self.app.db.open_connection()) as conn:
            self.assertIs(conn.row_factory, sqlite3.Row)
            self.assertEqual(conn.execute("PRAGMA foreign_keys").fetchone()[0], 1)
            folded = conn.execute("SELECT fold(?)", ("Καφές",)).fetchone()[0]
            self.assertEqual(folded, "καφεσ")

    def test_import_controller_uses_public_database_apis(self) -> None:
        source = IMPORT_CONTROLLER_PATH.read_text(encoding="utf-8")
        tree = ast.parse(source, filename=str(IMPORT_CONTROLLER_PATH))
        for node in ast.walk(tree):
            if isinstance(node, ast.Attribute):
                self.assertNotEqual(
                    node.attr, "_backup_database",
                    "ImportController must call public create_pre_import_backup()",
                )
                if isinstance(node.value, ast.Name) and node.value.id == "sqlite3":
                    self.assertNotEqual(
                        node.attr, "connect",
                        "ImportController must use Database.open_connection()",
                    )

        cash = self.app.db.add_wallet("Cash")
        src = self.app.db.add_source("Salary")
        parsed = self.app.importer.parse_rows(
            "income",
            [["2026-05-01", "Salary", "100", "Cash"]],
            {"date": 0, "source": 1, "amount": 2, "wallet": 3},
        )
        plan = self.app.importer.build_plan("income", parsed, {})
        with mock.patch.object(
            self.app.db, "create_pre_import_backup", wraps=self.app.db.create_pre_import_backup
        ) as mocked_backup:
            res = self.app.importer.apply_plan(plan, {0})
        self.assertTrue(res.ok, res.message)
        mocked_backup.assert_called_once_with()
        self.assertEqual(len(self.app.db.get_income()), 1)
        self.assertEqual(self.app.db.get_income()[0]["money_type"], cash)
        self.assertEqual(self.app.db.get_income()[0]["source_id"], src)


if __name__ == "__main__":
    unittest.main(verbosity=2)
