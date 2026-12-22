"""Tk-free diagnostics report builder with home-directory masking and strict privacy filtering.

Only version metadata, non-personal preference codes (language, theme, currency), schema version,
file sizes, backup counts, masked paths, and per-table row counts are ever included. User-entered
names, amounts, and comments are never read or formatted.
"""
from __future__ import annotations

from pathlib import Path
from typing import Any, Mapping, Optional


def mask_home_path(path: str | Path | None, *, home: Optional[Path] = None) -> str:
    """Replace the user's home directory prefix in `path` with `'~'` (case-insensitive on Windows)."""
    if path is None:
        return ""
    raw = str(path).strip()
    if not raw:
        return ""
    home_dir = home if home is not None else Path.home()
    home_str = str(home_dir).rstrip("\\/")
    if not home_str:
        return raw

    # Compare using normalized forward slashes (case-insensitive to cover Windows drive casing)
    raw_norm = raw.replace("\\", "/")
    home_norm = home_str.replace("\\", "/")
    if raw_norm.lower() == home_norm.lower():
        return "~"
    prefix = home_norm + "/"
    if raw_norm.lower().startswith(prefix.lower()):
        sep = "\\" if "\\" in raw and "/" not in raw else "/"
        suffix = raw[len(home_str):].lstrip("\\/")
        return f"~{sep}{suffix}" if suffix else "~"
    return raw


def format_file_size(size_bytes: int | float | None) -> str:
    """Format a byte count as a human-readable string (`B`, `KB`, or `MB`)."""
    size = max(0, int(size_bytes or 0))
    if size < 1024:
        return f"{size} B"
    if size < 1024 * 1024:
        return f"{size / 1024:.1f} KB"
    return f"{size / (1024 * 1024):.2f} MB"


def build_diagnostics_report(info: Mapping[str, Any], *, home: Optional[Path] = None) -> str:
    """Render a privacy-safe plain-text diagnostics report from an `AppController.get_diagnostics_info()` dict."""
    app_name = str(info.get("app_name", "Finance Tracker"))
    app_version = str(info.get("app_version", "unknown"))
    python_version = str(info.get("python_version", "unknown"))
    os_platform = str(info.get("os_platform", "unknown"))
    ctk_version = str(info.get("ctk_version", "unknown"))
    language = str(info.get("language", "unknown"))
    theme_mode = str(info.get("theme", "unknown"))
    currency_code = str(info.get("currency", "unknown"))
    schema_version = info.get("schema_version", "unknown")
    db_size_bytes = int(info.get("db_size_bytes") or 0)
    backup_count = int(info.get("backup_count") or 0)

    data_dir = mask_home_path(info.get("data_dir", ""), home=home)
    backup_dir = mask_home_path(info.get("backup_dir", ""), home=home)
    log_dir = mask_home_path(info.get("log_dir", ""), home=home)

    lines = [
        f"{app_name} Diagnostics",
        "=" * 40,
        f"App version: {app_version}",
        f"Python version: {python_version}",
        f"OS: {os_platform}",
        f"CustomTkinter version: {ctk_version}",
        "",
        "Preferences",
        "-" * 40,
        f"Language: {language}",
        f"Theme: {theme_mode}",
        f"Currency: {currency_code}",
        "",
        "Database & Storage",
        "-" * 40,
        f"Schema version (PRAGMA user_version): {schema_version}",
        f"Database size: {format_file_size(db_size_bytes)} ({db_size_bytes} bytes)",
        f"Backups count: {backup_count}",
        f"Data folder: {data_dir}",
        f"Backup folder: {backup_dir}",
        f"Log folder: {log_dir}",
        "",
        "Table row counts",
        "-" * 40,
    ]

    table_counts = info.get("table_counts") or {}
    if isinstance(table_counts, Mapping):
        for table_name in sorted(table_counts):
            lines.append(f"  {table_name}: {int(table_counts[table_name])}")

    return "\n".join(lines)
