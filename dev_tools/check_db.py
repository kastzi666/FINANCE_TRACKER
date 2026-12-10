"""Developer CLI diagnostic and backup-restore utility for the Finance Tracker SQLite database.

Usage (run ONLY while the desktop application is closed):
  python ./dev_tools/check_db.py                   -> list `.db` files and per-table row counts (read-only)
  python ./dev_tools/check_db.py --schema          -> print stored `CREATE TABLE` DDL for income/expenses (read-only)
  python ./dev_tools/check_db.py --restore NAME.db -> restore `finance.db` from a backup (renames current DB safely)

Backups live under `<data_dir>/backups/` (or directly in `<data_dir>/` for older builds).
"""
import os
import sqlite3
import sys
from datetime import datetime
from pathlib import Path

TABLES = ["sources", "categories", "subcategories", "income", "expenses", "mentos_repayments"]


def data_dir() -> Path:
    """Return the platform user data directory (`%APPDATA%/FinanceTracker` or `~/.local/share/FinanceTracker`)."""
    if sys.platform.startswith("win"):
        base = Path(os.environ.get("APPDATA", Path.home() / "AppData" / "Roaming"))
    else:
        base = Path(os.environ.get("XDG_DATA_HOME", Path.home() / ".local" / "share"))
    return base / "FinanceTracker"


def counts(path: Path) -> dict:
    """Return row counts per known table by opening `path` in SQLite read-only URI mode."""
    out = {}
    try:
        con = sqlite3.connect(f"{path.resolve().as_uri()}?mode=ro", uri=True)
    except sqlite3.Error as e:
        return {"ΣΦΑΛΜΑ": str(e)}
    try:
        for t in TABLES:
            try:
                out[t] = con.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0]
            except sqlite3.Error:
                out[t] = "-"
    finally:
        con.close()
    return out


def report() -> None:
    d = data_dir()
    print(f"Φάκελος δεδομένων: {d}  (υπάρχει: {d.exists()})\n")
    files = sorted(d.rglob("*.db*")) if d.exists() else []
    if not files:
        print("Δεν βρέθηκε κανένα αρχείο .db σε αυτόν τον φάκελο.")
        return
    for f in files:
        st = f.stat()
        when = datetime.fromtimestamp(st.st_mtime).strftime("%d/%m/%Y %H:%M:%S")
        print(f"{f.relative_to(d)}\n   μέγεθος: {st.st_size:,} bytes · τελευταία αλλαγή: {when}")
        if f.suffix == ".db":
            print("   εγγραφές:", ", ".join(f"{k}={v}" for k, v in counts(f).items()))
        print()


def schema() -> None:
    """Print the stored `CREATE TABLE` statements for `income` and `expenses`."""
    path = data_dir() / "finance.db"
    con = sqlite3.connect(f"{path.resolve().as_uri()}?mode=ro", uri=True)
    try:
        for name, sql in con.execute("SELECT name, sql FROM sqlite_master WHERE type='table' "
                                     "AND name IN ('income','expenses')"):
            print(f"--- {name} ---\n{sql}\n")
    finally:
        con.close()


def restore(name: str) -> None:
    """Interactively restore `finance.db` from `name` after saving a timestamped copy of the current DB."""
    d = data_dir()
    src, cur = d / name, d / "finance.db"
    if not src.exists() and (d / "backups" / name).exists():      # also accept bare backup filenames
        src = d / "backups" / name
    if not src.exists():
        sys.exit(f"Δεν βρέθηκε το {src}")
    print("Θα γίνει επαναφορά από:", src.name)
    print("Εγγραφές backup:", counts(src))
    if input("Η εφαρμογή είναι ΚΛΕΙΣΤΗ; Γράψε YES για συνέχεια: ").strip() != "YES":
        sys.exit("Ακυρώθηκε.")
    if cur.exists():                                   # preserve existing DB by renaming before overwrite
        keep = d / f"finance.before-restore-{datetime.now():%Y%m%d-%H%M%S}.db"
        cur.rename(keep)
        print("Το τρέχον finance.db φυλάχθηκε ως", keep.name)
    s, t = sqlite3.connect(src), sqlite3.connect(cur)
    try:
        s.backup(t)
    finally:
        t.close()
        s.close()
    print("Έγινε επαναφορά. Εγγραφές τώρα:", counts(cur))


if __name__ == "__main__":
    if len(sys.argv) == 2 and sys.argv[1] == "--schema":
        schema()
    elif len(sys.argv) == 3 and sys.argv[1] == "--restore":
        restore(sys.argv[2])
    else:
        report()
