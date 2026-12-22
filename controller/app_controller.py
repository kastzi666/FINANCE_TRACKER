"""Composition root: instantiates `Database`, `ChangeNotifier`, and all domain sub-controllers."""
from __future__ import annotations

import importlib.metadata
import platform
import sqlite3
import time
from datetime import date
from pathlib import Path
from typing import Optional

from model.database import AUTO_BACKUP_KEEP, BACKUP_KEEP, MANUAL_BACKUP_KEEP, Database
from controller.common import ChangeNotifier, Result, safe
from services.i18n import t
from controller.income_controller import IncomeController
from controller.expense_controller import ExpenseController
from controller.debt_controller import DebtController
from controller.stats_controller import StatsController
from controller.settings_controller import SettingsController
from controller.transfer_controller import TransferController
from controller.budget_controller import BudgetController
from controller.recurring_controller import RecurringController
from controller.import_controller import ImportController
from controller.onboarding_controller import OnboardingController


class AppController:
    """Top-level facade wiring sub-controllers, undo snapshots, Excel export, and backup lifecycle."""

    def __init__(self, db_path: Optional[Path] = None):
        self.db = Database(db_path)                       # opens/creates database and runs migrations
        self.notifier = ChangeNotifier()                  # shared observer notifying subscribed views
        self.income = IncomeController(self.db, self.notifier)
        self.expenses = ExpenseController(self.db, self.notifier)
        self.debt = DebtController(self.db, self.notifier)
        self.stats = StatsController(self.db)             # read-only -> does not emit change events
        self.settings = SettingsController(self.db, self.notifier)
        self.transfers = TransferController(self.db, self.notifier)
        self.budgets = BudgetController(self.db, self.notifier)
        self.recurring = RecurringController(self.db, self.notifier)
        self.importer = ImportController(self.db, self.notifier)
        self.onboarding = OnboardingController(self.db, self.notifier)

    @property
    def db_path(self) -> Path:
        """Read-only path to the active SQLite database file (for asset resolution in views)."""
        return self.db.db_path

    @property
    def data_dir(self) -> Path:
        """Read-only directory containing the active database and companion assets."""
        return self.db.db_path.parent

    @staticmethod
    def default_export_name() -> str:
        return f"finance_export_{date.today().isoformat()}.xlsx"

    @safe
    def restore_deleted(self, snapshot: dict) -> Result:
        """Undo a single deletion from its snapshot and notify views."""
        try:
            new_id = self.db.restore_deleted(snapshot)
        except sqlite3.IntegrityError:
            raise ValueError(t("app.err_restore_deleted_fk"))
        self.notifier.notify()
        return Result.success(t("app.msg_entry_restored"), new_id)

    def subscribe(self, callback) -> None:
        """Register a callback invoked whenever any mutating controller updates persistent data."""
        self.notifier.subscribe(callback)

    def get_latest_transactions(self, limit: int = 5) -> list[dict]:
        """Return the `limit` most recent income, expense, and transfer entries for the dashboard."""
        return self.db.get_latest_transactions(limit)

    def get_net_available_explanation(self) -> str:
        """Build a concise formula caption showing which wallets (and debt) compose net available funds."""
        wallets = [dict(r) for r in self.db.get_wallets()]
        included = [r["name"] for r in wallets
                    if r["tracks_balance"] and r["included_in_net"]
                    and r["role"] != "debt_source"]
        if len(included) > 3:
            base = t("dashboard.net_accounts_count", count=len(included))
        else:
            base = " + ".join(included) if included else t("dashboard.net_no_accounts")
        debt = self.db.get_debt_balance_cents()
        if debt > 0:
            base += t("dashboard.net_minus_debt")
        return base

    @safe
    def export_history(self, path) -> Result:
        """Export full transaction history, transfers, and wallet balances to an `.xlsx` workbook."""
        # Lazy import so openpyxl is loaded only when the user exports
        from services.exporter import export_history as _export

        rows = self.db.get_full_history()
        if not rows:
            raise ValueError(t("app.err_export_empty"))
        transfers = []
        for r in self.db.get_transfers():
            transfers.append({"date": r["date"], "from_wallet": r["from_wallet"],
                              "to_wallet": r["to_wallet"], "amount": r["amount"] / 100,
                              "comment": r["comment"] or ""})
        wallets = []
        balances = {w["id"]: w["balance"]
                    for w in self.db.get_balances()["wallets"]}
        for r in self.db.get_wallets():
            from model.database import from_cents
            balance = balances.get(r["id"], 0.0)
            wallets.append({"name": r["name"],
                            "opening_balance": from_cents(r["opening_balance_cents"]),
                            "balance": from_cents(balance)})
        out = _export(rows, path, transfers=transfers, wallets=wallets)
        return Result.success(t("app.msg_export_saved", path=out), out)

    @safe
    def export_history_rows(self, path, rows: list[dict], *,
                            transfers: list[dict] | None = None) -> Result:
        if not rows and not transfers:
            raise ValueError(t("app.err_export_empty"))
        from services.exporter import export_history as _export

        out = _export(rows, path, transfers=transfers)
        return Result.success(t("app.msg_export_saved", path=out), out)

    # ------------------------------------------------------------------
    #  Database backups
    # ------------------------------------------------------------------
    AUTO_BACKUP_MAX_AGE_SECONDS = 24 * 60 * 60

    def get_backup_folder(self) -> Path:
        """Return the active directory where database backups are stored."""
        return self.db.backup_folder()

    def is_custom_backup_folder(self) -> bool:
        """Return True if the user configured a non-empty custom `backup_dir`."""
        return bool(self.settings.get_preferences().get("backup_dir", "").strip())

    def get_backup_policy(self) -> dict[str, int]:
        """Return retention counts for automatic, manual, and safety backups."""
        try:
            auto_keep = int(self.settings.get_preferences().get("backup_retention", AUTO_BACKUP_KEEP))
        except (TypeError, ValueError):
            auto_keep = AUTO_BACKUP_KEEP
        return {
            "auto_keep": auto_keep,
            "manual_keep": MANUAL_BACKUP_KEEP,
            "safety_keep": BACKUP_KEEP,
        }

    def auto_backup_on_start(self) -> Result:
        """Run automatic backup at startup if enabled, user data exists, and last auto backup is >24 h old.

        Never raises: startup backup failures are returned in `Result` so the app can still open.
        """
        try:
            if self.settings.get_preferences()["auto_backup"] != "true":
                return Result.success(t("app.msg_auto_backup_disabled"))
            if not self.db.has_user_data():
                return Result.success(t("app.msg_auto_backup_skipped"))
            latest_mtime = self.db.latest_auto_backup_mtime()
            if latest_mtime is not None and (time.time() - latest_mtime) < self.AUTO_BACKUP_MAX_AGE_SECONDS:
                return Result.success(t("app.msg_auto_backup_skipped"))
            path = self.db.create_auto_backup()
        except (OSError, sqlite3.Error, ValueError) as e:
            return Result.fail(t("app.err_auto_backup_failed", error=e))
        return Result.success(t("app.msg_auto_backup_created"), path)

    def auto_backup_on_exit(self) -> Result:
        """Run automatic daily backup during window shutdown if enabled.

        Never raises: a failed backup must not block the user from closing the application
        (errors are returned in `Result` for logging).
        """
        try:
            if self.settings.get_preferences()["auto_backup"] != "true":
                return Result.success(t("app.msg_auto_backup_disabled"))
            path = self.db.create_auto_backup()
        except (OSError, sqlite3.Error, ValueError) as e:
            return Result.fail(t("app.err_auto_backup_failed", error=e))
        return Result.success(t("app.msg_auto_backup_created"), path)

    @safe
    def create_backup(self) -> Result:
        """Create an on-demand manual backup from the backup management dialog."""
        try:
            path = self.db.create_manual_backup()
        except OSError as e:                               # e.g. disk full -> user-facing message, not crash
            raise ValueError(t("app.err_create_backup_failed", error=e)) from None
        return Result.success(t("app.msg_backup_saved", name=path.name), path)

    def list_backups(self) -> list[dict]:
        """Return display-ready backup metadata `[{name, kind, date_text, size_text}]` newest-first."""
        return [{"name": b["name"], "kind": b["kind"],
                 "date_text": b["modified"].strftime("%d/%m/%Y %H:%M"),
                 "size_text": f"{max(1, round(b['size'] / 1024))} KB"}
                for b in self.db.list_backups()]

    @safe
    def delete_backup(self, name: str) -> Result:
        self.db.delete_backup(name)
        return Result.success(t("app.msg_backup_deleted"))

    @safe
    def restore_backup(self, name: str) -> Result:
        """Restore the database from a backup file without emitting `notifier.notify()`.

        `MainWindow` rebuilds all views from scratch after a restore because wallets, categories,
        sources, and language/theme preferences may all have changed.
        """
        if not name:
            raise ValueError(t("db.err_select_backup"))
        try:
            self.db.restore_backup(name)
        except OSError as e:
            raise ValueError(t("app.err_restore_backup_failed", error=e)) from None
        return Result.success(t("app.msg_restore_backup_done"))

    @safe
    def restore_backup_from_path(self, path: str | Path) -> Result:
        """Restore the database from any external SQLite backup file chosen by the user."""
        if not path:
            raise ValueError(t("db.err_select_backup"))
        try:
            self.db.restore_backup_file(path)
        except OSError as e:
            raise ValueError(t("app.err_restore_backup_failed", error=e)) from None
        return Result.success(t("app.msg_restore_backup_done"))

    # ------------------------------------------------------------------
    #  Diagnostics
    # ------------------------------------------------------------------
    def get_diagnostics_info(self) -> dict:
        """Collect privacy-safe runtime, preference, storage, and table-count metadata."""
        from services import app_logging
        from services.app_info import APP_NAME, __version__
        from services.currency import DEFAULT_CURRENCY

        try:
            ctk_version = importlib.metadata.version("customtkinter")
        except Exception:
            ctk_version = "unknown"

        prefs = self.settings.get_preferences()
        db_info = self.db.get_diagnostics_info()
        log_dir = app_logging._log_dir if app_logging._log_dir is not None else (self.data_dir / "logs")
        return {
            "app_name": APP_NAME,
            "app_version": __version__,
            "python_version": platform.python_version(),
            "os_platform": platform.platform(),
            "ctk_version": ctk_version,
            "language": prefs.get("language", "en"),
            "theme": prefs.get("theme", "dark"),
            "currency": prefs.get("currency", DEFAULT_CURRENCY),
            "schema_version": db_info["schema_version"],
            "db_size_bytes": db_info["db_size_bytes"],
            "backup_count": db_info["backup_count"],
            "table_counts": db_info["table_counts"],
            "data_dir": str(self.data_dir),
            "backup_dir": str(self.get_backup_folder()),
            "log_dir": str(log_dir),
        }