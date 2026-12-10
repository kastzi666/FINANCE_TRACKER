"""One-time, local-only migration helper for a user's legacy Finance Tracker database.

This file is intentionally outside the application entry point and is not collected by
FinanceTracker.spec. It requires an explicit database path, JSON profile mapping, and
--apply. Never invoke it automatically from the app.
"""
from __future__ import annotations

import argparse
import json
import sqlite3
import sys
from datetime import datetime
from pathlib import Path
from uuid import uuid4


EXPECTED_COLUMNS = {
    "income": {"id", "date", "source_id", "amount", "money_type"},
    "expenses": {"id", "date", "category_id", "subcategory_id", "payment_method",
                 "quantity", "unit_price", "amount", "comment"},
    "debt_repayments": {"id", "date", "amount", "money_type", "comment"},
}
CURRENT_COLUMNS = {
    "income": ["id", "date", "source_id", "amount", "money_type"],
    "expenses": ["id", "date", "category_id", "subcategory_id", "payment_method",
                 "quantity", "unit_price", "amount", "additional_amount",
                 "additional_wallet_id", "comment"],
    "debt_repayments": ["id", "date", "amount", "money_type", "comment"],
}


def _tables(conn: sqlite3.Connection) -> set[str]:
    return {row[0] for row in conn.execute(
        "SELECT name FROM sqlite_master WHERE type='table'")}


def _columns(conn: sqlite3.Connection, table: str) -> set[str]:
    return {row[1] for row in conn.execute(f'PRAGMA table_info("{table}")')}


def _summary(conn: sqlite3.Connection) -> dict[str, tuple[int, int]]:
    """Return `{table: (row_count, total_cents)}` across income, expenses, and debt repayments."""
    result = {}
    for table in ("income", "expenses", "debt_repayments"):
        source_table = table if table in _tables(conn) else None
        if table == "debt_repayments" and "mentos_repayments" in _tables(conn):
            current_count = (conn.execute("SELECT COUNT(*) FROM debt_repayments").fetchone()[0]
                             if source_table else 0)
            legacy_count = conn.execute("SELECT COUNT(*) FROM mentos_repayments").fetchone()[0]
            if not current_count and legacy_count:
                source_table = "mentos_repayments"
        if source_table is None:
            result[table] = (0, 0)
            continue
        columns = _columns(conn, source_table)
        if table == "expenses":
            extra = "voucher_amount" if "voucher_amount" in columns else (
                "additional_amount" if "additional_amount" in columns else None)
            amount = "amount" + (f" + COALESCE({extra},0)" if extra else "")
        else:
            amount = "amount"
        count, total = conn.execute(
            f'SELECT COUNT(*), COALESCE(SUM({amount}),0) FROM "{source_table}"').fetchone()
        result[table] = (count, total)
    return result


def _transaction_snapshot(conn: sqlite3.Connection,
                          wallet_map: dict[str, str] | None = None) -> dict[str, list[tuple]]:
    tables = _tables(conn)
    snapshot = {}
    for table, fields in (
            ("sources", "id,name"),
            ("categories", "id,name")):
        snapshot[table] = [tuple(row) for row in conn.execute(
            f'SELECT {fields} FROM "{table}" ORDER BY id')]
    subcategory_columns = _columns(conn, "subcategories")
    subcategory_fields = [
        "id", "category_id", "name", "fixed_price_cents",
        "additional_wallet_id" if "additional_wallet_id" in subcategory_columns else "NULL",
        "group_name" if "group_name" in subcategory_columns else "NULL",
        "comment_hint" if "comment_hint" in subcategory_columns else "NULL",
    ]
    snapshot["subcategories"] = [tuple(row) for row in conn.execute(
        "SELECT " + ",".join(subcategory_fields) + " FROM subcategories ORDER BY id")]
    for table in ("income", "expenses", "debt_repayments"):
        source = table if table in tables else None
        if table == "debt_repayments" and "mentos_repayments" in tables:
            current_count = (conn.execute("SELECT COUNT(*) FROM debt_repayments").fetchone()[0]
                             if source else 0)
            legacy_count = conn.execute("SELECT COUNT(*) FROM mentos_repayments").fetchone()[0]
            if not current_count and legacy_count:
                source = "mentos_repayments"
        if source is None:
            snapshot[table] = []
            continue
        columns = _columns(conn, source)
        if table == "income":
            fields = "id,date,source_id,amount,money_type"
        elif table == "expenses":
            extra = "voucher_amount" if "voucher_amount" in columns else (
                "additional_amount" if "additional_amount" in columns else None)
            additional = f"COALESCE({extra},0)" if extra else "0"
            wallet = ("additional_wallet_id" if "additional_wallet_id" in columns else "NULL")
            fields = ("id,date,category_id,subcategory_id,quantity,unit_price,amount,"
                      f"{additional},payment_method,{wallet},comment")
        else:
            fields = "id,date,amount,money_type,comment"
        rows = [tuple(row) for row in conn.execute(
            f'SELECT {fields} FROM "{source}" ORDER BY id')]
        if wallet_map:
            if table == "income":
                rows = [(*row[:4], wallet_map.get(row[4], row[4])) for row in rows]
            elif table == "expenses":
                rows = [(*row[:8], wallet_map.get(row[8], row[8]),
                         wallet_map.get(row[9], row[9]) if row[9] is not None else None, row[10])
                        for row in rows]
            elif table == "debt_repayments":
                rows = [(*row[:3], wallet_map.get(row[3], row[3]), row[4]) for row in rows]
        snapshot[table] = rows
    if wallet_map:
        snapshot["subcategories"] = [
            (*row[:4], wallet_map.get(row[4], row[4]) if row[4] is not None else None, *row[5:])
            for row in snapshot["subcategories"]]
    return snapshot


def _expected_migrated_snapshot(snapshot: dict[str, list[tuple]], wallet_map: dict[str, str],
                                config: dict) -> dict[str, list[tuple]]:
    expected = {table: list(rows) for table, rows in snapshot.items()}
    expected["income"] = [(*row[:4], wallet_map.get(row[4], row[4]))
                          for row in expected["income"]]
    expected["expenses"] = [
        (*row[:8], wallet_map.get(row[8], row[8]),
         wallet_map.get(row[9], row[9]) if row[9] is not None else None, row[10])
        for row in expected["expenses"]]
    expected["debt_repayments"] = [(*row[:3], wallet_map.get(row[3], row[3]), row[4])
                                   for row in expected["debt_repayments"]]
    expected["subcategories"] = [
        (*row[:4], wallet_map.get(row[4], row[4]) if row[4] is not None else None, *row[5:])
        for row in expected["subcategories"]]

    subcategory_ids = {row[2]: row[0] for row in expected["subcategories"]}
    allocation = config.get("additional_allocation", {})
    for subcategory_name, old_wallet in allocation.items():
        wallet_id = wallet_map[old_wallet]
        subcategory_id = subcategory_ids[subcategory_name]
        expected["subcategories"] = [
            (*row[:4], wallet_id, *row[5:]) if row[0] == subcategory_id and row[4] is None else row
            for row in expected["subcategories"]]
        expected["expenses"] = [
            (*row[:9], wallet_id, row[10])
            if row[3] == subcategory_id and row[7] != 0 and row[9] is None else row
            for row in expected["expenses"]]

    for key, index in (("groups", 5), ("comment_hints", 6)):
        for subcategory_name, value in config.get(key, {}).items():
            subcategory_id = subcategory_ids[subcategory_name]
            expected["subcategories"] = [
                (*row[:index], value, *row[index + 1:])
                if row[0] == subcategory_id and row[index] is None else row
                for row in expected["subcategories"]]
    return expected


def _validate_wallet_references(conn: sqlite3.Connection) -> None:
    wallet_tables = (
        ("income", "money_type"),
        ("expenses", "payment_method"),
        ("expenses", "additional_wallet_id"),
        ("debt_repayments", "money_type"),
        ("subcategories", "additional_wallet_id"),
    )
    for table, column in wallet_tables:
        if table not in _tables(conn) or column not in _columns(conn, table):
            continue
        invalid = conn.execute(
            f'SELECT 1 FROM "{table}" t LEFT JOIN wallets w ON w.id=t."{column}" '
            f'WHERE t."{column}" IS NOT NULL AND w.id IS NULL LIMIT 1').fetchone()
        if invalid:
            raise sqlite3.IntegrityError(f"{table}.{column} contains an unmapped wallet.")


def _validate_config(conn: sqlite3.Connection, config: dict) -> set[str]:
    tables = _tables(conn)
    if "wallets" in tables and conn.execute("SELECT COUNT(*) FROM wallets").fetchone()[0]:
        raise ValueError("Ο πίνακας λογαριασμών περιέχει ήδη δεδομένα.")
    wallet_config = config.get("wallets", {})
    if not isinstance(wallet_config, dict):
        raise ValueError("Το πεδίο wallets πρέπει να είναι αντικείμενο JSON.")
    values = set()
    required_capabilities: dict[str, set[str]] = {}
    for table, column, capability in (
            ("income", "money_type", "can_receive_income"),
            ("expenses", "payment_method", "can_pay_expenses"),
            ("debt_repayments", "money_type", "can_repay_debt")):
        source = table if table in tables else None
        if table == "debt_repayments" and "mentos_repayments" in tables:
            current_count = (conn.execute("SELECT COUNT(*) FROM debt_repayments").fetchone()[0]
                             if source else 0)
            legacy_count = conn.execute("SELECT COUNT(*) FROM mentos_repayments").fetchone()[0]
            if current_count and legacy_count:
                raise ValueError("Υπάρχουν εγγραφές και στους δύο πίνακες αποπληρωμών.")
            if not current_count and legacy_count:
                source = "mentos_repayments"
        if source:
            for row in conn.execute(f'SELECT DISTINCT "{column}" FROM "{source}"'):
                values.add(row[0])
                required_capabilities.setdefault(row[0], set()).add(capability)
    if "expenses" in tables and "additional_wallet_id" in _columns(conn, "expenses"):
        codes = [row[0] for row in conn.execute(
            "SELECT DISTINCT additional_wallet_id FROM expenses "
            "WHERE additional_wallet_id IS NOT NULL")]
        values.update(codes)
        for code in codes:
            required_capabilities.setdefault(code, set()).add("can_pay_expenses")
    if "subcategories" in tables and "additional_wallet_id" in _columns(conn, "subcategories"):
        codes = [row[0] for row in conn.execute(
            "SELECT DISTINCT additional_wallet_id FROM subcategories "
            "WHERE additional_wallet_id IS NOT NULL")]
        values.update(codes)
        for code in codes:
            required_capabilities.setdefault(code, set()).add("can_pay_expenses")
    unmapped = values - set(wallet_config)
    if unmapped:
        raise ValueError("Το config πρέπει να περιλαμβάνει κάθε παλιά μορφή λογαριασμού: "
                         + ", ".join(sorted(unmapped)))
    role_source = config.get("debt_source")
    if role_source is not None and role_source not in wallet_config:
        raise ValueError("debt_source πρέπει να είναι κλειδί στο wallets")

    names = []
    for old_code, details in wallet_config.items():
        if isinstance(details, str):
            details = {"name": details}
        if not isinstance(details, dict):
            raise ValueError(f"Ρυθμίσεις λογαριασμού μη έγκυρες για {old_code}")
        name = str(details.get("name", old_code)).strip()
        if not name:
            raise ValueError(f"Κενό όνομα για λογαριασμό {old_code}")
        names.append(name.casefold())
        for field in ("can_receive_income", "can_pay_expenses", "can_repay_debt",
                      "tracks_balance", "expense_reduces_balance", "included_in_net"):
            value = details.get(field, field not in ("can_repay_debt",))
            if type(value) not in (bool, int) or int(value) not in (0, 1):
                raise ValueError(f"{field} πρέπει να είναι boolean για λογαριασμό {old_code}")
    if len(names) != len(set(names)):
        raise ValueError("Τα ονόματα λογαριασμών πρέπει να είναι μοναδικά.")

    for old_code, capabilities in required_capabilities.items():
        details = wallet_config[old_code]
        if isinstance(details, str):
            details = {}
        for capability in capabilities:
            if not details.get(capability, capability != "can_repay_debt"):
                raise ValueError(f"Ο λογαριασμός {old_code} χρησιμοποιείται σε παλιές "
                                 f"εγγραφές και χρειάζεται {capability}=true.")

    for key in ("additional_allocation", "groups", "comment_hints"):
        mapping = config.get(key, {})
        if not isinstance(mapping, dict):
            raise ValueError(f"Το πεδίο {key} πρέπει να είναι αντικείμενο JSON.")
        for subcategory_name, value in mapping.items():
            rows = conn.execute("SELECT id FROM subcategories WHERE name=?",
                                (subcategory_name,)).fetchall()
            if len(rows) != 1:
                raise ValueError(f"Η υποκατηγορία {subcategory_name!r} δεν βρέθηκε μοναδικά.")
            if key == "additional_allocation" and value not in wallet_config:
                raise ValueError(f"Άγνωστος λογαριασμός πρόσθετης κατανομής: {value}")
            if key != "additional_allocation" and not isinstance(value, str):
                raise ValueError(f"Η τιμή στο πεδίο {key} πρέπει να είναι κείμενο.")
    for old_wallet in config.get("additional_allocation", {}).values():
        details = wallet_config[old_wallet]
        if isinstance(details, dict) and not details.get("can_pay_expenses", True):
            raise ValueError(f"Ο λογαριασμός {old_wallet} χρησιμοποιείται για πρόσθετες "
                             "κατανομές και χρειάζεται can_pay_expenses=true.")

    expense_columns = _columns(conn, "expenses")
    extra_column = ("voucher_amount" if "voucher_amount" in expense_columns else
                    "additional_amount" if "additional_amount" in expense_columns else None)
    if extra_column:
        missing_allocation = ("e.additional_wallet_id IS NULL"
                              if "additional_wallet_id" in expense_columns else "1=1")
        unallocated = {row[0] for row in conn.execute(
            f'SELECT DISTINCT s.name FROM expenses e '
            f'JOIN subcategories s ON s.id=e.subcategory_id '
            f'WHERE COALESCE(e."{extra_column}",0)<>0 AND {missing_allocation}')}
        missing_allocations = unallocated - set(config.get("additional_allocation", {}))
        if missing_allocations:
            raise ValueError("Το config πρέπει να ορίζει additional_allocation για κάθε "
                             "υποκατηγορία με πρόσθετο ποσό χωρίς λογαριασμό: "
                             + ", ".join(sorted(missing_allocations)))
    return values


def _create_current_tables(conn: sqlite3.Connection) -> None:
    conn.execute("""CREATE TABLE IF NOT EXISTS wallets (
        id TEXT PRIMARY KEY, name TEXT NOT NULL UNIQUE,
        can_receive_income INTEGER NOT NULL DEFAULT 1 CHECK(can_receive_income IN (0,1)),
        can_pay_expenses INTEGER NOT NULL DEFAULT 1 CHECK(can_pay_expenses IN (0,1)),
        can_repay_debt INTEGER NOT NULL DEFAULT 0 CHECK(can_repay_debt IN (0,1)),
        tracks_balance INTEGER NOT NULL DEFAULT 1 CHECK(tracks_balance IN (0,1)),
        expense_reduces_balance INTEGER NOT NULL DEFAULT 1 CHECK(expense_reduces_balance IN (0,1)),
        included_in_net INTEGER NOT NULL DEFAULT 1 CHECK(included_in_net IN (0,1)),
        role TEXT NOT NULL DEFAULT 'balance')""")
    conn.execute("CREATE UNIQUE INDEX IF NOT EXISTS idx_wallet_single_debt_source "
                 "ON wallets(role) WHERE role='debt_source'")
    conn.execute("""CREATE TABLE IF NOT EXISTS app_settings (
        key TEXT PRIMARY KEY, value TEXT NOT NULL)""")
    conn.execute("""CREATE TABLE IF NOT EXISTS debt_repayments (
        id INTEGER PRIMARY KEY AUTOINCREMENT, date TEXT NOT NULL,
        amount INTEGER NOT NULL CHECK(amount > 0), money_type TEXT NOT NULL, comment TEXT)""")
    conn.execute("""CREATE TABLE IF NOT EXISTS _local_profile_migration (
        key TEXT PRIMARY KEY, completed_at TEXT NOT NULL)""")


def _rebuild_transaction_table(conn: sqlite3.Connection, table: str,
                               columns: list[str], ddl: str) -> None:
    old_columns = _columns(conn, table)
    if table == "expenses" and {"voucher_amount", "additional_amount"} <= old_columns:
        if conn.execute("SELECT 1 FROM expenses WHERE additional_amount<>0 LIMIT 1").fetchone():
            raise ValueError("Η βάση περιέχει ήδη νέες πρόσθετες κατανομές μαζί με παλιό πεδίο. "
                             "Η μεταφορά σταμάτησε χωρίς αλλαγές για να μη χαθεί ποσό.")
    required = EXPECTED_COLUMNS.get(table, {"id", "date", "amount", "money_type"})
    extra = old_columns - required - {"voucher_amount", "additional_amount",
                                      "additional_wallet_id"}
    missing = required - old_columns
    if extra or missing:
        raise ValueError(f"{table}: columns not safely handled; missing={sorted(missing)}, "
                         f"extra={sorted(extra)}. No changes were committed.")
    temporary = f"{table}__profile_migration_old"
    sequence = (conn.execute("SELECT seq FROM sqlite_sequence WHERE name=?",
                              (table,)).fetchone()
                if "sqlite_sequence" in _tables(conn) else None)
    old_sequence = sequence[0] if sequence else 0
    conn.execute(f'DROP TABLE IF EXISTS "{temporary}"')
    conn.execute(f'ALTER TABLE "{table}" RENAME TO "{temporary}"')
    conn.execute(ddl)
    select = []
    for column in columns:
        if column == "additional_amount":
            source = ("COALESCE(voucher_amount,0)" if "voucher_amount" in old_columns else
                      "COALESCE(additional_amount,0)" if "additional_amount" in old_columns else "0")
            select.append(source)
        elif column == "additional_wallet_id":
            select.append('"additional_wallet_id"' if column in old_columns else "NULL")
        else:
            select.append(f'"{column}"')
    conn.execute(f'INSERT INTO "{table}" ({",".join(columns)}) '
                 f'SELECT {",".join(select)} FROM "{temporary}"')
    old_count = conn.execute(f'SELECT COUNT(*) FROM "{temporary}"').fetchone()[0]
    new_count = conn.execute(f'SELECT COUNT(*) FROM "{table}"').fetchone()[0]
    if old_count != new_count:
        raise sqlite3.DatabaseError(f"{table}: row count changed during migration")
    conn.execute(f'DROP TABLE "{temporary}"')
    if old_sequence:
        current_sequence = conn.execute(
            "SELECT seq FROM sqlite_sequence WHERE name=?", (table,)).fetchone()
        seq = max(old_sequence, current_sequence[0] if current_sequence else 0)
        conn.execute("DELETE FROM sqlite_sequence WHERE name=?", (table,))
        conn.execute("INSERT INTO sqlite_sequence(name,seq) VALUES (?,?)", (table, seq))


def _ddl(table: str) -> str:
    if table == "income":
        return """CREATE TABLE income (
            id INTEGER PRIMARY KEY AUTOINCREMENT, date TEXT NOT NULL,
            source_id INTEGER NOT NULL REFERENCES sources(id),
            amount INTEGER NOT NULL CHECK(amount > 0), money_type TEXT NOT NULL)"""
    if table == "expenses":
        return """CREATE TABLE expenses (
            id INTEGER PRIMARY KEY AUTOINCREMENT, date TEXT NOT NULL,
            category_id INTEGER NOT NULL REFERENCES categories(id),
            subcategory_id INTEGER NOT NULL REFERENCES subcategories(id),
            payment_method TEXT NOT NULL, quantity INTEGER, unit_price INTEGER,
            amount INTEGER NOT NULL DEFAULT 0 CHECK(amount >= 0),
            additional_amount INTEGER NOT NULL DEFAULT 0 CHECK(additional_amount >= 0),
            additional_wallet_id TEXT, comment TEXT)"""
    return """CREATE TABLE debt_repayments (
        id INTEGER PRIMARY KEY AUTOINCREMENT, date TEXT NOT NULL,
        amount INTEGER NOT NULL CHECK(amount > 0), money_type TEXT NOT NULL, comment TEXT)"""


def _profile_map(conn: sqlite3.Connection, config: dict) -> dict[str, str]:
    _validate_config(conn, config)
    wallet_config = config.get("wallets", {})
    role_source = config.get("debt_source")
    result = {}
    for old_code, details in wallet_config.items():
        if isinstance(details, str):
            details = {"name": details}
        name = str(details.get("name", old_code)).strip()
        if not name:
            raise ValueError(f"Κενό όνομα για λογαριασμό {old_code}")
        wallet_id = uuid4().hex
        role = "debt_source" if old_code == role_source else "balance"
        conn.execute(
            "INSERT INTO wallets(id,name,can_receive_income,can_pay_expenses,can_repay_debt,"
            "tracks_balance,expense_reduces_balance,included_in_net,role) VALUES (?,?,?,?,?,?,?,?,?)",
            (wallet_id, name,
             int(details.get("can_receive_income", True)),
             int(details.get("can_pay_expenses", True)),
             int(details.get("can_repay_debt", False)),
             int(details.get("tracks_balance", True)),
             int(details.get("expense_reduces_balance", True)),
             int(details.get("included_in_net", True)), role))
        result[old_code] = wallet_id
    return result


def migrate(path: Path, config_path: Path, apply: bool) -> Path | None:
    """Validate and optionally migrate a legacy hardcoded-wallet database using `config_path`.

    When `apply=False`, prints a dry-run summary without modifying `path`. When `apply=True`,
    creates an integrity-checked `.pre-profile-*.db` backup first, rebuilds legacy tables inside
    an immediate transaction, verifies row counts, cent totals, and full row snapshots, and stamps
    `_local_profile_migration`.
    """
    if not path.is_file():
        raise ValueError(f"Δεν βρέθηκε βάση δεδομένων: {path}")
    if not config_path.is_file():
        raise ValueError(f"Δεν βρέθηκε αρχείο ρυθμίσεων μεταφοράς: {config_path}")
    config = json.loads(config_path.read_text(encoding="utf-8"))
    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys=OFF")
    tables = _tables(conn)
    if not {"sources", "categories", "subcategories", "income", "expenses"} <= tables:
        conn.close()
        raise ValueError("Το αρχείο δεν έχει αναγνωρίσιμο σχήμα Finance Tracker.")
    before = _summary(conn)
    before_snapshot = _transaction_snapshot(conn)
    if "_local_profile_migration" in tables and conn.execute(
            "SELECT 1 FROM _local_profile_migration WHERE key='profile-v1'").fetchone():
        conn.close()
        print("Η μεταφορά έχει ήδη ολοκληρωθεί. Δεν έγιναν αλλαγές.")
        return None

    try:
        _validate_config(conn, config)
    except Exception:
        conn.close()
        raise
    if not apply:
        print("ΠΡΟΣΟΜΟΙΩΣΗ — δεν έγινε καμία αλλαγή.")
        for old_code, details in config.get("wallets", {}).items():
            name = details if isinstance(details, str) else details.get("name", old_code)
            print(f"  {old_code} -> {str(name).strip()}")
        for table, (count, total) in before.items():
            print(f"  {table}: {count} γραμμές, σύνολο {total} λεπτά")
        print("Έλεγξε την αντιστοίχιση και μετά εκτέλεσε με --apply.")
        conn.close()
        return None

    backup = path.with_name(
        f"{path.stem}.pre-profile-{datetime.now():%Y%m%d-%H%M%S}-{uuid4().hex[:8]}.db")
    backup_conn = sqlite3.connect(backup)
    try:
        conn.backup(backup_conn)
        if backup_conn.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
            raise sqlite3.DatabaseError("Το backup δεν πέρασε τον έλεγχο integrity.")
    except Exception:
        backup_conn.close()
        backup.unlink(missing_ok=True)
        conn.close()
        raise
    backup_conn.close()
    try:
        conn.execute("BEGIN IMMEDIATE")
        if "mentos_repayments" in tables:
            current_count = (conn.execute("SELECT COUNT(*) FROM debt_repayments").fetchone()[0]
                             if "debt_repayments" in tables else 0)
            legacy_count = conn.execute("SELECT COUNT(*) FROM mentos_repayments").fetchone()[0]
            if current_count and legacy_count:
                raise ValueError("Υπάρχουν εγγραφές και στους δύο πίνακες αποπληρωμών. "
                                 "Η μεταφορά σταμάτησε χωρίς αλλαγές.")
            if not current_count:
                if "debt_repayments" in tables:
                    conn.execute("DROP TABLE debt_repayments")
                conn.execute("ALTER TABLE mentos_repayments RENAME TO debt_repayments")
            tables = _tables(conn)
        _create_current_tables(conn)
        for table in ("income", "expenses", "debt_repayments"):
            if table in tables:
                _rebuild_transaction_table(conn, table, CURRENT_COLUMNS[table], _ddl(table))
        if conn.execute("SELECT COUNT(*) FROM wallets").fetchone()[0]:
            raise ValueError("Ο πίνακας λογαριασμών περιέχει ήδη δεδομένα. "
                             "Η μεταφορά σταμάτησε για να μη συγχωνεύσει προφίλ.")
        wallet_map = _profile_map(conn, config)
        for old_code, wallet_id in wallet_map.items():
            conn.execute("UPDATE income SET money_type=? WHERE money_type=?", (wallet_id, old_code))
            conn.execute("UPDATE expenses SET payment_method=? WHERE payment_method=?",
                         (wallet_id, old_code))
            conn.execute("UPDATE debt_repayments SET money_type=? WHERE money_type=?",
                         (wallet_id, old_code))
            if "additional_wallet_id" in _columns(conn, "expenses"):
                conn.execute("UPDATE expenses SET additional_wallet_id=? "
                             "WHERE additional_wallet_id=?", (wallet_id, old_code))
            if "additional_wallet_id" in _columns(conn, "subcategories"):
                conn.execute("UPDATE subcategories SET additional_wallet_id=? "
                             "WHERE additional_wallet_id=?", (wallet_id, old_code))

        for column, declaration in (
                ("additional_wallet_id", "TEXT"), ("group_name", "TEXT"),
                ("comment_hint", "TEXT")):
            if column not in _columns(conn, "subcategories"):
                conn.execute(f"ALTER TABLE subcategories ADD COLUMN {column} {declaration}")
        allocation = config.get("additional_allocation", {})
        for subcategory_name, old_wallet in allocation.items():
            if old_wallet not in wallet_map:
                raise ValueError(f"Άγνωστος λογαριασμός πρόσθετης κατανομής: {old_wallet}")
            conn.execute("UPDATE subcategories SET additional_wallet_id=? "
                         "WHERE name=? AND additional_wallet_id IS NULL",
                         (wallet_map[old_wallet], subcategory_name))
            conn.execute("UPDATE expenses SET additional_wallet_id=? "
                         "WHERE subcategory_id IN (SELECT id FROM subcategories WHERE name=?) "
                         "AND additional_amount<>0 AND additional_wallet_id IS NULL",
                         (wallet_map[old_wallet], subcategory_name))
        for subcategory_name, group_name in config.get("groups", {}).items():
            conn.execute("UPDATE subcategories SET group_name=? "
                         "WHERE name=? AND group_name IS NULL",
                         (group_name, subcategory_name))
        for subcategory_name, hint in config.get("comment_hints", {}).items():
            conn.execute("UPDATE subcategories SET comment_hint=? "
                         "WHERE name=? AND comment_hint IS NULL",
                         (hint, subcategory_name))
        for key, value in {
            "theme": "dark", "initial_tab": "dashboard", "auto_backup": "true",
            "backup_retention": "7", "warn_negative_balance": "true",
        }.items():
            conn.execute("INSERT OR IGNORE INTO app_settings(key,value) VALUES (?,?)",
                         (key, value))
        after = _summary(conn)
        if before != after:
            raise sqlite3.DatabaseError(f"Row counts or totals changed: before={before}, after={after}")
        if _expected_migrated_snapshot(before_snapshot, wallet_map, config) != \
                _transaction_snapshot(conn):
            raise sqlite3.DatabaseError("Transaction IDs, links, dates, amounts, or comments changed.")
        _validate_wallet_references(conn)
        integrity = conn.execute("PRAGMA integrity_check").fetchone()[0]
        if integrity != "ok":
            raise sqlite3.DatabaseError(f"SQLite integrity check failed: {integrity}")
        if conn.execute("PRAGMA foreign_key_check").fetchall():
            raise sqlite3.IntegrityError("Η μεταφορά δημιούργησε ασυνεπείς συνδέσεις.")
        conn.execute("INSERT INTO _local_profile_migration(key,completed_at) VALUES (?,?)",
                     ("profile-v1", datetime.now().isoformat(timespec="seconds")))
        conn.commit()
    except Exception:
        conn.rollback()
        conn.close()
        raise
    conn.close()
    return backup


def main() -> int:
    parser = argparse.ArgumentParser(description="Μεταφορά τοπικού προφίλ Finance Tracker")
    parser.add_argument("--db", required=True, type=Path, help="Ρητή διαδρομή της βάσης SQLite")
    parser.add_argument("--config", required=True, type=Path, help="JSON αντιστοίχισης λογαριασμών")
    parser.add_argument("--apply", action="store_true", help="Εφαρμογή αλλαγών (χωρίς αυτό γίνεται dry-run)")
    args = parser.parse_args()
    try:
        backup = migrate(args.db, args.config, args.apply)
    except (OSError, sqlite3.Error, ValueError, json.JSONDecodeError) as error:
        print(f"Σφάλμα: {error}", file=sys.stderr)
        return 1
    if backup:
        print(f"Η μεταφορά ολοκληρώθηκε. Αντίγραφο ασφαλείας: {backup}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
