"""SQLite persistence layer, schema/migration definitions, and domain queries.

All monetary values are stored and calculated as integer cents (`int`) to eliminate floating-point
drift. This module is strictly UI-independent.

Structure:
  1. Helpers & filter/confirmation types (user data directory, `Decimal` cent conversion,
     accent-insensitive Unicode folding, query filters, negative-balance/surplus guard exceptions).
  2. Table DDL & schema builders.
  3. `Database`: per-operation SQLite connections, non-destructive migrations, atomic backups,
     wallets/taxonomy CRUD, income/expenses/transfers/debt repayments, balance & budget invariants,
     recurring rule projection/generation, undo snapshots, and full-history export queries.
"""
from __future__ import annotations

import logging
import os
import sqlite3
import sys
import tempfile
import unicodedata
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime, date
from decimal import Decimal, ROUND_HALF_UP
from pathlib import Path
from typing import Iterator, Optional
from uuid import uuid4

from model import constants as C
from services.currency import strip_currency_symbols
from services.i18n import t, tn

APP_NAME = "FinanceTracker"
logger = logging.getLogger("financetracker.model.database")

SEED_VERSION = 2          # schema user_version marker (2 = subcategory_budgets); no default taxonomy is seeded
SQLITE_TIMEOUT = 15       # SQLite busy timeout in seconds (15000 ms) for all read/write connections
BACKUP_KEEP = 3           # max pre-migration / pre-restore / pre-import backups retained per category
AUTO_BACKUP_KEEP = 7      # daily automatic backups retained on shutdown (configurable via app_settings)
MANUAL_BACKUP_KEEP = 10   # user-triggered manual backups retained
_UNSET = object()         # sentinel distinguishing omitted optional arguments from explicit None

class _TranslatedMap:
    """Read-only dict-like view over i18n keys, evaluated dynamically in the active language."""

    def __init__(self, key_map: dict[str, str]):
        self._map = dict(key_map)

    def __getitem__(self, code: str) -> str:
        return t(self._map[code])

    def get(self, code: str, default: Optional[str] = None) -> Optional[str]:
        return t(self._map[code]) if code in self._map else default

    def items(self):
        for code, key in self._map.items():
            yield code, t(key)

    def keys(self):
        return self._map.keys()

    def values(self):
        for key in self._map.values():
            yield t(key)

    def __contains__(self, code: object) -> bool:
        return code in self._map

    def __iter__(self):
        return iter(self._map)

    def __len__(self) -> int:
        return len(self._map)


# Backup filename prefix -> localized label shown in the restore dialog
BACKUP_KINDS = _TranslatedMap({
    "auto": "backup.kind_auto",
    "manual": "backup.kind_manual",
    "pre-schema": "backup.kind_pre_schema",
    "before-restore": "backup.kind_before_restore",
    "pre-import": "backup.kind_pre_import",
})
# Core tables required for a SQLite file to be accepted as a valid Finance Tracker backup
BACKUP_REQUIRED_TABLES = {"income", "expenses", "sources", "categories", "subcategories"}


# =====================================================================
#  1. Helpers, filters & confirmation exceptions
# =====================================================================
def get_data_dir() -> Path:
    """Return the cross-platform user data directory (`%APPDATA%/FinanceTracker` on Windows,
    `$XDG_DATA_HOME/FinanceTracker` or `~/.local/share/FinanceTracker` on Linux/macOS)."""
    if sys.platform.startswith("win"):
        base = Path(os.environ.get("APPDATA", Path.home() / "AppData" / "Roaming"))
    else:
        base = Path(os.environ.get("XDG_DATA_HOME", Path.home() / ".local" / "share"))
    path = base / APP_NAME
    path.mkdir(parents=True, exist_ok=True)
    return path


def to_cents(value) -> int:
    """Convert `'7,50'`, `7.5`, or `Decimal` to integer cents (`750`) using half-up `Decimal` rounding."""
    if isinstance(value, str):
        value = strip_currency_symbols(value).replace(",", ".").strip()
    return int((Decimal(str(value)) * 100).quantize(Decimal("1"), rounding=ROUND_HALF_UP))


def from_cents(cents: int) -> float:
    """Convert integer cents (`750`) to float euros (`7.5`) for display/serialization boundaries."""
    return (cents or 0) / 100


def fold_text(value) -> str:
    """Case-fold and strip combining diacritics (including Greek accents and final sigma) for search."""
    text = unicodedata.normalize("NFD", str(value or "").casefold())
    return "".join(ch for ch in text if not unicodedata.combining(ch))


def _like_pattern(word: str) -> str:
    """Escape SQL `LIKE` wildcards (`%`, `_`, `\\`) so user search terms match literally."""
    escaped = word.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    return f"%{escaped}%"


def _text_clauses(text: str, columns: list[str]) -> tuple[list[str], list]:
    """Build accent-insensitive `AND`-joined word clauses where each word matches at least one column."""
    clauses, params = [], []
    for word in fold_text(text).split():
        ors = " OR ".join(f"fold({col}) LIKE ? ESCAPE '\\'" for col in columns)
        clauses.append(f"({ors})")
        params += [_like_pattern(word)] * len(columns)
    return clauses, params


@dataclass(frozen=True)
class ExpenseFilter:
    """Optional search criteria and sort order for expense history queries."""
    text: str = ""
    category_id: Optional[int] = None
    payment_method: Optional[str] = None
    date_from: Optional[str] = None          # ISO YYYY-MM-DD (inclusive)
    date_to: Optional[str] = None            # ISO YYYY-MM-DD (inclusive)
    amount_from: Optional[int] = None        # cents, inclusive; matched against (amount + additional_amount)
    amount_to: Optional[int] = None          # cents, inclusive
    order_by: Optional[str] = None           # whitelisted sort key (does not count as an active filter)
    order_dir: str = "desc"                  # "asc" or "desc"

    def is_active(self) -> bool:
        return bool(self.text.strip() or self.category_id or self.payment_method
                    or self.date_from or self.date_to
                    or self.amount_from is not None or self.amount_to is not None)


@dataclass(frozen=True)
class IncomeFilter:
    """Optional search criteria and sort order for income history queries."""
    text: str = ""
    source_id: Optional[int] = None
    money_type: Optional[str] = None
    date_from: Optional[str] = None          # ISO YYYY-MM-DD (inclusive)
    date_to: Optional[str] = None            # ISO YYYY-MM-DD (inclusive)
    amount_from: Optional[int] = None        # cents, inclusive
    amount_to: Optional[int] = None          # cents, inclusive
    order_by: Optional[str] = None
    order_dir: str = "desc"

    def is_active(self) -> bool:
        return bool(self.text.strip() or self.source_id or self.money_type
                    or self.date_from or self.date_to
                    or self.amount_from is not None or self.amount_to is not None)


@dataclass(frozen=True)
class TransferFilter:
    """Optional search criteria and sort order for wallet-to-wallet transfer history queries."""
    text: str = ""
    from_wallet_id: Optional[str] = None
    to_wallet_id: Optional[str] = None
    date_from: Optional[str] = None
    date_to: Optional[str] = None
    amount_from: Optional[int] = None
    amount_to: Optional[int] = None
    order_by: Optional[str] = None
    order_dir: str = "desc"

    def is_active(self) -> bool:
        return bool(self.text.strip() or self.from_wallet_id or self.to_wallet_id
                    or self.date_from or self.date_to
                    or self.amount_from is not None or self.amount_to is not None)


@dataclass(frozen=True)
class RepaymentFilter:
    """Optional search criteria and sort order for debt repayment history queries."""
    text: str = ""                           # matched against comment text
    money_type: Optional[str] = None
    date_from: Optional[str] = None          # ISO YYYY-MM-DD (inclusive)
    date_to: Optional[str] = None            # ISO YYYY-MM-DD (inclusive)
    amount_from: Optional[int] = None        # cents, inclusive
    amount_to: Optional[int] = None          # cents, inclusive
    order_by: Optional[str] = None
    order_dir: str = "desc"

    def is_active(self) -> bool:
        return bool(self.text.strip() or self.money_type or self.date_from or self.date_to
                    or self.amount_from is not None or self.amount_to is not None)


@dataclass(frozen=True)
class NegativeBalance:
    """Describes a wallet whose balance would worsen into a negative value (amounts in cents).

    `available`: balance available prior to the operation (for expense edits, excluding the old expense).
    `after`: resulting negative balance if confirmed.
    """
    key: str
    available: int
    after: int
    label: str = ""


class NegativeBalanceConfirmationNeeded(ValueError):
    """Raised when `allow_negative=False` and an operation would both worsen a wallet's balance
    AND leave it strictly `< 0`, rolling back the transaction until the user confirms.

    Note: `Database` write methods default to `allow_negative=True` because negative balances are
    valid domain states; controllers pass `allow_negative=False` when the warning preference is on
    and retry with `allow_negative=True` after user confirmation.
    """

    def __init__(self, items: list):
        super().__init__(t("db.err_negative_balance"))
        self.items = items


class SurplusConfirmationNeeded(ValueError):
    """Raised when `allow_surplus=False` and a debt operation would create or increase a negative
    debt balance (i.e. a surplus over the borrowed amount), rolling back until confirmed.

    Subclasses `ValueError` so callers unaware of interactive confirmation handle it as a validation
    error. `surplus_cents` holds the resulting positive surplus in cents.
    """

    def __init__(self, surplus_cents: int):
        super().__init__(t("db.err_surplus_debt"))
        self.surplus_cents = surplus_cents


def _amount_clauses(f, column: str, where: list, params: list) -> None:
    """Append inclusive cent-range predicates from filter `f` onto `column` (`0` is a valid bound)."""
    if f.amount_from is not None:
        where.append(f"{column} >= ?")
        params.append(f.amount_from)
    if f.amount_to is not None:
        where.append(f"{column} <= ?")
        params.append(f.amount_to)


# Whitelisted SQL sort expressions per history entity (text sorts use accent/case-insensitive fold()).
_INCOME_SORT = {
    "date": "i.date",
    "source": "fold(s.name)",
    "amount": "i.amount",
    "wallet": "fold(COALESCE(w.name, i.money_type))",
}
_EXPENSE_SORT = {
    "date": "e.date",
    "item": "fold(sub.name)",
    "category": "fold(cat.name)",
    "amount": "(e.amount + e.additional_amount)",
    "wallet": "fold(COALESCE(w.name, e.payment_method))",
    "comment": "fold(COALESCE(e.comment, ''))",
}
_TRANSFER_SORT = {
    "date": "t.date",
    "from": "fold(wf.name)",
    "to": "fold(wt.name)",
    "amount": "t.amount",
    "comment": "fold(COALESCE(t.comment, ''))",
}
_REPAYMENT_SORT = {
    "date": "r.date",
    "amount": "r.amount",
    "wallet": "fold(COALESCE(w.name, r.money_type))",
    "comment": "fold(COALESCE(r.comment, ''))",
}


def _build_order_clause(order_by: Optional[str], order_dir: str,
                        allowed: dict[str, str], alias: str) -> str:
    """Validate sort key and direction against `allowed` and build a deterministic `ORDER BY` clause.

    Always appends a stable `date DESC, id DESC` tie-break (or `id DESC` when sorting by `date`).
    """
    key = "date" if order_by is None else str(order_by).strip().lower()
    if not key:
        key = "date"
    if key not in allowed:
        raise ValueError(t("db.err_invalid_sort", field=order_by))
    direction = (order_dir or "desc").strip().upper()
    if direction not in ("ASC", "DESC"):
        raise ValueError(t("db.err_invalid_sort_dir", direction=order_dir))
    expr = allowed[key]
    if key == "date":
        return f"ORDER BY {expr} {direction}, {alias}.id DESC"
    return f"ORDER BY {expr} {direction}, {alias}.date DESC, {alias}.id DESC"


def _expense_search_base(f: ExpenseFilter) -> tuple[str, list]:
    where, params = _text_clauses(
        f.text, ["sub.name", "cat.name", "COALESCE(e.comment, '')"])
    if f.category_id is not None:
        where.append("e.category_id = ?")
        params.append(f.category_id)
    if f.payment_method:
        where.append("e.payment_method = ?")
        params.append(f.payment_method)
    if f.date_from:
        where.append("e.date >= ?")
        params.append(f.date_from)
    if f.date_to:
        where.append("e.date <= ?")
        params.append(f.date_to)
    _amount_clauses(f, "(e.amount + e.additional_amount)", where, params)
    base = ("FROM expenses e "
            "JOIN categories cat ON cat.id = e.category_id "
            "JOIN subcategories sub ON sub.id = e.subcategory_id "
            "LEFT JOIN wallets w ON w.id=e.payment_method "
            + ("WHERE " + " AND ".join(where) if where else ""))
    return base, params


def _transfer_search_base(f: TransferFilter) -> tuple[str, list]:
    where, params = _text_clauses(f.text, ["COALESCE(t.comment,'')", "wf.name", "wt.name"])
    if f.from_wallet_id:
        where.append("t.from_wallet_id=?")
        params.append(f.from_wallet_id)
    if f.to_wallet_id:
        where.append("t.to_wallet_id=?")
        params.append(f.to_wallet_id)
    if f.date_from:
        where.append("t.date>=?")
        params.append(f.date_from)
    if f.date_to:
        where.append("t.date<=?")
        params.append(f.date_to)
    _amount_clauses(f, "t.amount", where, params)
    base = ("FROM transfers t JOIN wallets wf ON wf.id=t.from_wallet_id "
            "JOIN wallets wt ON wt.id=t.to_wallet_id "
            + ("WHERE " + " AND ".join(where) if where else ""))
    return base, params


def _repayment_search_base(f: RepaymentFilter) -> tuple[str, list]:
    where, params = _text_clauses(f.text, ["COALESCE(r.comment, '')"])
    if f.money_type:
        where.append("r.money_type = ?")
        params.append(f.money_type)
    if f.date_from:
        where.append("r.date >= ?")
        params.append(f.date_from)
    if f.date_to:
        where.append("r.date <= ?")
        params.append(f.date_to)
    _amount_clauses(f, "r.amount", where, params)
    base = ("FROM debt_repayments r LEFT JOIN wallets w ON w.id=r.money_type "
            + ("WHERE " + " AND ".join(where) if where else ""))
    return base, params


# =====================================================================
#  2. Table DDL & schema builders
# =====================================================================
def _create(name: str, exists_ok: bool) -> str:
    return f"CREATE TABLE {'IF NOT EXISTS ' if exists_ok else ''}{name}"


def _income_ddl(name: str = "income", exists_ok: bool = False) -> str:
    """Return DDL for the `income` table (`money_type` references a database-configured wallet ID)."""
    return f"""{_create(name, exists_ok)} (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    date       TEXT NOT NULL,
    source_id  INTEGER NOT NULL REFERENCES sources(id),
    amount     INTEGER NOT NULL CHECK (amount > 0),
    money_type TEXT NOT NULL
)"""


def _expenses_ddl(name: str = "expenses", exists_ok: bool = False) -> str:
    """Return DDL for the `expenses` table, supporting optional secondary wallet splits (`additional_*`)."""
    return f"""{_create(name, exists_ok)} (
    id             INTEGER PRIMARY KEY AUTOINCREMENT,
    date           TEXT NOT NULL,
    category_id    INTEGER NOT NULL REFERENCES categories(id),
    subcategory_id INTEGER NOT NULL REFERENCES subcategories(id),
    payment_method TEXT NOT NULL,
    quantity       INTEGER,
    unit_price     INTEGER,
    amount         INTEGER NOT NULL DEFAULT 0 CHECK (amount >= 0),
    additional_amount INTEGER NOT NULL DEFAULT 0 CHECK (additional_amount >= 0),
    additional_wallet_id TEXT,
    comment        TEXT
)"""


def _repayments_ddl(name: str = "debt_repayments", exists_ok: bool = True) -> str:
    """Return DDL for debt repayment entries linked to repayment-capable wallets."""
    return f"""{_create(name, exists_ok)} (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    date       TEXT NOT NULL,
    amount     INTEGER NOT NULL CHECK (amount > 0),
    money_type TEXT NOT NULL,
    comment    TEXT
)"""


# Per-table secondary indexes (recreated automatically if a table is rebuilt during migration)
INDEXES = {
    "income": ["CREATE INDEX IF NOT EXISTS idx_income_date ON income(date)"],
    "expenses": ["CREATE INDEX IF NOT EXISTS idx_expenses_date ON expenses(date)",
                 "CREATE INDEX IF NOT EXISTS idx_expenses_method ON expenses(payment_method)"],
}
_INDEX_SCRIPT = ";\n".join(sql for group in INDEXES.values() for sql in group) + ";"

def _schema() -> str:
    """Assemble the complete idempotent SQLite schema script."""
    return f"""
CREATE TABLE IF NOT EXISTS sources (
    id   INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL UNIQUE
);

CREATE TABLE IF NOT EXISTS categories (
    id   INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL UNIQUE
);

CREATE TABLE IF NOT EXISTS subcategories (
    id                INTEGER PRIMARY KEY AUTOINCREMENT,
    category_id       INTEGER NOT NULL REFERENCES categories(id),
    name              TEXT NOT NULL UNIQUE,
    fixed_price_cents INTEGER,
    additional_wallet_id TEXT,
    group_name TEXT,
    comment_hint TEXT
);

CREATE TABLE IF NOT EXISTS wallets (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL UNIQUE,
    can_receive_income INTEGER NOT NULL DEFAULT 1 CHECK (can_receive_income IN (0,1)),
    can_pay_expenses INTEGER NOT NULL DEFAULT 1 CHECK (can_pay_expenses IN (0,1)),
    can_repay_debt INTEGER NOT NULL DEFAULT 0 CHECK (can_repay_debt IN (0,1)),
    tracks_balance INTEGER NOT NULL DEFAULT 1 CHECK (tracks_balance IN (0,1)),
    expense_reduces_balance INTEGER NOT NULL DEFAULT 1 CHECK (expense_reduces_balance IN (0,1)),
    included_in_net INTEGER NOT NULL DEFAULT 1 CHECK (included_in_net IN (0,1)),
    role TEXT NOT NULL DEFAULT 'balance',
    opening_balance_cents INTEGER NOT NULL DEFAULT 0
);
CREATE UNIQUE INDEX IF NOT EXISTS idx_wallet_single_debt_source
    ON wallets(role) WHERE role='debt_source';

CREATE TABLE IF NOT EXISTS transfers (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    date TEXT NOT NULL,
    from_wallet_id TEXT NOT NULL,
    to_wallet_id TEXT NOT NULL,
    amount INTEGER NOT NULL CHECK(amount > 0),
    comment TEXT,
    CHECK(from_wallet_id <> to_wallet_id),
    FOREIGN KEY(from_wallet_id) REFERENCES wallets(id),
    FOREIGN KEY(to_wallet_id) REFERENCES wallets(id)
);
CREATE INDEX IF NOT EXISTS idx_transfers_date ON transfers(date);

CREATE TABLE IF NOT EXISTS category_budgets (
    category_id INTEGER PRIMARY KEY REFERENCES categories(id),
    monthly_limit_cents INTEGER NOT NULL CHECK(monthly_limit_cents > 0)
);

CREATE TABLE IF NOT EXISTS subcategory_budgets (
    subcategory_id INTEGER PRIMARY KEY REFERENCES subcategories(id),
    monthly_limit_cents INTEGER NOT NULL CHECK(monthly_limit_cents > 0)
);

CREATE TABLE IF NOT EXISTS recurring_transactions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    kind TEXT NOT NULL CHECK(kind IN ('income','expense')),
    frequency TEXT NOT NULL CHECK(frequency IN ('monthly','weekly')),
    start_date TEXT NOT NULL,
    end_date TEXT,
    next_due_date TEXT NOT NULL,
    active INTEGER NOT NULL DEFAULT 1,
    wallet_id TEXT NOT NULL,
    source_id INTEGER,
    category_id INTEGER,
    subcategory_id INTEGER,
    amount INTEGER,
    quantity INTEGER,
    additional_amount INTEGER NOT NULL DEFAULT 0,
    additional_wallet_id TEXT,
    comment TEXT
);

{_income_ddl(exists_ok=True)};

{_expenses_ddl(exists_ok=True)};

{_repayments_ddl()};

CREATE TABLE IF NOT EXISTS app_settings (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);

{_INDEX_SCRIPT}
"""


SCHEMA = _schema()


# =====================================================================
#  3. Database
# =====================================================================
def _net_available_cents(wallets: list[dict], balances: dict[str, int],
                         debt_balance_cents: int) -> int:
    """Compute net available funds in cents (shared by live balances and recurring projections).

    Sums tracked wallets opted into `included_in_net` (excluding `debt_source`) and subtracts any
    positive outstanding debt; a debt surplus (`debt_balance_cents < 0`) never inflates net funds.
    """
    net_c = sum(
        balances.get(w["id"], 0)
        for w in wallets
        if w["tracks_balance"] and w["included_in_net"] and w["role"] != C.ROLE_DEBT_SOURCE
    )
    return net_c - max(debt_balance_cents, 0)


def parse_iso_date(value: str) -> date:
    """Parse `YYYY-MM-DD`, `DD/MM/YYYY`, or `DD-MM-YYYY` into a `date` object."""
    text = (value or "").strip()
    for fmt in ("%Y-%m-%d", "%d/%m/%Y", "%d-%m-%Y"):
        try:
            return datetime.strptime(text, fmt).date()
        except ValueError:
            continue
    raise ValueError(f"Invalid date: {value!r}")


def normalize_iso_date(value: str) -> str:
    """Normalize `YYYY-MM-DD`, `DD/MM/YYYY`, or `DD-MM-YYYY` into an ISO `YYYY-MM-DD` string."""
    return parse_iso_date(value).isoformat()


def next_occurrence(due: date, start: date, frequency: str) -> date:
    """Advance `due` by one recurrence step (`'weekly'` or `'monthly'` anchored to `start.day`
    with end-of-month clamping, e.g. Jan 31 -> Feb 28/29 -> Mar 31)."""
    import calendar

    if frequency == "weekly":
        return date.fromordinal(due.toordinal() + 7)
    if due.month == 12:
        next_year, next_month = due.year + 1, 1
    else:
        next_year, next_month = due.year, due.month + 1
    day = min(start.day, calendar.monthrange(next_year, next_month)[1])
    return date(next_year, next_month, day)


class Database:
    """SQLite repository encapsulating schema initialization, backups, and all domain queries."""

    def __init__(self, db_path: Optional[Path] = None):
        self.db_path = Path(db_path) if db_path else get_data_dir() / "finance.db"
        self._init_schema()      # ensure tables and non-destructive column migrations
        self._initialize_seed_version()

    # ---------- Connection lifecycle ----------
    def open_connection(self) -> sqlite3.Connection:
        """Open a configured SQLite connection with `Row` factory, foreign keys, busy timeout, and `fold()` UDF.

        Callers are responsible for committing/rolling back and closing the returned connection
        (e.g. via `contextlib.closing`). Internal repository methods prefer `_conn()`.
        """
        conn = sqlite3.connect(self.db_path, timeout=SQLITE_TIMEOUT)
        conn.row_factory = sqlite3.Row
        conn.execute(f"PRAGMA busy_timeout = {SQLITE_TIMEOUT * 1000}")
        conn.execute("PRAGMA foreign_keys = ON")
        conn.create_function("fold", 1, fold_text, deterministic=True)   # accent-insensitive search UDF
        return conn

    @contextmanager
    def _conn(self) -> Iterator[sqlite3.Connection]:
        """Yield a short-lived connection with foreign keys and custom `fold()` registered;
        commits on clean exit, rolls back on exception, and always closes."""
        conn = self.open_connection()
        try:
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    # ---------- Schema initialization & migrations ----------
    def _init_schema(self) -> None:
        """Create missing tables and take a `pre-schema` backup before upgrading older databases."""
        upgrade_needed = False
        if self.db_path.exists():
            probe = sqlite3.connect(self.db_path)
            try:
                tables = {r[0] for r in probe.execute(
                    "SELECT name FROM sqlite_master WHERE type='table'")}
            finally:
                probe.close()
            if "wallets" in tables:
                probe = sqlite3.connect(self.db_path)
                try:
                    wallet_cols = {r[1] for r in probe.execute("PRAGMA table_info(wallets)")}
                    upgrade_needed = ("opening_balance_cents" not in wallet_cols
                                      or "transfers" not in tables
                                      or "category_budgets" not in tables
                                      or "subcategory_budgets" not in tables
                                      or "recurring_transactions" not in tables)
                finally:
                    probe.close()
            elif tables:
                upgrade_needed = True
        if upgrade_needed:
            try:
                self._backup_database("pre-schema")
            except Exception:
                logger.exception("Failed to create pre-schema upgrade backup")
                raise ValueError(t("db.err_pre_upgrade_backup"))
        with self._conn() as conn:
            conn.executescript(_schema())
            self._migrate(conn)

    @staticmethod
    def _migrate(conn: sqlite3.Connection) -> None:
        """Add missing columns idempotently via `ALTER TABLE` without altering existing user data."""
        additions = {
            "subcategories": {
                "additional_wallet_id": "TEXT",
                "group_name": "TEXT",
                "comment_hint": "TEXT",
            },
            "wallets": {
                "opening_balance_cents": "INTEGER NOT NULL DEFAULT 0",
            },
            "expenses": {
                "additional_amount": "INTEGER NOT NULL DEFAULT 0",
                "additional_wallet_id": "TEXT",
            },
        }
        for table, columns in additions.items():
            existing = {r["name"] for r in conn.execute(f"PRAGMA table_info({table})")}
            for name, declaration in columns.items():
                if name not in existing:
                    conn.execute(f"ALTER TABLE {table} ADD COLUMN {name} {declaration}")
        Database._normalize_recurring_dates(conn)

    @staticmethod
    def _normalize_recurring_dates(conn: sqlite3.Connection) -> None:
        """Idempotently normalize legacy DD/MM/YYYY or DD-MM-YYYY dates in `recurring_transactions` to ISO `YYYY-MM-DD`."""
        rows = conn.execute(
            "SELECT id, start_date, end_date, next_due_date FROM recurring_transactions"
        ).fetchall()
        for row in rows:
            updates = {}
            for col in ("start_date", "end_date", "next_due_date"):
                raw = row[col]
                if not raw:
                    continue
                try:
                    iso = normalize_iso_date(str(raw))
                except ValueError:
                    logger.warning(
                        "Invalid date %s=%r in recurring rule %s",
                        col, raw, row["id"],
                    )
                    continue
                if iso != raw:
                    updates[col] = iso
            if updates:
                conn.execute(
                    "UPDATE recurring_transactions SET "
                    + ",".join(f"{k}=?" for k in updates)
                    + " WHERE id=?",
                    [*updates.values(), row["id"]],
                )

    def _backup_database(self, label: str, keep: int = BACKUP_KEEP,
                         stamp_format: str = "%Y%m%d-%H%M%S") -> Path:
        """Create a consistent snapshot via SQLite's online backup API in the active backup folder.

        Writes to a `.tmp` file first and atomically replaces the target so partial backups can never
        exist on disk, then prunes older backups sharing the same `label` beyond `keep`. Falls back
        to the default `<db_dir>/backups/` folder if a custom `backup_dir` is missing or unwritable.
        """
        folder = self.backup_folder(fallback_if_unwritable=True)
        default_folder = self.default_backup_folder()
        try:
            return self._write_backup_to_folder(folder, label, keep, stamp_format)
        except OSError as exc:
            if folder == default_folder:
                raise
            logger.warning(
                "Custom backup folder %s failed (%s); falling back to default %s",
                folder, exc, default_folder,
            )
            return self._write_backup_to_folder(default_folder, label, keep, stamp_format)

    def _write_backup_to_folder(self, folder: Path, label: str, keep: int,
                                stamp_format: str) -> Path:
        """Write an atomic SQLite backup snapshot into `folder` and prune older snapshots."""
        folder.mkdir(parents=True, exist_ok=True)
        stamp = datetime.now().strftime(stamp_format)
        target = folder / f"{self.db_path.stem}.{label}-{stamp}.db"
        temp = target.with_name(target.name + ".tmp")
        src = sqlite3.connect(self.db_path, timeout=SQLITE_TIMEOUT)
        dst = sqlite3.connect(temp, timeout=SQLITE_TIMEOUT)
        try:
            src.backup(dst)
        except BaseException:
            dst.close()
            src.close()
            temp.unlink(missing_ok=True)                 # remove partial temp file on failure
            raise
        dst.close()
        src.close()
        temp.replace(target)                             # atomic replace (overwrites same-day auto backup)
        self._prune_backups(folder, label, keep)
        return target

    def _prune_backups(self, folder: Path, label: str, keep: int = BACKUP_KEEP) -> None:
        """Delete the oldest backups for `label` (plus any `-wal`/`-shm` sidecars) exceeding `keep`."""
        old = sorted(folder.glob(f"{self.db_path.stem}.{label}-*.db"))
        for f in old[:-keep]:
            for suffix in ("", "-wal", "-shm"):
                try:
                    Path(str(f) + suffix).unlink()
                except OSError:
                    pass

    @staticmethod
    def _rebuild_table(conn: sqlite3.Connection, name: str, ddl) -> None:
        """Rebuild table `name` against `ddl`: create temp table, copy overlapping named columns,
        verify row count & foreign keys, preserve `AUTOINCREMENT` sequence, swap, and recreate indexes."""
        tmp = f"{name}__new"
        conn.execute(f"DROP TABLE IF EXISTS {tmp}")      # clean up any leftover from a failed migration
        conn.execute(ddl(tmp))

        # Copy explicitly by shared column names rather than positional SELECT *
        old_cols = [r[1] for r in conn.execute(f"PRAGMA table_info({name})")]
        new_cols = [r[1] for r in conn.execute(f"PRAGMA table_info({tmp})")]
        cols = ", ".join(c for c in new_cols if c in old_cols)
        conn.execute(f"INSERT INTO {tmp} ({cols}) SELECT {cols} FROM {name}")

        n_old = conn.execute(f"SELECT COUNT(*) FROM {name}").fetchone()[0]
        n_new = conn.execute(f"SELECT COUNT(*) FROM {tmp}").fetchone()[0]
        if n_old != n_new:
            raise sqlite3.DatabaseError(
                t("db.err_migration_row_count", name=name, n_new=n_new, n_old=n_old))

        # Preserve sqlite_sequence high-water mark so historical IDs are never reused
        old_seq = conn.execute("SELECT seq FROM sqlite_sequence WHERE name=?", (name,)).fetchone()
        new_seq = conn.execute("SELECT seq FROM sqlite_sequence WHERE name=?", (tmp,)).fetchone()
        seq = max(old_seq[0] if old_seq else 0, new_seq[0] if new_seq else 0)
        if seq:
            conn.execute("DELETE FROM sqlite_sequence WHERE name=?", (tmp,))
            conn.execute("INSERT INTO sqlite_sequence(name, seq) VALUES (?, ?)", (tmp, seq))

        conn.execute(f"DROP TABLE {name}")               # also drops indexes attached to the old table
        conn.execute(f"ALTER TABLE {tmp} RENAME TO {name}")
        for sql in INDEXES.get(name, []):
            conn.execute(sql)

        if conn.execute(f"PRAGMA foreign_key_check({name})").fetchall():
            raise sqlite3.IntegrityError(t("db.err_migration_fk", name=name))

    def _initialize_seed_version(self) -> None:
        """Stamp `PRAGMA user_version` and seed missing `DEFAULT_SETTINGS` keys without seeding taxonomy.

        Backwards-compatibility invariant: if `app_settings` already has rows from an older installation
        that lacked a `'language'` key, `'el'` is preserved so existing Greek databases/backups do not
        silently flip to English, whereas brand-new databases receive `DEFAULT_SETTINGS['language']` (`'en'`).
        """
        with self._conn() as conn:
            version = conn.execute("PRAGMA user_version").fetchone()[0]
            if version < SEED_VERSION:
                conn.execute(f"PRAGMA user_version = {SEED_VERSION}")
            existing_keys = {r[0] for r in conn.execute("SELECT key FROM app_settings")}
            if existing_keys and "language" not in existing_keys:
                conn.execute("INSERT INTO app_settings(key,value) VALUES ('language','el')")
            conn.executemany("INSERT OR IGNORE INTO app_settings(key,value) VALUES (?,?)",
                             list(C.DEFAULT_SETTINGS.items()))

    # ---------- Backups (public API) ----------
    def default_backup_folder(self) -> Path:
        """Return the default `<db_dir>/backups` directory."""
        return self.db_path.parent / "backups"

    @staticmethod
    def _is_writable_dir(folder: Path) -> bool:
        """Verify `folder` is an existing directory by creating and deleting a temporary probe file."""
        if not folder.is_dir():
            return False
        try:
            with tempfile.NamedTemporaryFile(dir=folder, prefix=".ft_probe_", delete=True):
                pass
            return True
        except OSError:
            return False

    def _configured_backup_dir(self) -> str:
        """Read the persisted `backup_dir` setting safely (returns `''` if DB/table is not ready)."""
        if not self.db_path.exists():
            return ""
        try:
            with self._conn() as c:
                row = c.execute(
                    "SELECT value FROM app_settings WHERE key='backup_dir'"
                ).fetchone()
                return (row["value"] if row else "").strip()
        except sqlite3.Error:
            return ""

    def backup_folder(self, *, fallback_if_unwritable: bool = False) -> Path:
        """Return the active backup directory, falling back to `<db_dir>/backups` when invalid."""
        default = self.default_backup_folder()
        raw = self._configured_backup_dir()
        if not raw:
            return default
        configured = Path(raw)
        if not configured.is_absolute() or not configured.is_dir():
            logger.warning(
                "Configured backup_dir %r is missing or invalid; falling back to %s",
                raw, default,
            )
            return default
        if fallback_if_unwritable and not self._is_writable_dir(configured):
            logger.warning(
                "Configured backup_dir %r is not writable; falling back to %s",
                raw, default,
            )
            return default
        return configured

    def has_user_data(self) -> bool:
        """Return True if the database contains any user-created domain records."""
        tables = (
            "wallets",
            "sources",
            "categories",
            "income",
            "expenses",
            "transfers",
            "debt_repayments",
        )
        with self._conn() as c:
            for table in tables:
                if c.execute(f"SELECT 1 FROM {table} LIMIT 1").fetchone() is not None:
                    return True
        return False

    def latest_auto_backup_mtime(self) -> Optional[float]:
        """Return the newest modification timestamp among `auto` backup files, or None if absent."""
        folder = self.backup_folder()
        if not folder.is_dir():
            return None
        prefix = f"{self.db_path.stem}.auto-"
        newest: Optional[float] = None
        for path in folder.glob(f"{prefix}*.db"):
            if not path.is_file():
                continue
            try:
                mtime = path.stat().st_mtime
            except OSError:
                continue
            if newest is None or mtime > newest:
                newest = mtime
        return newest

    def create_auto_backup(self) -> Path:
        """Create/overwrite today's automatic backup, retaining the configured day count."""
        try:
            keep = int(self.get_settings()["backup_retention"])
        except (ValueError, KeyError):
            keep = AUTO_BACKUP_KEEP
        return self._backup_database("auto", keep, "%Y%m%d")

    def create_manual_backup(self) -> Path:
        """Create a timestamped user-requested backup, retaining the latest `MANUAL_BACKUP_KEEP`."""
        return self._backup_database("manual", MANUAL_BACKUP_KEEP)

    def create_pre_import_backup(self) -> Path:
        """Create a safety snapshot prior to bulk CSV import."""
        return self._backup_database("pre-import", BACKUP_KEEP)

    def delete_backup(self, name: str) -> None:
        """Deletes only a validated backup file inside the active backups folder."""
        if not name:
            raise ValueError(t("db.err_select_backup"))
        filename = Path(name).name
        if filename != name:
            raise ValueError(t("db.err_invalid_backup"))
        stem = self.db_path.stem
        if not filename.startswith(f"{stem}.") or not filename.endswith(".db"):
            raise ValueError(t("db.err_not_app_backup"))
        path = self.backup_folder() / filename
        if not path.is_file():
            raise ValueError(t("db.err_backup_not_found"))
        self._validate_backup(path)
        path.unlink()

    def list_backups(self) -> list[dict]:
        """List all backups in the active backup folder newest-first as `[{name, kind, modified, size}]`."""
        folder = self.backup_folder()
        if not folder.is_dir():
            return []
        stem = self.db_path.stem
        items = []
        for f in folder.glob(f"{stem}.*.db"):
            kind = next((label for code, label in BACKUP_KINDS.items()
                         if f.name.startswith(f"{stem}.{code}-")), t("backup.kind_other"))
            st = f.stat()
            items.append({"name": f.name, "kind": kind,
                          "modified": datetime.fromtimestamp(st.st_mtime), "size": st.st_size})
        items.sort(key=lambda i: i["modified"], reverse=True)
        return items

    @staticmethod
    def _validate_backup(path: Path) -> None:
        """Verify `path` is an intact SQLite database containing all `BACKUP_REQUIRED_TABLES`."""
        try:
            con = sqlite3.connect(f"{path.resolve().as_uri()}?mode=ro", uri=True)
        except sqlite3.Error as e:
            raise ValueError(t("db.err_invalid_backup_file", error=e)) from None
        try:
            tables = {r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table'")}
            healthy = con.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
        except sqlite3.Error:
            raise ValueError(t("db.err_not_valid_sqlite")) from None
        finally:
            con.close()
        if not healthy:
            raise ValueError(t("db.err_corrupt_backup"))
        if BACKUP_REQUIRED_TABLES - tables:
            raise ValueError(t("db.err_missing_backup_tables"))

    def restore_backup_file(self, path: Path | str) -> Path:
        """Restore the database from any validated SQLite backup file on disk.

        Validates `path` first, saves a `before-restore` snapshot of the current database,
        copies the backup over `self.db_path`, and re-runs schema/seed initialization so older
        backups (e.g. v1.0.2 lacking new settings keys) upgrade seamlessly. Returns the
        `before-restore` safety backup path.
        """
        source = Path(path)
        if not source.is_file():
            raise ValueError(t("db.err_backup_file_not_found"))
        self._validate_backup(source)
        safety = self._backup_database("before-restore")
        src = sqlite3.connect(source, timeout=SQLITE_TIMEOUT)
        dst = sqlite3.connect(self.db_path, timeout=SQLITE_TIMEOUT)
        try:
            src.backup(dst)
        finally:
            dst.close()
            src.close()
        self._init_schema()          # upgrade restored database if it came from an older schema
        self._initialize_seed_version()
        return safety

    def restore_backup(self, name: str) -> Path:
        """Restore from a backup filename inside the active backup folder."""
        if not name or Path(name).name != name:
            raise ValueError(t("db.err_backup_file_not_found"))
        source = self.backup_folder() / name
        return self.restore_backup_file(source)

    # ---------- Wallets, preferences & taxonomy lookups ----------
    def get_wallets(self, capability: Optional[str] = None) -> list[sqlite3.Row]:
        """Return wallets ordered by name, optionally filtered by capability (`income`/`expense`/`repayment`)."""
        columns = {
            "income": "can_receive_income",
            "expense": "can_pay_expenses",
            "repayment": "can_repay_debt",
        }
        if capability is not None and capability not in columns:
            raise ValueError(t("db.err_unknown_wallet_capability"))
        query = "SELECT * FROM wallets"
        if capability:
            query += f" WHERE {columns[capability]}=1"
        query += " ORDER BY name COLLATE NOCASE, id"
        with self._conn() as c:
            return c.execute(query).fetchall()

    def add_wallet(self, name: str, *, can_receive_income: bool = True,
                   can_pay_expenses: bool = True, can_repay_debt: bool = False,
                   tracks_balance: bool = True, expense_reduces_balance: bool = True,
                   included_in_net: bool = True, role: str = "balance",
                   opening_balance_cents: int = 0) -> str:
        name = self._clean_name(name, "db.err_empty_wallet_name")
        if not (can_receive_income or can_pay_expenses or can_repay_debt):
            raise ValueError(t("db.err_wallet_needs_capability"))
        if role not in ("balance", C.ROLE_DEBT_SOURCE):
            raise ValueError(t("db.err_unknown_wallet_role"))
        wallet_id = uuid4().hex
        with self._conn() as c:
            if role == C.ROLE_DEBT_SOURCE and c.execute(
                    "SELECT 1 FROM wallets WHERE role=?", (C.ROLE_DEBT_SOURCE,)).fetchone():
                raise ValueError(t("db.err_debt_wallet_exists"))
            c.execute(
                "INSERT INTO wallets(id,name,can_receive_income,can_pay_expenses,can_repay_debt,"
                "tracks_balance,expense_reduces_balance,included_in_net,role,opening_balance_cents) "
                "VALUES (?,?,?,?,?,?,?,?,?,?)",
                (wallet_id, name, int(can_receive_income), int(can_pay_expenses),
                 int(can_repay_debt), int(tracks_balance), int(expense_reduces_balance),
                 int(included_in_net), role, int(opening_balance_cents)))
        return wallet_id

    @staticmethod
    def _validate_wallet(conn: sqlite3.Connection, wallet_id: str, capability: str) -> sqlite3.Row:
        columns = {"income": "can_receive_income", "expense": "can_pay_expenses",
                   "repayment": "can_repay_debt"}
        if capability not in columns:
            raise ValueError(t("db.err_unknown_wallet_capability"))
        row = conn.execute("SELECT * FROM wallets WHERE id=?", (wallet_id,)).fetchone()
        if row is None or not row[columns[capability]]:
            raise ValueError(t("db.err_select_valid_wallet_for_use"))
        return row

    def get_wallet_label(self, wallet_id: str) -> str:
        with self._conn() as c:
            row = c.execute("SELECT name FROM wallets WHERE id=?", (wallet_id,)).fetchone()
        return row["name"] if row else wallet_id

    def update_wallet(self, wallet_id: str, *, name: Optional[str] = None,
                      can_receive_income: Optional[bool] = None,
                      can_pay_expenses: Optional[bool] = None,
                      can_repay_debt: Optional[bool] = None,
                      tracks_balance: Optional[bool] = None,
                      expense_reduces_balance: Optional[bool] = None,
                      included_in_net: Optional[bool] = None,
                      opening_balance_cents: Optional[int] = None,
                      role: Optional[str] = None) -> None:
        fields = {
            "name": name, "can_receive_income": can_receive_income,
            "can_pay_expenses": can_pay_expenses, "can_repay_debt": can_repay_debt,
            "tracks_balance": tracks_balance, "expense_reduces_balance": expense_reduces_balance,
            "included_in_net": included_in_net, "role": role,
            "opening_balance_cents": opening_balance_cents,
        }
        updates = {key: value for key, value in fields.items() if value is not None}
        if not updates:
            raise ValueError(t("db.err_no_changes"))
        if "name" in updates:
            updates["name"] = self._clean_name(updates["name"], "db.err_empty_wallet_name")
        if "role" in updates and updates["role"] not in ("balance", C.ROLE_DEBT_SOURCE):
            raise ValueError(t("db.err_unknown_wallet_role"))
        with self._conn() as c:
            if c.execute("SELECT 1 FROM wallets WHERE id=?", (wallet_id,)).fetchone() is None:
                raise ValueError(t("db.err_wallet_missing"))
            current = dict(c.execute("SELECT * FROM wallets WHERE id=?", (wallet_id,)).fetchone())
            current.update({k: int(v) if k != "name" and k != "role" else v
                            for k, v in updates.items()})
            if not any(current[k] for k in ("can_receive_income", "can_pay_expenses",
                                            "can_repay_debt")):
                raise ValueError(t("db.err_wallet_needs_capability"))
            transfer_count = c.execute(
                "SELECT COUNT(*) FROM transfers WHERE from_wallet_id=? OR to_wallet_id=?",
                (wallet_id, wallet_id)).fetchone()[0]
            if transfer_count and (not current["tracks_balance"]
                                   or current["role"] == C.ROLE_DEBT_SOURCE):
                raise ValueError(t("db.err_wallet_used_in_transfers"))
            usage = []
            if not current["can_receive_income"]:
                usage.append((t("db.usage_income"),
                              "SELECT COUNT(*) FROM income WHERE money_type=?", wallet_id))
            if not current["can_pay_expenses"]:
                usage.extend((
                    (t("db.usage_expenses"),
                     "SELECT COUNT(*) FROM expenses WHERE payment_method=?", wallet_id),
                    (t("db.usage_allocations"),
                     "SELECT COUNT(*) FROM expenses WHERE additional_wallet_id=?", wallet_id),
                    (t("db.usage_sub_settings"),
                     "SELECT COUNT(*) FROM subcategories WHERE additional_wallet_id=?", wallet_id),
                ))
            if not current["can_repay_debt"]:
                usage.append((t("db.usage_repayments"),
                              "SELECT COUNT(*) FROM debt_repayments WHERE money_type=?", wallet_id))
            conflicts = [(label, c.execute(query, (value,)).fetchone()[0])
                         for item in usage
                         for label, query, value in [item]]
            conflicts = [(label, count) for label, count in conflicts if count]
            if conflicts:
                details = ", ".join(f"{count} {label}" for label, count in conflicts)
                raise ValueError(t("db.err_wallet_capability_in_use", details=details))
            if current["role"] == C.ROLE_DEBT_SOURCE and c.execute(
                    "SELECT 1 FROM wallets WHERE role=? AND id<>?",
                    (C.ROLE_DEBT_SOURCE, wallet_id)).fetchone():
                raise ValueError(t("db.err_debt_wallet_exists"))
            sql = ", ".join(f"{key}=?" for key in updates)
            c.execute(f"UPDATE wallets SET {sql} WHERE id=?",
                      [*updates.values(), wallet_id])

    def delete_wallet(self, wallet_id: str) -> None:
        with self._conn() as c:
            wallet = c.execute("SELECT name FROM wallets WHERE id=?", (wallet_id,)).fetchone()
            if wallet is None:
                raise ValueError(t("db.err_wallet_missing"))
            references = (
                ("income", "money_type"),
                ("expenses", "payment_method"),
                ("expenses", "additional_wallet_id"),
                ("debt_repayments", "money_type"),
                ("subcategories", "additional_wallet_id"),
                ("transfers", "from_wallet_id"),
                ("transfers", "to_wallet_id"),
                ("recurring_transactions", "wallet_id"),
                ("recurring_transactions", "additional_wallet_id"),
            )
            count = sum(c.execute(f"SELECT COUNT(*) FROM {table} WHERE {column}=?",
                                  (wallet_id,)).fetchone()[0]
                        for table, column in references)
            if count:
                raise ValueError(t("db.err_wallet_delete_in_use", name=wallet["name"], count=count))
            c.execute("DELETE FROM wallets WHERE id=?", (wallet_id,))

    def get_settings(self) -> dict[str, str]:
        with self._conn() as c:
            values = dict(C.DEFAULT_SETTINGS)
            values.update({r["key"]: r["value"] for r in c.execute(
                "SELECT key,value FROM app_settings")})
        return values

    def set_settings(self, values: dict[str, str]) -> None:
        allowed = set(C.DEFAULT_SETTINGS)
        if not set(values) <= allowed:
            raise ValueError(t("db.err_unknown_setting"))
        with self._conn() as c:
            c.executemany("INSERT INTO app_settings(key,value) VALUES (?,?) "
                          "ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                          [(key, str(value)) for key, value in values.items()])

    def get_sources(self) -> list[sqlite3.Row]:
        with self._conn() as c:
            return c.execute("SELECT * FROM sources ORDER BY name").fetchall()

    def add_source(self, name: str) -> int:
        name = name.strip()
        if not name:
            raise ValueError(t("db.err_empty_source_name"))
        with self._conn() as c:
            c.execute("INSERT OR IGNORE INTO sources(name) VALUES (?)", (name,))
            return c.execute("SELECT id FROM sources WHERE name=?", (name,)).fetchone()["id"]

    def get_categories(self) -> list[sqlite3.Row]:
        with self._conn() as c:
            return c.execute("SELECT * FROM categories ORDER BY id").fetchall()

    def get_subcategories(self, category_id: int) -> list[sqlite3.Row]:
        with self._conn() as c:
            return c.execute("SELECT * FROM subcategories WHERE category_id=? ORDER BY id",
                             (category_id,)).fetchall()

    def get_all_subcategories(self) -> list[sqlite3.Row]:
        """Return every subcategory across all categories ordered by id."""
        with self._conn() as c:
            return c.execute("SELECT * FROM subcategories ORDER BY id").fetchall()

    def add_category(self, name: str) -> int:
        name = " ".join((name or "").split())             # collapse consecutive whitespace
        if not name:
            raise ValueError(t("db.err_empty_category_name"))
        with self._conn() as c:
            existing = {r["name"].casefold() for r in c.execute("SELECT name FROM categories")}
            if name.casefold() in existing:
                raise ValueError(t("db.err_category_exists", name=name))
            return c.execute("INSERT INTO categories(name) VALUES (?)", (name,)).lastrowid

    def add_subcategory(self, category_id: int, name: str, fixed_price=None, *,
                        additional_wallet_id: Optional[str] = None,
                        group_name: Optional[str] = None,
                        comment_hint: Optional[str] = None) -> int:
        """Create a subcategory (`fixed_price=None` uses free-form amounts; otherwise UI prompts for quantity)."""
        name = " ".join((name or "").split())
        if not name:
            raise ValueError(t("db.err_empty_subcategory_name"))
        price_c = None
        if fixed_price is not None:
            price_c = to_cents(fixed_price)
            if price_c <= 0:
                raise ValueError(t("expense.err_fixed_price_positive"))
        with self._conn() as c:
            if c.execute("SELECT 1 FROM categories WHERE id=?", (category_id,)).fetchone() is None:
                raise ValueError(t("db.err_unknown_category"))
            if additional_wallet_id is not None:
                self._validate_wallet(c, additional_wallet_id, "expense")
            group_name = self._clean_name(group_name, "db.err_empty_group_name") if group_name else None
            if group_name and (price_c is None or additional_wallet_id):
                raise ValueError(t("db.err_group_requires_fixed_no_alloc"))
            # Subcategory names are globally unique across all categories (enforced case-insensitively)
            for r in c.execute("SELECT s.name, cat.name AS category FROM subcategories s "
                               "JOIN categories cat ON cat.id = s.category_id"):
                if r["name"].casefold() == name.casefold():
                    raise ValueError(t("db.err_subcategory_exists",
                                       name=r["name"], category=r["category"]))
            return c.execute(
                "INSERT INTO subcategories(category_id, name, fixed_price_cents, additional_wallet_id,"
                "group_name,comment_hint) VALUES (?,?,?,?,?,?)",
                (category_id, name, price_c, additional_wallet_id,
                 group_name,
                 str(comment_hint or "").strip() or None)).lastrowid

    # ---------- Taxonomy rename, update & delete ----------
    @staticmethod
    def _clean_name(name: str, empty_err_key: str) -> str:
        name = " ".join((name or "").split())
        if not name:
            raise ValueError(t(empty_err_key))
        return name

    # --- Income sources ---
    def rename_source(self, source_id: int, new_name: str) -> None:
        name = self._clean_name(new_name, "db.err_empty_source_name")
        with self._conn() as c:
            if c.execute("SELECT 1 FROM sources WHERE id=?", (source_id,)).fetchone() is None:
                raise ValueError(t("db.err_source_missing"))
            for r in c.execute("SELECT name FROM sources WHERE id<>?", (source_id,)):
                if r["name"].casefold() == name.casefold():
                    raise ValueError(t("db.err_source_exists", name=r["name"]))
            c.execute("UPDATE sources SET name=? WHERE id=?", (name, source_id))

    def delete_source(self, source_id: int) -> None:
        """Delete an income source only if no income records or recurring rules reference it."""
        with self._conn() as c:
            row = c.execute("SELECT name FROM sources WHERE id=?", (source_id,)).fetchone()
            if row is None:
                raise ValueError(t("db.err_source_missing"))
            n = c.execute("SELECT COUNT(*) FROM income WHERE source_id=?", (source_id,)).fetchone()[0]
            if n:
                raise ValueError(tn("db.err_source_delete_in_use", n, name=row["name"]))
            r_n = c.execute(
                "SELECT COUNT(*) FROM recurring_transactions WHERE source_id=?",
                (source_id,),
            ).fetchone()[0]
            if r_n:
                raise ValueError(tn("db.err_source_delete_in_recurring", r_n, name=row["name"]))
            c.execute("DELETE FROM sources WHERE id=?", (source_id,))

    # --- Categories ---
    def rename_category(self, category_id: int, new_name: str) -> None:
        name = self._clean_name(new_name, "db.err_empty_category_name")
        with self._conn() as c:
            if c.execute("SELECT 1 FROM categories WHERE id=?", (category_id,)).fetchone() is None:
                raise ValueError(t("db.err_category_missing"))
            for r in c.execute("SELECT name FROM categories WHERE id<>?", (category_id,)):
                if r["name"].casefold() == name.casefold():
                    raise ValueError(t("db.err_category_exists", name=r["name"]))
            c.execute("UPDATE categories SET name=? WHERE id=?", (name, category_id))

    def delete_category(self, category_id: int) -> None:
        """Delete a category (plus its budgets and unused subcategories) only if no expenses or recurring rules reference it."""
        with self._conn() as c:
            row = c.execute("SELECT name FROM categories WHERE id=?", (category_id,)).fetchone()
            if row is None:
                raise ValueError(t("db.err_category_missing"))
            n = c.execute("SELECT COUNT(*) FROM expenses WHERE category_id=?",
                          (category_id,)).fetchone()[0]
            if n:
                raise ValueError(tn("db.err_category_delete_in_use", n, name=row["name"]))
            r_n = c.execute(
                "SELECT COUNT(*) FROM recurring_transactions "
                "WHERE category_id=? OR subcategory_id IN "
                "(SELECT id FROM subcategories WHERE category_id=?)",
                (category_id, category_id),
            ).fetchone()[0]
            if r_n:
                raise ValueError(tn("db.err_category_delete_in_recurring", r_n, name=row["name"]))
            c.execute("DELETE FROM category_budgets WHERE category_id=?", (category_id,))
            c.execute("DELETE FROM subcategory_budgets WHERE subcategory_id IN "
                      "(SELECT id FROM subcategories WHERE category_id=?)", (category_id,))
            c.execute("DELETE FROM subcategories WHERE category_id=?", (category_id,))
            c.execute("DELETE FROM categories WHERE id=?", (category_id,))

    # --- Subcategories ---
    def _rename_subcategory_tx(self, c, sub_id: int, new_name: str) -> None:
        """Rename a subcategory inside an existing transaction (shared by rename & combined update)."""
        name = self._clean_name(new_name, "db.err_empty_subcategory_name")
        row = c.execute("SELECT name FROM subcategories WHERE id=?", (sub_id,)).fetchone()
        if row is None:
            raise ValueError(t("db.err_subcategory_missing"))
        for r in c.execute("SELECT s.name, cat.name AS category FROM subcategories s "
                           "JOIN categories cat ON cat.id = s.category_id WHERE s.id<>?",
                           (sub_id,)):
            if r["name"].casefold() == name.casefold():
                raise ValueError(t("db.err_subcategory_exists",
                                   name=r["name"], category=r["category"]))
        c.execute("UPDATE subcategories SET name=? WHERE id=?", (name, sub_id))

    @staticmethod
    def _set_fixed_price_tx(c, sub_id: int, price) -> None:
        """Update the unit price of an already fixed-price subcategory inside an active transaction.

        Historical expenses remain untouched because they store their own `unit_price` snapshot.
        """
        price_c = to_cents(price)
        if price_c <= 0:
            raise ValueError(t("expense.err_fixed_price_positive"))
        row = c.execute("SELECT name, fixed_price_cents FROM subcategories WHERE id=?",
                        (sub_id,)).fetchone()
        if row is None:
            raise ValueError(t("db.err_subcategory_missing"))
        if row["fixed_price_cents"] is None:
            raise ValueError(t("db.err_subcategory_not_fixed", name=row["name"]))
        c.execute("UPDATE subcategories SET fixed_price_cents=? WHERE id=?", (price_c, sub_id))

    def rename_subcategory(self, sub_id: int, new_name: str) -> None:
        with self._conn() as c:
            self._rename_subcategory_tx(c, sub_id, new_name)

    def update_subcategory(self, sub_id: int, new_name: Optional[str] = None, new_price=None) -> None:
        """Atomically rename a subcategory and/or update its fixed unit price in a single transaction."""
        if new_name is None and new_price is None:
            raise ValueError(t("db.err_no_change_single"))
        with self._conn() as c:
            if new_name is not None:
                self._rename_subcategory_tx(c, sub_id, new_name)
            if new_price is not None:
                self._set_fixed_price_tx(c, sub_id, new_price)

    def update_fixed_prices(self, prices: dict) -> None:
        """Batch-update unit prices across multiple fixed-price subcategories in one transaction."""
        if not prices:
            raise ValueError(t("db.err_no_change_single"))
        with self._conn() as c:
            for sub_id, price in prices.items():
                self._set_fixed_price_tx(c, sub_id, price)

    def update_subcategory_properties(self, sub_id: int, *, additional_wallet_id=None,
                                     group_name=_UNSET, comment_hint=None) -> None:
        """Update behavioral metadata (secondary wallet split, multi-item group, comment placeholder).

        `group_name` is preserved untouched unless explicitly provided, so UI edits that no longer
        expose the legacy group field never erase stored values.
        """
        with self._conn() as c:
            sub = c.execute("SELECT * FROM subcategories WHERE id=?", (sub_id,)).fetchone()
            if sub is None:
                raise ValueError(t("db.err_subcategory_missing"))
            if additional_wallet_id is not None:
                self._validate_wallet(c, additional_wallet_id, "expense")
            if group_name is _UNSET:
                resolved_group_name = sub["group_name"]
            else:
                resolved_group_name = (
                    self._clean_name(group_name, "db.err_empty_group_name")
                    if group_name else None
                )
                if resolved_group_name and (sub["fixed_price_cents"] is None or additional_wallet_id):
                    raise ValueError(t("db.err_group_requires_fixed_no_alloc"))
            c.execute("UPDATE subcategories SET additional_wallet_id=?, group_name=?, comment_hint=? "
                      "WHERE id=?", (additional_wallet_id, resolved_group_name,
                                    str(comment_hint or "").strip() or None, sub_id))

    def delete_subcategory(self, sub_id: int) -> None:
        """Delete a subcategory (plus its budget) only if no expenses or recurring rules reference it."""
        with self._conn() as c:
            row = c.execute("SELECT name FROM subcategories WHERE id=?", (sub_id,)).fetchone()
            if row is None:
                raise ValueError(t("db.err_subcategory_missing"))
            n = c.execute("SELECT COUNT(*) FROM expenses WHERE subcategory_id=?",
                          (sub_id,)).fetchone()[0]
            if n:
                raise ValueError(tn("db.err_subcategory_delete_in_use", n, name=row["name"]))
            r_n = c.execute(
                "SELECT COUNT(*) FROM recurring_transactions WHERE subcategory_id=?",
                (sub_id,),
            ).fetchone()[0]
            if r_n:
                raise ValueError(tn("db.err_subcategory_delete_in_recurring", r_n, name=row["name"]))
            c.execute("DELETE FROM subcategory_budgets WHERE subcategory_id=?", (sub_id,))
            c.execute("DELETE FROM subcategories WHERE id=?", (sub_id,))

    # ---------- Income ----------
    def add_income(self, date: str, source_id: int, amount, money_type: str) -> int:
        with self._conn() as c:
            self._validate_wallet(c, money_type, "income")
            cur = c.execute(
                "INSERT INTO income(date, source_id, amount, money_type) VALUES (?,?,?,?)",
                (date, source_id, to_cents(amount), money_type))
            return cur.lastrowid

    def update_income(self, income_id: int, date: str, source_id: int, amount, money_type: str,
                      allow_negative: bool = True) -> None:
        with self._conn() as c:
            self._validate_wallet(c, money_type, "income")
            before = self._balances_cents(c)
            c.execute(
                "UPDATE income SET date=?, source_id=?, amount=?, money_type=? WHERE id=?",
                (date, source_id, to_cents(amount), money_type, income_id))
            self._guard_negative(c, before, allow_negative)

    def delete_income(self, income_id: int, allow_negative: bool = True) -> None:
        with self._conn() as c:
            before = self._balances_cents(c)
            row = c.execute("SELECT * FROM income WHERE id=?", (income_id,)).fetchone()
            if row is None:
                raise ValueError(t("db.err_income_missing"))
            c.execute("DELETE FROM income WHERE id=?", (income_id,))
            self._guard_negative(c, before, allow_negative)
            snapshot = dict(row); snapshot["_kind"] = "income"; return snapshot

    def get_income(self) -> list[sqlite3.Row]:
        """Return all income rows newest-first with joined source and wallet names."""
        with self._conn() as c:
            return c.execute(
                "SELECT i.*, s.name AS source, COALESCE(w.name,i.money_type) AS wallet_name "
                "FROM income i LEFT JOIN wallets w ON w.id=i.money_type "
                "JOIN sources s ON s.id=i.source_id ORDER BY i.date DESC, i.id DESC").fetchall()

    def search_income(self, f: IncomeFilter, limit: Optional[int] = None, offset: int = 0
                      ) -> tuple[list[sqlite3.Row], int, int]:
        """Return `(page_rows, total_matching_count, total_matching_cents)`."""
        where, params = _text_clauses(f.text, ["s.name"])
        if f.source_id is not None:
            where.append("i.source_id = ?")
            params.append(f.source_id)
        if f.money_type:
            where.append("i.money_type = ?")
            params.append(f.money_type)
        if f.date_from:
            where.append("i.date >= ?")
            params.append(f.date_from)
        if f.date_to:
            where.append("i.date <= ?")
            params.append(f.date_to)
        _amount_clauses(f, "i.amount", where, params)

        order_clause = _build_order_clause(f.order_by, f.order_dir, _INCOME_SORT, "i")
        base = ("FROM income i JOIN sources s ON s.id = i.source_id "
                "LEFT JOIN wallets w ON w.id=i.money_type "
                + ("WHERE " + " AND ".join(where) if where else ""))
        with self._conn() as c:
            count, total = c.execute(
                f"SELECT COUNT(*), COALESCE(SUM(i.amount), 0) {base}", params).fetchone()
            query = (
                f"SELECT i.*, s.name AS source, COALESCE(w.name,i.money_type) AS wallet_name {base} "
                f"{order_clause}")
            query_params = params
            if limit is not None:
                query += " LIMIT ? OFFSET ?"
                query_params = [*params, limit, offset]
            rows = c.execute(query, query_params).fetchall()
        return rows, count, total

    # ---------- Expenses & balance/debt guards ----------
    def _resolve_amounts(self, conn, category_id, subcategory_id, quantity, amount,
                         additional_amount, additional_wallet_id,
                         keep_unit: Optional[int] = None):
        """Resolve primary and secondary cent amounts for expense insert/update.

        Returns `(quantity, unit_price, amount_c, additional_c, allocation_id)`. Fixed-price
        subcategories compute `unit_price * quantity` (preserving `keep_unit` on edits); free-form
        subcategories convert `amount` directly to cents.
        """
        sub = conn.execute(
            "SELECT category_id,fixed_price_cents,additional_wallet_id FROM subcategories WHERE id=?",
            (subcategory_id,)).fetchone()
        if sub is None:
            raise ValueError(t("expense.err_unknown_sub"))
        if sub["category_id"] != category_id:
            raise ValueError(t("db.err_sub_wrong_category"))
        unit = sub["fixed_price_cents"]
        if unit is not None and quantity:
            unit = keep_unit or unit            # preserve historical unit_price snapshot when editing
            amount_c = unit * int(quantity)
        else:
            unit, quantity = None, None
            amount_c = to_cents(amount or 0)
        additional_c = to_cents(additional_amount or 0)
        if amount_c + additional_c <= 0:
            raise ValueError(t("db.err_total_amount_positive"))
        allocation_id = additional_wallet_id or sub["additional_wallet_id"]
        if additional_c:
            if not allocation_id:
                raise ValueError(t("db.err_select_allocation_wallet"))
            self._validate_wallet(conn, allocation_id, "expense")
        elif additional_wallet_id:
            self._validate_wallet(conn, additional_wallet_id, "expense")
        return quantity, unit, amount_c, additional_c, allocation_id

    def _debt_balance_cents(self, conn) -> int:
        """Compute net outstanding debt in cents (`expenses paid via debt_source - debt_repayments`)."""
        wallet = conn.execute("SELECT id FROM wallets WHERE role=?", (C.ROLE_DEBT_SOURCE,)).fetchone()
        if wallet is None:
            return 0
        borrowed = conn.execute(
            "SELECT COALESCE(SUM(amount),0) FROM expenses WHERE payment_method=?",
            (wallet["id"],)).fetchone()[0]
        repaid = conn.execute("SELECT COALESCE(SUM(amount),0) FROM debt_repayments").fetchone()[0]
        return borrowed - repaid

    def _guard_negative(self, conn, before: dict, allow_negative: bool,
                        reference: Optional[dict] = None) -> None:
        """Raise `NegativeBalanceConfirmationNeeded` (rolling back the transaction) when
        `allow_negative=False` and any wallet ends up `< 0` AND strictly lower than `before`.

        Operations that leave an already-negative wallet unchanged or less negative pass silently.
        `reference` supplies the pre-edit available balances reported in the prompt (e.g. without
        the old expense amount during `update_expense`).
        """
        if allow_negative:
            return
        after = self._balances_cents(conn)
        ref = reference or before
        wallet_names = {r["id"]: r["name"] for r in conn.execute("SELECT id,name FROM wallets")}
        bad = [NegativeBalance(k, ref.get(k, 0), after[k], wallet_names.get(k, ""))
               for k in after if k != "debt_balance"
               and after[k] < 0 and after[k] < before.get(k, 0)]
        if bad:
            raise NegativeBalanceConfirmationNeeded(bad)

    def _balances_cents(self, conn, exclude_expense_id: Optional[int] = None) -> dict[str, int]:
        """Compute live cent balances for every wallet plus `'debt_balance'`.

        For tracked wallets:
          `opening_balance + income - primary_expenses (if expense_reduces_balance)
           - secondary_allocations - debt_repayments + transfers_in - transfers_out`.
        `exclude_expense_id` computes hypothetical balances as if that expense did not exist.
        """
        exclusion = "" if exclude_expense_id is None else " WHERE id<>?"
        params = () if exclude_expense_id is None else (exclude_expense_id,)
        incomes = {r[0]: r[1] or 0 for r in conn.execute(
            "SELECT money_type,SUM(amount) FROM income GROUP BY money_type")}
        expenses = {r[0]: r[1] or 0 for r in conn.execute(
            f"SELECT payment_method,SUM(amount) FROM expenses{exclusion} GROUP BY payment_method",
            params)}
        additional = {r[0]: r[1] or 0 for r in conn.execute(
            f"SELECT additional_wallet_id,SUM(additional_amount) FROM expenses{exclusion} "
            "GROUP BY additional_wallet_id", params) if r[0] is not None}
        repayments = {r[0]: r[1] or 0 for r in conn.execute(
            "SELECT money_type,SUM(amount) FROM debt_repayments GROUP BY money_type")}
        transfers_in = {r[0]: r[1] or 0 for r in conn.execute(
            "SELECT to_wallet_id,SUM(amount) FROM transfers GROUP BY to_wallet_id")}
        transfers_out = {r[0]: r[1] or 0 for r in conn.execute(
            "SELECT from_wallet_id,SUM(amount) FROM transfers GROUP BY from_wallet_id")}

        balances = {}
        for wallet in conn.execute("SELECT * FROM wallets"):
            wallet_id = wallet["id"]
            expense_total = expenses.get(wallet_id, 0) if wallet["expense_reduces_balance"] else 0
            repayment_total = repayments.get(wallet_id, 0)
            balances[wallet_id] = (
                wallet["opening_balance_cents"] + incomes.get(wallet_id, 0) - expense_total
                - additional.get(wallet_id, 0) - repayment_total
                + transfers_in.get(wallet_id, 0) - transfers_out.get(wallet_id, 0)
                if wallet["tracks_balance"] else 0)
        balances["debt_balance"] = self._debt_balance_cents(conn)
        return balances

    def _guard_surplus(self, conn, debt_before: int, allow_surplus: bool) -> None:
        """Raise `SurplusConfirmationNeeded` when `allow_surplus=False` and an edit/repayment creates
        or increases a debt surplus (`debt_after < 0` and `debt_after < debt_before`)."""
        debt_after = self._debt_balance_cents(conn)
        if debt_after < 0 and debt_after < debt_before and not allow_surplus:
            raise SurplusConfirmationNeeded(-debt_after)

    def _insert_expense(self, conn, date: str, category_id: int, subcategory_id: int,
                        payment_method: str, quantity, amount, additional_amount,
                        additional_wallet_id, comment: str) -> int:
        self._validate_wallet(conn, payment_method, "expense")
        qty, unit, amount_c, additional_c, allocation_id = self._resolve_amounts(
            conn, category_id, subcategory_id, quantity, amount, additional_amount,
            additional_wallet_id)
        cur = conn.execute(
            "INSERT INTO expenses(date, category_id, subcategory_id, payment_method, "
            "quantity, unit_price, amount, additional_amount, additional_wallet_id, comment) "
            "VALUES (?,?,?,?,?,?,?,?,?,?)",
            (date, category_id, subcategory_id, payment_method, qty, unit,
             amount_c, additional_c, allocation_id, comment.strip() or None))
        return cur.lastrowid

    def add_expense(self, date: str, category_id: int, subcategory_id: int,
                    payment_method: str, *, quantity: Optional[int] = None,
                    amount=None, additional_amount=0, comment: str = "",
                    additional_wallet_id: Optional[str] = None,
                    allow_negative: bool = True) -> int:
        """Insert an expense; raises `NegativeBalanceConfirmationNeeded` when `allow_negative=False`."""
        with self._conn() as c:
            before = self._balances_cents(c)
            new_id = self._insert_expense(c, date, category_id, subcategory_id, payment_method,
                                          quantity, amount, additional_amount,
                                          additional_wallet_id, comment)
            self._guard_negative(c, before, allow_negative)
            return new_id

    def add_expense_batch(self, items: list[dict], allow_negative: bool = True) -> list[int]:
        """Insert multiple expenses atomically in one transaction with a single aggregate negative-balance check."""
        with self._conn() as c:
            before = self._balances_cents(c)
            ids = [self._insert_expense(
                c, it["date"], it["category_id"], it["subcategory_id"], it["payment_method"],
                it.get("quantity"), it.get("amount"), it.get("additional_amount", 0),
                it.get("additional_wallet_id"), it.get("comment", ""))
                for it in items]
            self._guard_negative(c, before, allow_negative)
            return ids

    def update_expense(self, expense_id: int, date: str, category_id: int,
                       subcategory_id: int, payment_method: str, *,
                       quantity: Optional[int] = None, amount=None,
                       additional_amount=0, comment: str = "",
                       additional_wallet_id: Optional[str] = None,
                       allow_surplus: bool = False, allow_negative: bool = True) -> None:
        with self._conn() as c:
            self._validate_wallet(c, payment_method, "expense")
            debt_before = self._debt_balance_cents(c)
            before = self._balances_cents(c)
            old = c.execute("SELECT subcategory_id,unit_price,additional_wallet_id FROM expenses WHERE id=?",
                            (expense_id,)).fetchone()
            if old is None:
                raise ValueError(t("db.err_record_missing"))
            without_old = self._balances_cents(c, exclude_expense_id=expense_id)   # pre-edit available baseline
            keep = old["unit_price"] if old["subcategory_id"] == subcategory_id else None
            previous_allocation = (old["additional_wallet_id"]
                                   if old["subcategory_id"] == subcategory_id else None)
            qty, unit, amount_c, additional_c, allocation_id = self._resolve_amounts(
                c, category_id, subcategory_id, quantity, amount, additional_amount,
                additional_wallet_id or previous_allocation, keep)
            c.execute(
                "UPDATE expenses SET date=?, category_id=?, subcategory_id=?, payment_method=?, "
                "quantity=?, unit_price=?, amount=?, additional_amount=?, additional_wallet_id=?, "
                "comment=? WHERE id=?",
                (date, category_id, subcategory_id, payment_method, qty, unit,
                 amount_c, additional_c, allocation_id, comment.strip() or None, expense_id))
            self._guard_negative(c, before, allow_negative, reference=without_old)
            self._guard_surplus(c, debt_before, allow_surplus)

    def delete_expense(self, expense_id: int, allow_surplus: bool = False) -> None:
        with self._conn() as c:
            debt_before = self._debt_balance_cents(c)
            row = c.execute("SELECT * FROM expenses WHERE id=?", (expense_id,)).fetchone()
            if row is None:
                raise ValueError(t("db.err_expense_missing"))
            c.execute("DELETE FROM expenses WHERE id=?", (expense_id,))
            self._guard_surplus(c, debt_before, allow_surplus)
            snapshot = dict(row); snapshot["_kind"] = "expense"; return snapshot

    def get_expenses(self) -> list[sqlite3.Row]:
        """Return all expenses newest-first with joined category, subcategory, and wallet names."""
        with self._conn() as c:
            return c.execute(
                "SELECT e.*,cat.name AS category,sub.name AS subcategory,"
                "COALESCE(w.name,e.payment_method) AS wallet_name "
                "FROM expenses e "
                "LEFT JOIN wallets w ON w.id=e.payment_method "
                "JOIN categories cat ON cat.id = e.category_id "
                "JOIN subcategories sub ON sub.id = e.subcategory_id "
                "ORDER BY e.date DESC, e.id DESC").fetchall()

    def search_expenses(self, f: ExpenseFilter, limit: Optional[int] = None, offset: int = 0
                        ) -> tuple[list[sqlite3.Row], int, int]:
        """Return `(page_rows, total_matching_count, total_matching_effective_cents)`."""
        order_clause = _build_order_clause(f.order_by, f.order_dir, _EXPENSE_SORT, "e")
        base, params = _expense_search_base(f)
        with self._conn() as c:
            count, total = c.execute(
                f"SELECT COUNT(*), COALESCE(SUM(e.amount + e.additional_amount), 0) {base}",
                params).fetchone()
            query = (
                f"SELECT e.*,cat.name AS category,sub.name AS subcategory,"
                f"COALESCE(w.name,e.payment_method) AS wallet_name {base} "
                f"{order_clause}")
            query_params = params
            if limit is not None:
                query += " LIMIT ? OFFSET ?"
                query_params = [*params, limit, offset]
            rows = c.execute(query, query_params).fetchall()
        return rows, count, total

    def has_matching_expense_comments(self, f: ExpenseFilter) -> bool:
        base, params = _expense_search_base(f)
        separator = " AND " if " WHERE " in base else " WHERE "
        with self._conn() as c:
            found = c.execute(
                f"SELECT EXISTS(SELECT 1 {base}{separator}COALESCE(e.comment, '') <> '')",
                params).fetchone()[0]
        return bool(found)

    def get_expense(self, expense_id: int) -> Optional[sqlite3.Row]:
        with self._conn() as c:
            return c.execute("SELECT * FROM expenses WHERE id=?", (expense_id,)).fetchone()

    def get_income_row(self, income_id: int) -> Optional[sqlite3.Row]:
        with self._conn() as c:
            return c.execute("SELECT * FROM income WHERE id=?", (income_id,)).fetchone()

    def get_subcategory(self, sub_id: int) -> Optional[sqlite3.Row]:
        with self._conn() as c:
            return c.execute("SELECT * FROM subcategories WHERE id=?", (sub_id,)).fetchone()

    def get_statistics_months(self) -> list[str]:
        """Return distinct `'YYYY-MM'` months across income, expenses, and debt repayments (newest first)."""
        with self._conn() as c:
            return [r[0] for r in c.execute(
                "SELECT month FROM ("
                "SELECT strftime('%Y-%m', date) AS month FROM expenses "
                "UNION SELECT strftime('%Y-%m', date) AS month FROM income "
                "UNION SELECT strftime('%Y-%m', date) AS month FROM debt_repayments"
                ") WHERE month IS NOT NULL ORDER BY month DESC")]

    # ---------- Debt ----------
    def get_debt_balance_cents(self) -> int:
        """Return current debt balance in cents computed from the `debt_source` wallet."""
        with self._conn() as c:
            return self._debt_balance_cents(c)

    def get_debt_balance(self) -> float:
        return from_cents(self.get_debt_balance_cents())

    def _check_repayment(self, conn, money_type: str, amount) -> int:
        """Validate repayment wallet capability and positive cent amount."""
        self._validate_wallet(conn, money_type, "repayment")
        amount_c = to_cents(amount)
        if amount_c <= 0:
            raise ValueError(t("db.err_invalid_amount"))
        return amount_c

    def add_debt_repayment(self, date: str, amount, money_type: str, comment: str = "",
                             allow_surplus: bool = False, allow_negative: bool = True) -> int:
        """Record repayment through an account configured for repayment.
        SurplusConfirmationNeeded is raised unless allow_surplus=True when debt is exceeded."""
        with self._conn() as c:
            amount_c = self._check_repayment(c, money_type, amount)
            debt_before = self._debt_balance_cents(c)
            before = self._balances_cents(c)
            cur = c.execute(
                "INSERT INTO debt_repayments(date, amount, money_type, comment) VALUES (?,?,?,?)",
                (date, amount_c, money_type, comment.strip() or None))
            self._guard_surplus(c, debt_before, allow_surplus)
            self._guard_negative(c, before, allow_negative)
            return cur.lastrowid

    def update_debt_repayment(self, repayment_id: int, date: str, amount, money_type: str,
                                comment: str = "", allow_surplus: bool = False,
                                allow_negative: bool = True) -> None:
        with self._conn() as c:
            amount_c = self._check_repayment(c, money_type, amount)
            if c.execute("SELECT 1 FROM debt_repayments WHERE id=?",
                         (repayment_id,)).fetchone() is None:
                raise ValueError(t("db.err_repayment_missing"))
            debt_before = self._debt_balance_cents(c)
            before = self._balances_cents(c)
            c.execute("UPDATE debt_repayments SET date=?, amount=?, money_type=?, comment=? "
                      "WHERE id=?", (date, amount_c, money_type, comment.strip() or None,
                                     repayment_id))
            self._guard_surplus(c, debt_before, allow_surplus)
            self._guard_negative(c, before, allow_negative)

    def delete_debt_repayment(self, repayment_id: int) -> None:
        """Delete a debt repayment (increases debt / reduces surplus, so no surplus guard is needed)."""
        with self._conn() as c:
            row = c.execute("SELECT * FROM debt_repayments WHERE id=?",
                            (repayment_id,)).fetchone()
            if row is None:
                raise ValueError(t("db.err_repayment_missing"))
            c.execute("DELETE FROM debt_repayments WHERE id=?", (repayment_id,))
            snapshot = dict(row); snapshot["_kind"] = "debt_repayment"; return snapshot

    def get_debt_repayment(self, repayment_id: int) -> Optional[sqlite3.Row]:
        with self._conn() as c:
            return c.execute("SELECT * FROM debt_repayments WHERE id=?",
                             (repayment_id,)).fetchone()

    def search_debt_repayments(self, f: RepaymentFilter, limit: Optional[int] = None, offset: int = 0
                                 ) -> tuple[list[sqlite3.Row], int, int]:
        """Return `(page_rows, total_matching_count, total_matching_cents)`."""
        order_clause = _build_order_clause(f.order_by, f.order_dir, _REPAYMENT_SORT, "r")
        base, params = _repayment_search_base(f)
        with self._conn() as c:
            count, total = c.execute(
                f"SELECT COUNT(*), COALESCE(SUM(r.amount), 0) {base}", params).fetchone()
            query = (
                f"SELECT r.*,COALESCE(w.name,r.money_type) AS wallet_name {base} "
                f"{order_clause}")
            query_params = params
            if limit is not None:
                query += " LIMIT ? OFFSET ?"
                query_params = [*params, limit, offset]
            rows = c.execute(query, query_params).fetchall()
        return rows, count, total

    def has_matching_repayment_comments(self, f: RepaymentFilter) -> bool:
        """Return True if any repayment matching `f` (across all pages) has a non-empty comment."""
        base, params = _repayment_search_base(f)
        separator = " AND " if " WHERE " in base else " WHERE "
        with self._conn() as c:
            found = c.execute(
                f"SELECT EXISTS(SELECT 1 {base}{separator}COALESCE(r.comment, '') <> '')",
                params).fetchone()[0]
        return bool(found)

    # ---------- Balances ----------
    def get_balances(self) -> dict:
        """Return float euro balances per wallet, total debt balance, and net available balance."""
        with self._conn() as c:
            b = self._balances_cents(c)
            wallets = [dict(row) for row in c.execute(
                "SELECT id,name,tracks_balance,included_in_net,role,opening_balance_cents FROM wallets "
                "ORDER BY name COLLATE NOCASE")]
        net_c = _net_available_cents(wallets, b, b["debt_balance"])
        return {"wallets": [{**w, "balance": from_cents(b.get(w["id"], 0))} for w in wallets],
                "debt_balance": from_cents(b["debt_balance"]),
                "net_available": from_cents(net_c)}

    # ---------- Statistics ----------
    def get_category_breakdown(self, year_month: Optional[str] = None) -> list[dict]:
        """Return category expense shares for `'YYYY-MM'` (or all-time when None), counting effective spend."""
        sql = ("SELECT cat.name AS category, SUM(e.amount + e.additional_amount) AS total "
               "FROM expenses e JOIN categories cat ON cat.id=e.category_id ")
        params: tuple = ()
        if year_month:
            sql += "WHERE strftime('%Y-%m', e.date)=? "
            params = (year_month,)
        sql += "GROUP BY cat.id ORDER BY total DESC"
        with self._conn() as c:
            rows = c.execute(sql, params).fetchall()
        grand = sum(r["total"] for r in rows) or 1            # guard against division by zero
        return [{"category": r["category"], "amount": from_cents(r["total"]),
                 "percent": round(r["total"] * 100 / grand, 1)} for r in rows]

    def get_statistics_date_bounds(self) -> tuple[Optional[str], Optional[str]]:
        """Return `(min_date, max_date)` across all income, expenses, and debt repayments."""
        with self._conn() as c:
            row = c.execute(
                "SELECT MIN(date), MAX(date) FROM ("
                "SELECT date FROM income UNION ALL "
                "SELECT date FROM expenses UNION ALL "
                "SELECT date FROM debt_repayments)"
            ).fetchone()
        return row[0], row[1]

    def get_statistics_balance_before(self, date_text: str) -> int:
        """Return cumulative net cashflow in cents strictly prior to `date_text`."""
        with self._conn() as c:
            row = c.execute(
                "SELECT "
                "(SELECT COALESCE(SUM(amount), 0) FROM income WHERE date < ?) - "
                "(SELECT COALESCE(SUM(amount + additional_amount), 0) FROM expenses WHERE date < ?) - "
                "(SELECT COALESCE(SUM(amount), 0) FROM debt_repayments WHERE date < ?)",
                (date_text, date_text, date_text)).fetchone()
        return row[0]

    def get_monthly_statistics(self, date_from: Optional[str] = None,
                               date_to: Optional[str] = None) -> list[dict]:
        """Return monthly aggregated income, expense, and debt-repayment totals in cents."""
        return self._get_trend_statistics("%Y-%m", date_from, date_to)

    def get_daily_statistics(self, date_from: Optional[str] = None,
                             date_to: Optional[str] = None) -> list[dict]:
        """Return daily aggregated income, expense, and debt-repayment totals in cents."""
        return self._get_trend_statistics("%Y-%m-%d", date_from, date_to)

    def _get_trend_statistics(self, date_format: str, date_from: Optional[str],
                              date_to: Optional[str]) -> list[dict]:
        where = []
        params = []
        if date_from:
            where.append("date >= ?")
            params.append(date_from)
        if date_to:
            where.append("date <= ?")
            params.append(date_to)
        filter_sql = f" WHERE {' AND '.join(where)}" if where else ""
        income_params = tuple(params)
        expense_params = tuple(params)
        with self._conn() as c:
            rows = c.execute(
                "SELECT period, SUM(income_cents) AS income_cents, "
                "SUM(expense_cents) AS expense_cents, "
                "SUM(repayment_cents) AS repayment_cents FROM ("
                f"SELECT strftime('{date_format}', date) AS period, SUM(amount) AS income_cents, "
                f"0 AS expense_cents, 0 AS repayment_cents FROM income{filter_sql} GROUP BY period "
                "UNION ALL "
                f"SELECT strftime('{date_format}', date) AS period, 0 AS income_cents, "
                f"SUM(amount + additional_amount) AS expense_cents, 0 AS repayment_cents "
                f"FROM expenses{filter_sql} GROUP BY period "
                "UNION ALL "
                f"SELECT strftime('{date_format}', date) AS period, 0 AS income_cents, "
                f"0 AS expense_cents, SUM(amount) AS repayment_cents "
                f"FROM debt_repayments{filter_sql} GROUP BY period"
                ") WHERE period IS NOT NULL GROUP BY period ORDER BY period",
                [*income_params, *expense_params, *tuple(params)]).fetchall()
        return [dict(row) for row in rows]

    def get_category_subcategory_breakdown(self, year_month: Optional[str] = None) -> dict:
        """Return per-subcategory spending and period income/expense totals in cents.

        Includes zero-spend subcategories via `LEFT JOIN` so UI filter trees display the full taxonomy.
        """
        expense_join = "e.category_id=cat.id AND e.subcategory_id=sub.id"
        row_params: tuple = ()
        expense_where = ""
        income_where = ""
        if year_month:
            expense_join += " AND strftime('%Y-%m', e.date)=?"
            row_params = (year_month,)
            expense_where = " WHERE strftime('%Y-%m', date)=?"
            income_where = expense_where

        with self._conn() as c:
            rows = c.execute(
                "SELECT cat.id AS category_id, cat.name AS category, "
                "sub.id AS subcategory_id, COALESCE(sub.name, '') AS subcategory, "
                "COALESCE(SUM(e.amount + e.additional_amount), 0) AS amount_cents "
                "FROM categories cat "
                "LEFT JOIN subcategories sub ON sub.category_id=cat.id "
                f"LEFT JOIN expenses e ON {expense_join} "
                "GROUP BY cat.id, cat.name, sub.id, sub.name "
                "ORDER BY cat.name, sub.name",
                row_params).fetchall()
            total_expenses = c.execute(
                f"SELECT COALESCE(SUM(amount + additional_amount), 0) FROM expenses{expense_where}",
                (year_month,) if year_month else ()).fetchone()[0]
            total_income = c.execute(
                f"SELECT COALESCE(SUM(amount), 0) FROM income{income_where}",
                (year_month,) if year_month else ()).fetchone()[0]

        return {
            "rows": [dict(row) for row in rows],
            "total_expenses_cents": total_expenses,
            "total_income_cents": total_income,
        }

    # ---------- Transfers ----------
    def add_transfer(self, date: str, from_wallet_id: str, to_wallet_id: str,
                     amount, comment: str = "", allow_negative: bool = True) -> int:
        amount_c = to_cents(amount)
        if amount_c <= 0:
            raise ValueError(t("db.err_transfer_amount_positive"))
        if from_wallet_id == to_wallet_id:
            raise ValueError(t("db.err_transfer_same_wallets"))
        with self._conn() as c:
            before = self._balances_cents(c)
            for wallet_id, missing_key in (
                (from_wallet_id, "db.err_transfer_source_missing"),
                (to_wallet_id, "db.err_transfer_dest_missing"),
            ):
                row = c.execute("SELECT * FROM wallets WHERE id=?", (wallet_id,)).fetchone()
                if row is None:
                    raise ValueError(t(missing_key))
                if not row["tracks_balance"] or row["role"] == C.ROLE_DEBT_SOURCE:
                    raise ValueError(t("db.err_transfer_tracked_non_debt"))
            cur = c.execute(
                "INSERT INTO transfers(date,from_wallet_id,to_wallet_id,amount,comment) "
                "VALUES (?,?,?,?,?)",
                (date, from_wallet_id, to_wallet_id, amount_c, comment.strip() or None))
            self._guard_negative(c, before, allow_negative)
            return cur.lastrowid

    def update_transfer(self, transfer_id: int, date: str, from_wallet_id: str,
                        to_wallet_id: str, amount, comment: str = "",
                        allow_negative: bool = True) -> None:
        amount_c = to_cents(amount)
        if amount_c <= 0:
            raise ValueError(t("db.err_transfer_amount_positive"))
        if from_wallet_id == to_wallet_id:
            raise ValueError(t("db.err_transfer_same_wallets"))
        with self._conn() as c:
            before = self._balances_cents(c)
            for wallet_id in (from_wallet_id, to_wallet_id):
                row = c.execute("SELECT * FROM wallets WHERE id=?", (wallet_id,)).fetchone()
                if row is None or not row["tracks_balance"] or row["role"] == C.ROLE_DEBT_SOURCE:
                    raise ValueError(t("db.err_transfer_valid_tracked"))
            c.execute(
                "UPDATE transfers SET date=?,from_wallet_id=?,to_wallet_id=?,amount=?,comment=? "
                "WHERE id=?", (date, from_wallet_id, to_wallet_id, amount_c,
                               comment.strip() or None, transfer_id))
            self._guard_negative(c, before, allow_negative)

    def get_transfer(self, transfer_id: int) -> Optional[sqlite3.Row]:
        with self._conn() as c:
            return c.execute(
                "SELECT t.*,wf.name AS from_wallet,wt.name AS to_wallet "
                "FROM transfers t JOIN wallets wf ON wf.id=t.from_wallet_id "
                "JOIN wallets wt ON wt.id=t.to_wallet_id WHERE t.id=?",
                (transfer_id,)).fetchone()

    def get_transfers(self) -> list[sqlite3.Row]:
        with self._conn() as c:
            return c.execute(
                "SELECT t.*,wf.name AS from_wallet,wt.name AS to_wallet "
                "FROM transfers t JOIN wallets wf ON wf.id=t.from_wallet_id "
                "JOIN wallets wt ON wt.id=t.to_wallet_id "
                "ORDER BY t.date DESC,t.id DESC").fetchall()

    def delete_transfer(self, transfer_id: int, allow_negative: bool = True) -> dict:
        with self._conn() as c:
            row = c.execute("SELECT * FROM transfers WHERE id=?", (transfer_id,)).fetchone()
            if row is None:
                raise ValueError(t("db.err_transfer_missing"))
            before = self._balances_cents(c)
            c.execute("DELETE FROM transfers WHERE id=?", (transfer_id,))
            self._guard_negative(c, before, allow_negative)
            snapshot = dict(row); snapshot["_kind"] = "transfer"; return snapshot

    def search_transfers(self, f: TransferFilter, limit: Optional[int] = None, offset: int = 0
                         ) -> tuple[list[sqlite3.Row], int, int]:
        order_clause = _build_order_clause(f.order_by, f.order_dir, _TRANSFER_SORT, "t")
        base, params = _transfer_search_base(f)
        with self._conn() as c:
            count, total = c.execute(
                f"SELECT COUNT(*),COALESCE(SUM(t.amount),0) {base}", params).fetchone()
            query = (f"SELECT t.*,wf.name AS from_wallet,wt.name AS to_wallet {base} "
                     f"{order_clause}")
            query_params = params
            if limit is not None:
                query += " LIMIT ? OFFSET ?"
                query_params = [*params, limit, offset]
            rows = c.execute(query, query_params).fetchall()
        return rows, count, total

    def has_matching_transfer_comments(self, f: TransferFilter) -> bool:
        """Return True if any transfer matching `f` (across all pages) has a non-empty comment."""
        base, params = _transfer_search_base(f)
        separator = " AND " if " WHERE " in base else " WHERE "
        with self._conn() as c:
            found = c.execute(
                f"SELECT EXISTS(SELECT 1 {base}{separator}COALESCE(t.comment, '') <> '')",
                params).fetchone()[0]
        return bool(found)

    # ---------- Opening balances & monthly budgets ----------
    def correct_opening_balance(self, wallet_id: str, actual_cents: int) -> dict:
        """Reconcile a tracked wallet to `actual_cents` by adjusting `opening_balance_cents` by the delta."""
        with self._conn() as c:
            row = c.execute("SELECT * FROM wallets WHERE id=?", (wallet_id,)).fetchone()
            if row is None:
                raise ValueError(t("db.err_wallet_not_found"))
            if not row["tracks_balance"]:
                raise ValueError(t("db.err_adjust_balance_tracked_only"))
            current = self._balances_cents(c)[wallet_id]
            difference = int(actual_cents) - current
            c.execute("UPDATE wallets SET opening_balance_cents=opening_balance_cents+? WHERE id=?",
                      (difference, wallet_id))
            return {"current_cents": current, "new_cents": int(actual_cents),
                    "difference_cents": difference}

    def set_category_budget(self, category_id: int, monthly_limit_cents: int) -> None:
        if monthly_limit_cents <= 0:
            raise ValueError(t("db.err_budget_limit_positive"))
        with self._conn() as c:
            if c.execute("SELECT 1 FROM categories WHERE id=?", (category_id,)).fetchone() is None:
                raise ValueError(t("db.err_category_not_found"))
            c.execute("INSERT INTO category_budgets(category_id,monthly_limit_cents) VALUES (?,?) "
                      "ON CONFLICT(category_id) DO UPDATE SET monthly_limit_cents=excluded.monthly_limit_cents",
                      (category_id, int(monthly_limit_cents)))

    def clear_category_budget(self, category_id: int) -> None:
        with self._conn() as c:
            c.execute("DELETE FROM category_budgets WHERE category_id=?", (category_id,))

    @staticmethod
    def _spent_rows(conn, month: str) -> list[sqlite3.Row]:
        """Single source of truth for budget spending: effective amount (amount + additional_amount,
        i.e. including allocated parts of 'double' expenses) per subcategory for 'YYYY-MM'."""
        return conn.execute(
            "SELECT e.category_id, e.subcategory_id, "
            "SUM(e.amount + e.additional_amount) AS spent_cents "
            "FROM expenses e WHERE strftime('%Y-%m', e.date)=? "
            "GROUP BY e.category_id, e.subcategory_id", (month,)).fetchall()

    @staticmethod
    def _spent_totals(rows) -> tuple[dict[int, int], dict[int, int]]:
        by_category: dict[int, int] = {}
        by_sub: dict[int, int] = {}
        for r in rows:
            by_sub[r["subcategory_id"]] = r["spent_cents"]
            by_category[r["category_id"]] = by_category.get(r["category_id"], 0) + r["spent_cents"]
        return by_category, by_sub

    def get_spent_totals(self, year_month: Optional[str] = None
                         ) -> tuple[dict[int, int], dict[int, int]]:
        """({category_id: spent_cents}, {subcategory_id: spent_cents}) for the month (default: current)."""
        month = year_month or date.today().strftime("%Y-%m")
        with self._conn() as c:
            return self._spent_totals(self._spent_rows(c, month))

    def get_category_budgets(self, year_month: Optional[str] = None) -> list[dict]:
        month = year_month or date.today().strftime("%Y-%m")
        with self._conn() as c:
            budgets = c.execute(
                "SELECT cat.id AS category_id, cat.name AS category, b.monthly_limit_cents "
                "FROM category_budgets b JOIN categories cat ON cat.id=b.category_id "
                "ORDER BY cat.name").fetchall()
            by_category, _ = self._spent_totals(self._spent_rows(c, month))
        return [{**dict(r), "spent_cents": by_category.get(r["category_id"], 0)} for r in budgets]

    def set_subcategory_budget(self, subcategory_id: int, monthly_limit_cents: int) -> None:
        if monthly_limit_cents <= 0:
            raise ValueError(t("db.err_budget_limit_positive"))
        with self._conn() as c:
            if c.execute("SELECT 1 FROM subcategories WHERE id=?", (subcategory_id,)).fetchone() is None:
                raise ValueError(t("db.err_subcategory_not_found"))
            c.execute("INSERT INTO subcategory_budgets(subcategory_id,monthly_limit_cents) VALUES (?,?) "
                      "ON CONFLICT(subcategory_id) DO UPDATE SET "
                      "monthly_limit_cents=excluded.monthly_limit_cents",
                      (subcategory_id, int(monthly_limit_cents)))

    def clear_subcategory_budget(self, subcategory_id: int) -> None:
        with self._conn() as c:
            c.execute("DELETE FROM subcategory_budgets WHERE subcategory_id=?", (subcategory_id,))

    def get_budget_limits(self) -> tuple[dict[int, int], dict[int, int]]:
        """({category_id: limit_cents}, {subcategory_id: limit_cents})."""
        with self._conn() as c:
            cats = {r[0]: r[1] for r in c.execute(
                "SELECT category_id, monthly_limit_cents FROM category_budgets")}
            subs = {r[0]: r[1] for r in c.execute(
                "SELECT subcategory_id, monthly_limit_cents FROM subcategory_budgets")}
        return cats, subs

    # ---------- Recurring transactions ----------
    def add_recurring(self, data: dict) -> int:
        required = ("kind","frequency","start_date","wallet_id")
        if any(k not in data for k in required):
            raise ValueError(t("db.err_recurring_missing_fields"))
        if data["kind"] not in ("income","expense") or data["frequency"] not in ("monthly","weekly"):
            raise ValueError(t("db.err_recurring_invalid_kind_freq"))
        fields = ("kind","frequency","start_date","end_date","next_due_date","active","wallet_id",
                  "source_id","category_id","subcategory_id","amount","quantity",
                  "additional_amount","additional_wallet_id","comment")
        values = {k: data.get(k) for k in fields}
        values["start_date"] = normalize_iso_date(str(values["start_date"]))
        values["end_date"] = (
            normalize_iso_date(str(values["end_date"])) if values.get("end_date") else None
        )
        values["next_due_date"] = (
            normalize_iso_date(str(values["next_due_date"]))
            if values.get("next_due_date") else values["start_date"]
        )
        values["active"] = int(values["active"] if values.get("active") is not None else 1)
        values["additional_amount"] = int(values["additional_amount"] or 0)
        with self._conn() as c:
            cur = c.execute(
                "INSERT INTO recurring_transactions(kind,frequency,start_date,end_date,next_due_date,"
                "active,wallet_id,source_id,category_id,subcategory_id,amount,quantity,"
                "additional_amount,additional_wallet_id,comment) "
                "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                tuple(values[k] for k in fields))
            return cur.lastrowid

    def update_recurring(self, rule_id: int, data: dict) -> None:
        allowed = {"kind","frequency","start_date","end_date","next_due_date","active","wallet_id",
                   "source_id","category_id","subcategory_id","amount","quantity",
                   "additional_amount","additional_wallet_id","comment"}
        updates = {k: v for k, v in data.items() if k in allowed}
        if not updates:
            raise ValueError(t("db.err_no_changes"))
        for date_col in ("start_date", "end_date", "next_due_date"):
            if date_col in updates:
                if updates[date_col]:
                    updates[date_col] = normalize_iso_date(str(updates[date_col]))
                elif date_col == "end_date":
                    updates[date_col] = None
        updates["active"] = int(updates["active"]) if "active" in updates else updates.get("active")
        with self._conn() as c:
            if c.execute("SELECT 1 FROM recurring_transactions WHERE id=?", (rule_id,)).fetchone() is None:
                raise ValueError(t("db.err_recurring_not_found"))
            c.execute("UPDATE recurring_transactions SET "
                      + ",".join(f"{k}=?" for k in updates)
                      + " WHERE id=?", [*updates.values(), rule_id])

    def get_recurring(self) -> list[sqlite3.Row]:
        with self._conn() as c:
            return c.execute("SELECT * FROM recurring_transactions ORDER BY next_due_date,id").fetchall()

    def get_recurring_rule(self, rule_id: int) -> Optional[sqlite3.Row]:
        with self._conn() as c:
            return c.execute("SELECT * FROM recurring_transactions WHERE id=?", (rule_id,)).fetchone()

    def delete_recurring(self, rule_id: int) -> None:
        with self._conn() as c:
            c.execute("DELETE FROM recurring_transactions WHERE id=?", (rule_id,))

    def set_recurring_active(self, rule_id: int, active: bool) -> None:
        with self._conn() as c:
            c.execute("UPDATE recurring_transactions SET active=? WHERE id=?", (int(active), rule_id))

    def generate_due_recurring(self, today: Optional[str] = None) -> int:
        """Generate at most 366 occurrences per rule in one transaction per rule."""
        today_iso = today or date.today().isoformat()
        today_obj = date.fromisoformat(today_iso)
        generated = 0
        with self._conn() as c:
            rules = c.execute("SELECT * FROM recurring_transactions WHERE active=1 "
                              "ORDER BY id").fetchall()
            for rule in rules:
                try:
                    due = parse_iso_date(rule["next_due_date"])
                    start = parse_iso_date(rule["start_date"])
                    end = parse_iso_date(rule["end_date"]) if rule["end_date"] else None
                except (TypeError, ValueError):
                    logger.warning("Invalid date in recurring rule %s", rule["id"])
                    continue
                count = 0
                while due <= today_obj and count < 366:
                    if end and due > end:
                        break
                    if rule["kind"] == "income":
                        wallet = c.execute("SELECT * FROM wallets WHERE id=?", (rule["wallet_id"],)).fetchone()
                        source = c.execute("SELECT 1 FROM sources WHERE id=?", (rule["source_id"],)).fetchone() if rule["source_id"] else None
                        if (not wallet or not wallet["can_receive_income"] or wallet["role"] == C.ROLE_DEBT_SOURCE
                                or not source or not rule["amount"] or rule["amount"] <= 0):
                            logger.warning("Invalid recurring income rule %s", rule["id"])
                            break
                        c.execute("INSERT INTO income(date,source_id,amount,money_type) VALUES (?,?,?,?)",
                                  (due.isoformat(), rule["source_id"], rule["amount"], rule["wallet_id"]))
                    else:
                        wallet = c.execute("SELECT * FROM wallets WHERE id=?", (rule["wallet_id"],)).fetchone()
                        sub = c.execute("SELECT * FROM subcategories WHERE id=?", (rule["subcategory_id"],)).fetchone() if rule["subcategory_id"] else None
                        if (not wallet or not wallet["can_pay_expenses"] or not sub
                                or sub["category_id"] != rule["category_id"]):
                            logger.warning("Invalid recurring expense rule %s", rule["id"])
                            break
                        if sub["fixed_price_cents"] is not None:
                            qty = rule["quantity"] or 1
                            amount_c = sub["fixed_price_cents"] * qty
                            unit = sub["fixed_price_cents"]
                        else:
                            amount_c = rule["amount"] or 0
                            qty = None
                            unit = None
                        allocation = rule["additional_wallet_id"] or sub["additional_wallet_id"]
                        additional_c = rule["additional_amount"] or 0
                        if additional_c and (not allocation):
                            logger.warning("Invalid additional allocation in recurring rule %s", rule["id"])
                            break
                        if sub["fixed_price_cents"] is None and amount_c <= 0:
                            logger.warning("Invalid amount in recurring rule %s", rule["id"])
                            break
                        c.execute(
                            "INSERT INTO expenses(date,category_id,subcategory_id,payment_method,"
                            "quantity,unit_price,amount,additional_amount,additional_wallet_id,comment) "
                            "VALUES (?,?,?,?,?,?,?,?,?,?)",
                            (due.isoformat(), sub["category_id"], sub["id"], rule["wallet_id"],
                             qty, unit, amount_c, additional_c, allocation,
                             rule["comment"]))
                    count += 1
                    generated += 1
                    due = next_occurrence(due, start, rule["frequency"])
                if count:
                    c.execute("UPDATE recurring_transactions SET next_due_date=? WHERE id=?",
                              (due.isoformat(), rule["id"]))
        return generated

    def get_upcoming_recurring(self, days: int = 14, today: Optional[str] = None) -> dict:
        """Project active recurring rules up to `today + days` (inclusive) without modifying the DB,
        simulating each occurrence's impact on net available funds using the exact `get_balances` rules."""
        today_obj = date.fromisoformat(today) if today else date.today()
        horizon = date.fromordinal(today_obj.toordinal() + max(0, int(days)))
        with self._conn() as c:
            balances = self._balances_cents(c)
            wallets = [dict(r) for r in c.execute("SELECT * FROM wallets")]
            wallets_by_id = {w["id"]: w for w in wallets}
            sources = {r["id"]: r["name"] for r in c.execute("SELECT id,name FROM sources")}
            subs = {r["id"]: dict(r) for r in c.execute("SELECT * FROM subcategories")}
            rules = c.execute(
                "SELECT * FROM recurring_transactions WHERE active=1 ORDER BY id"
            ).fetchall()

        current_net = _net_available_cents(wallets, balances, balances["debt_balance"])
        raw_items: list[dict] = []
        for rule in rules:
            try:
                due = parse_iso_date(rule["next_due_date"])
                start = parse_iso_date(rule["start_date"])
                end = parse_iso_date(rule["end_date"]) if rule["end_date"] else None
            except (TypeError, ValueError):
                continue
            wallet = wallets_by_id.get(rule["wallet_id"])
            if not wallet:
                continue
            count = 0
            while due <= horizon and count < 366:
                if end and due > end:
                    break
                if rule["kind"] == "income":
                    src_name = sources.get(rule["source_id"]) if rule["source_id"] else None
                    if (not wallet["can_receive_income"] or wallet["role"] == C.ROLE_DEBT_SOURCE
                            or not src_name or not rule["amount"] or rule["amount"] <= 0):
                        break
                    primary_c = int(rule["amount"])
                    additional_c = 0
                    allocation = None
                    label = src_name
                else:
                    sub = subs.get(rule["subcategory_id"]) if rule["subcategory_id"] else None
                    if (not wallet["can_pay_expenses"] or not sub
                            or sub["category_id"] != rule["category_id"]):
                        break
                    if sub["fixed_price_cents"] is not None:
                        qty = rule["quantity"] or 1
                        primary_c = int(sub["fixed_price_cents"]) * int(qty)
                    else:
                        primary_c = int(rule["amount"] or 0)
                    allocation = rule["additional_wallet_id"] or sub["additional_wallet_id"]
                    additional_c = int(rule["additional_amount"] or 0)
                    if additional_c and not allocation:
                        break
                    if sub["fixed_price_cents"] is None and primary_c <= 0:
                        break
                    label = sub["name"]
                raw_items.append({
                    "date": due.isoformat(),
                    "rule_id": int(rule["id"]),
                    "kind": rule["kind"],
                    "label": label,
                    "wallet_id": wallet["id"],
                    "wallet": wallet["name"],
                    "amount_cents": primary_c + additional_c,
                    "_primary_cents": primary_c,
                    "_additional_cents": additional_c,
                    "_allocation_id": allocation,
                    "overdue": due <= today_obj,
                })
                count += 1
                due = next_occurrence(due, start, rule["frequency"])

        raw_items.sort(key=lambda item: (item["date"], item["rule_id"]))
        sim = dict(balances)
        running_net = current_net
        items: list[dict] = []
        for entry in raw_items:
            w = wallets_by_id[entry["wallet_id"]]
            primary_c = entry.pop("_primary_cents")
            additional_c = entry.pop("_additional_cents")
            allocation_id = entry.pop("_allocation_id")
            if entry["kind"] == "income":
                if w["tracks_balance"]:
                    sim[w["id"]] = sim.get(w["id"], 0) + primary_c
            else:
                if w["tracks_balance"] and w["expense_reduces_balance"]:
                    sim[w["id"]] = sim.get(w["id"], 0) - primary_c
                if w["role"] == C.ROLE_DEBT_SOURCE:
                    sim["debt_balance"] = sim.get("debt_balance", 0) + primary_c
                if additional_c and allocation_id in wallets_by_id:
                    alloc_w = wallets_by_id[allocation_id]
                    if alloc_w["tracks_balance"]:
                        sim[allocation_id] = sim.get(allocation_id, 0) - additional_c
            new_net = _net_available_cents(wallets, sim, sim["debt_balance"])
            entry["net_effect_cents"] = new_net - running_net
            running_net = new_net
            items.append(entry)

        return {
            "days": int(days),
            "today": today_obj.isoformat(),
            "horizon": horizon.isoformat(),
            "items": items,
            "current_net_cents": current_net,
            "projected_net_cents": running_net,
            "net_delta_cents": running_net - current_net,
        }

    def generate_due(self, today: Optional[str] = None) -> int:
        return self.generate_due_recurring(today)

    # ---------- Undo / restore ----------
    def restore_deleted(self, snapshot: dict) -> int:
        """Re-insert a deleted income, expense, debt repayment, or transfer from its undo snapshot."""
        if not snapshot:
            raise ValueError(t("db.err_undo_unavailable"))
        kind = snapshot.get("_kind")
        allowed = {"income","expense","debt_repayment","transfer"}
        if kind not in allowed:
            raise ValueError(t("db.err_restore_entry_unsupported"))
        with self._conn() as c:
            if kind == "income":
                cols = ("id","date","source_id","amount","money_type")
                c.execute("INSERT OR REPLACE INTO income(id,date,source_id,amount,money_type) "
                          "VALUES (?,?,?,?,?)", tuple(snapshot.get(k) for k in cols))
            elif kind == "expense":
                cols = ("id","date","category_id","subcategory_id","payment_method","quantity",
                        "unit_price","amount","additional_amount","additional_wallet_id","comment")
                c.execute("INSERT OR REPLACE INTO expenses(id,date,category_id,subcategory_id,"
                          "payment_method,quantity,unit_price,amount,additional_amount,"
                          "additional_wallet_id,comment) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                          tuple(snapshot.get(k) for k in cols))
            elif kind == "debt_repayment":
                cols = ("id","date","amount","money_type","comment")
                c.execute("INSERT OR REPLACE INTO debt_repayments(id,date,amount,money_type,comment) "
                          "VALUES (?,?,?,?,?)", tuple(snapshot.get(k) for k in cols))
            else:
                cols = ("id","date","from_wallet_id","to_wallet_id","amount","comment")
                c.execute("INSERT OR REPLACE INTO transfers(id,date,from_wallet_id,to_wallet_id,amount,comment) "
                          "VALUES (?,?,?,?,?,?)", tuple(snapshot.get(k) for k in cols))
            return int(snapshot["id"])

    # ---------- Dashboard / Export ----------
    def get_latest_transactions(self, limit: int = 5) -> list[dict]:
        """Return the `limit` most recent income, expense, and transfer entries in a single bounded query.

        Ordered by `(date DESC, id DESC)`, breaking same-date/same-id ties in the stable order
        income -> expense -> transfer to match the historical Python sort.
        """
        bound = int(limit)
        if bound <= 0:
            return []
        with self._conn() as c:
            rows = c.execute(
                """
                SELECT date, id, type, label, amount, signed
                FROM (
                    SELECT i.date AS date,
                           i.id AS id,
                           'income' AS type,
                           s.name AS label,
                           i.amount AS amount,
                           i.amount AS signed,
                           0 AS type_rank
                    FROM income i
                    JOIN sources s ON s.id = i.source_id
                    UNION ALL
                    SELECT e.date AS date,
                           e.id AS id,
                           'expense' AS type,
                           sub.name AS label,
                           (e.amount + e.additional_amount) AS amount,
                           -(e.amount + e.additional_amount) AS signed,
                           1 AS type_rank
                    FROM expenses e
                    JOIN categories cat ON cat.id = e.category_id
                    JOIN subcategories sub ON sub.id = e.subcategory_id
                    UNION ALL
                    SELECT t.date AS date,
                           t.id AS id,
                           'transfer' AS type,
                           (wf.name || ' ⇄ ' || wt.name) AS label,
                           t.amount AS amount,
                           0 AS signed,
                           2 AS type_rank
                    FROM transfers t
                    JOIN wallets wf ON wf.id = t.from_wallet_id
                    JOIN wallets wt ON wt.id = t.to_wallet_id
                )
                ORDER BY date DESC, id DESC, type_rank ASC
                LIMIT ?
                """,
                (bound,),
            ).fetchall()
        return [dict(r) for r in rows]

    def get_full_history(self) -> list[dict]:
        """Return unified income, expense, and repayment history with stable English keys:
        `date`, `type`, `category`, `subcategory`, `amount` (float euros), `wallet`, `comment`."""
        with self._conn() as c:
            rows = c.execute("""
                SELECT i.date AS "date", 'income' AS "type", NULL AS "category",
                       s.name AS "subcategory", i.amount/100.0 AS "amount",
                       COALESCE(wi.name,i.money_type) AS "wallet",
                       NULL AS "comment"
                FROM income i JOIN sources s ON s.id=i.source_id
                LEFT JOIN wallets wi ON wi.id=i.money_type
                UNION ALL
                SELECT e.date, 'expense', cat.name, sub.name,
                       (e.amount + e.additional_amount)/100.0,
                       COALESCE(we.name,e.payment_method),
                       e.comment
                FROM expenses e JOIN categories cat ON cat.id=e.category_id
                                JOIN subcategories sub ON sub.id=e.subcategory_id
                                LEFT JOIN wallets we ON we.id=e.payment_method
                UNION ALL
                SELECT r.date, 'repayment', NULL, NULL, r.amount/100.0,
                       COALESCE(wr.name,r.money_type), r.comment
                FROM debt_repayments r LEFT JOIN wallets wr ON wr.id=r.money_type
                ORDER BY 1 DESC""").fetchall()
        return [dict(r) for r in rows]

    _DIAGNOSTICS_TABLES: tuple[str, ...] = (
        "app_settings",
        "categories",
        "category_budgets",
        "debt_repayments",
        "expenses",
        "income",
        "recurring_transactions",
        "sources",
        "subcategories",
        "subcategory_budgets",
        "transfers",
        "wallets",
    )

    def get_diagnostics_info(self) -> dict:
        """Return privacy-safe structural metadata: schema version, file size, backup count, and row counts."""
        table_counts: dict[str, int] = {}
        with self._conn() as c:
            schema_version = int(c.execute("PRAGMA user_version").fetchone()[0])
            for table in self._DIAGNOSTICS_TABLES:
                table_counts[table] = int(c.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0])
        try:
            db_size_bytes = self.db_path.stat().st_size if self.db_path.is_file() else 0
        except OSError:
            db_size_bytes = 0
        return {
            "schema_version": schema_version,
            "db_size_bytes": db_size_bytes,
            "backup_count": len(self.list_backups()),
            "table_counts": table_counts,
        }