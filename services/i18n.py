"""Lightweight Tk-free internationalization service (Greek 'el' / English 'en').

- Module runtime default is 'el' so tests that do not configure language keep seeing Greek.
- DEFAULT_LANGUAGE ('en') is the default written to brand-new database installations.
- Fallback chain: active language -> 'el' -> key itself. Formatting errors never crash the UI.
"""
from __future__ import annotations

import logging
import sqlite3
from pathlib import Path
from typing import Any

from services.locale import CATALOG

logger = logging.getLogger("financetracker.i18n")

LANGUAGES: tuple[str, str] = ("el", "en")
DEFAULT_LANGUAGE: str = "en"
LANGUAGE_NATIVE_NAMES: dict[str, str] = {
    "el": "Ελληνικά",
    "en": "English",
}

_LANG_INDEX = {"el": 0, "en": 1}
_current_language: str = "el"


def get_language() -> str:
    """Return the active UI language code ('el' or 'en')."""
    return _current_language


def set_language(lang: str | None) -> str:
    """Set the active UI language; unknown values fall back to DEFAULT_LANGUAGE ('en') with a warning."""
    global _current_language
    if lang in _LANG_INDEX:
        _current_language = lang
    else:
        logger.warning("Unknown language %r; falling back to %r", lang, DEFAULT_LANGUAGE)
        _current_language = DEFAULT_LANGUAGE
    return _current_language


def t(key: str, **kwargs: Any) -> str:
    """Translate `key` in the active language with safe fallback and formatting."""
    pair = CATALOG.get(key)
    if pair is None:
        text = key
    else:
        idx = _LANG_INDEX.get(_current_language, 0)
        text = pair[idx] if idx < len(pair) and pair[idx] else pair[0]
        if not text:
            text = key
    if kwargs:
        try:
            return text.format(**kwargs)
        except Exception:
            logger.warning("i18n format error for key %r with args %r", key, kwargs, exc_info=True)
            return text
    return text


def tn(key: str, n: int, **kwargs: Any) -> str:
    """Simple plural helper: looks up `<key>.one` when n == 1 else `<key>.other` (falls back to `key`)."""
    variant = f"{key}.one" if n == 1 else f"{key}.other"
    chosen = variant if variant in CATALOG else key
    params = {"count": n, "n": n, **kwargs}
    return t(chosen, **params)


def peek_language(db_path: Path | str | None) -> str:
    """Read `language` from an existing SQLite DB in read-only mode without creating or modifying it.

    Returns:
      - stored language if valid ('el' or 'en')
      - 'el' if DB exists with `app_settings` rows but lacks `language` (legacy Greek installation)
      - DEFAULT_LANGUAGE ('en') if DB does not exist yet or cannot be read.
    """
    if not db_path:
        return DEFAULT_LANGUAGE
    path = Path(db_path)
    if not path.is_file():
        return DEFAULT_LANGUAGE
    try:
        con = sqlite3.connect(f"{path.resolve().as_uri()}?mode=ro", uri=True)
    except sqlite3.Error:
        return DEFAULT_LANGUAGE
    try:
        row = con.execute(
            "SELECT value FROM app_settings WHERE key='language'"
        ).fetchone()
        if row and row[0] in _LANG_INDEX:
            return row[0]
        has_any = con.execute("SELECT 1 FROM app_settings LIMIT 1").fetchone()
        return "el" if has_any else DEFAULT_LANGUAGE
    except sqlite3.Error:
        return DEFAULT_LANGUAGE
    finally:
        con.close()


def peek_theme(db_path: Path | str | None, default: str = "dark") -> str:
    """Read `theme` ('dark' or 'light') from an existing SQLite DB in read-only mode without creating it."""
    if not db_path:
        return default
    path = Path(db_path)
    if not path.is_file():
        return default
    try:
        con = sqlite3.connect(f"{path.resolve().as_uri()}?mode=ro", uri=True)
    except sqlite3.Error:
        return default
    try:
        row = con.execute(
            "SELECT value FROM app_settings WHERE key='theme'"
        ).fetchone()
        return row[0] if row and row[0] in ("dark", "light") else default
    except sqlite3.Error:
        return default
    finally:
        con.close()
