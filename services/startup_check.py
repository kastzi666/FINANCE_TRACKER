"""Tk-free startup database integrity check and recovery helpers.

Inspects `finance.db` read-only before `AppController` or CustomTkinter starts so a
corrupted database can be safely quarantined (never deleted) and restored from a
verified backup or replaced with a clean database.
"""
from __future__ import annotations

import logging
import sqlite3
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Optional

from model.database import Database, SQLITE_TIMEOUT

log = logging.getLogger("financetracker.startup_check")

STATUS_MISSING = "missing"
STATUS_OK = "ok"
STATUS_CORRUPT = "corrupt"
STATUS_UNREADABLE = "unreadable"

# Error message fragments emitted by SQLite when the file itself is malformed/corrupt.
_CORRUPT_MARKERS = (
    "file is not a database",
    "not a database",
    "database disk image is malformed",
    "malformed",
    "corrupt",
    "file is encrypted",
)


@dataclass(frozen=True)
class CheckResult:
    """Outcome of `check_database_file`."""
    status: str
    detail: str = ""


def _looks_corrupt(message: str) -> bool:
    """Return True if a SQLite error message indicates file corruption rather than lock/I/O."""
    low = (message or "").lower()
    return any(marker in low for marker in _CORRUPT_MARKERS)


def check_database_file(path: Path | str) -> CheckResult:
    """Inspect a SQLite database file read-only via `PRAGMA quick_check`.

    Returns a `CheckResult` whose `status` is one of:
      - `missing`: file does not exist (normal first run).
      - `ok`: file opened read-only and `PRAGMA quick_check` returned `'ok'`.
      - `corrupt`: file is malformed / not a SQLite database / failed `quick_check`.
      - `unreadable`: file is locked, permission-denied, or otherwise unreadable
        (should follow the fatal-error path, not corruption recovery).
    """
    db_path = Path(path)
    if not db_path.exists():
        return CheckResult(STATUS_MISSING)
    if not db_path.is_file():
        return CheckResult(STATUS_UNREADABLE, f"Not a regular file: {db_path}")

    uri = f"{db_path.resolve().as_uri()}?mode=ro"
    conn: Optional[sqlite3.Connection] = None
    try:
        # Use a short timeout so a locked file fails fast as 'unreadable' rather than stalling boot.
        conn = sqlite3.connect(uri, uri=True, timeout=1.0)
        rows = conn.execute("PRAGMA quick_check").fetchall()
    except sqlite3.OperationalError as exc:
        msg = str(exc)
        if _looks_corrupt(msg):
            return CheckResult(STATUS_CORRUPT, msg)
        return CheckResult(STATUS_UNREADABLE, msg)
    except sqlite3.DatabaseError as exc:
        msg = str(exc)
        if _looks_corrupt(msg):
            return CheckResult(STATUS_CORRUPT, msg)
        return CheckResult(STATUS_UNREADABLE, msg)
    except OSError as exc:
        return CheckResult(STATUS_UNREADABLE, str(exc))
    finally:
        if conn is not None:
            try:
                conn.close()
            except sqlite3.Error:
                pass

    if len(rows) == 1 and str(rows[0][0]).lower() == "ok":
        return CheckResult(STATUS_OK)
    detail = "; ".join(str(r[0]) for r in rows[:3]) if rows else "quick_check returned no rows"
    return CheckResult(STATUS_CORRUPT, detail)


def list_backup_candidates(data_dir: Path | str, db_stem: str = "finance") -> list[dict]:
    """Scan `<data_dir>/backups` newest-first and flag each `.db` file as valid or invalid.

    Uses `Database._validate_backup` so recovery candidates obey the exact same integrity
    and required-table checks as in-app restore.
    """
    folder = Path(data_dir) / "backups"
    if not folder.is_dir():
        return []
    candidates: list[dict] = []
    for path in folder.glob("*.db"):
        if not path.is_file() or path.name.endswith(".tmp"):
            continue
        try:
            st = path.stat()
        except OSError:
            continue
        valid = True
        error = ""
        try:
            Database._validate_backup(path)
        except ValueError as exc:
            valid = False
            error = str(exc)
        candidates.append({
            "path": path,
            "name": path.name,
            "modified": datetime.fromtimestamp(st.st_mtime),
            "size": st.st_size,
            "valid": valid,
            "error": error,
            "matches_stem": path.name.startswith(f"{db_stem}."),
        })
    candidates.sort(key=lambda item: item["modified"], reverse=True)
    return candidates


def quarantine_database(path: Path | str) -> Path:
    """Rename a corrupt database to `<stem>.corrupt-YYYYmmdd-HHMMSS.db` without deleting it.

    Also moves `-wal` and `-shm` sidecar files if present so SQLite does not replay stale
    journal state onto a freshly restored database.
    """
    db_path = Path(path)
    if not db_path.exists():
        raise FileNotFoundError(f"Database file not found for quarantine: {db_path}")

    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    base_name = f"{db_path.stem}.corrupt-{stamp}"
    target = db_path.with_name(f"{base_name}{db_path.suffix}")
    counter = 1
    while target.exists():
        target = db_path.with_name(f"{base_name}-{counter}{db_path.suffix}")
        counter += 1

    db_path.rename(target)
    for sidecar in ("-wal", "-shm"):
        src_sidecar = Path(str(db_path) + sidecar)
        if src_sidecar.exists():
            dst_sidecar = Path(str(target) + sidecar)
            try:
                src_sidecar.rename(dst_sidecar)
            except OSError:
                log.warning("Could not move sidecar %s during quarantine", src_sidecar, exc_info=True)
    log.warning("Quarantined corrupt database %s -> %s", db_path, target)
    return target


def restore_from_backup(
    data_dir: Path | str,
    backup_path: Path | str,
    db_name: str = "finance.db",
) -> tuple[Optional[Path], Path]:
    """Quarantine the current database (if present) and restore `backup_path` via SQLite backup API.

    Validates `backup_path` before touching the existing database so a bad backup selection
    never quarantines or alters `finance.db`. Returns `(quarantined_path, restored_db_path)`.
    """
    src_path = Path(backup_path)
    if not src_path.is_file():
        raise ValueError(f"Backup file not found: {src_path}")
    Database._validate_backup(src_path)

    target_dir = Path(data_dir)
    target_dir.mkdir(parents=True, exist_ok=True)
    db_path = target_dir / db_name

    # Write into a staging file first so the backup copy is complete before touching db_path.
    temp_path = db_path.with_name(db_path.name + ".recover.tmp")
    temp_path.unlink(missing_ok=True)
    src = sqlite3.connect(f"{src_path.resolve().as_uri()}?mode=ro", uri=True, timeout=SQLITE_TIMEOUT)
    dst = sqlite3.connect(temp_path, timeout=SQLITE_TIMEOUT)
    try:
        src.backup(dst)
    except BaseException:
        dst.close()
        src.close()
        temp_path.unlink(missing_ok=True)
        raise
    dst.close()
    src.close()

    quarantined: Optional[Path] = None
    if db_path.exists():
        quarantined = quarantine_database(db_path)

    temp_path.replace(db_path)
    log.info("Restored database %s from backup %s", db_path, src_path)
    return quarantined, db_path
