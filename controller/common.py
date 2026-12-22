"""Shared controller primitives: `Result`, `@safe`, `ChangeNotifier`, input parsers, pagination, and Euro/date formatting."""
from __future__ import annotations

import logging
import sqlite3
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal, InvalidOperation
from functools import wraps
from typing import Any, Callable, Optional

from model.database import to_cents
from services.currency import format_money, strip_currency_symbols
from services.i18n import t

log = logging.getLogger("financetracker.controller")
logging.getLogger("financetracker").addHandler(logging.NullHandler())   # silence unconfigured logger in unit tests


@dataclass
class Result:
    """Standard controller outcome returned to views (`ok`, localized `message`, and optional payload)."""
    ok: bool
    message: str = ""
    data: Any = None
    confirm: bool = False        # True = action rolled back pending user confirmation (see needs_confirmation)
    kind: str = ""               # confirmation category: "surplus" or "negative"
    info: Any = None             # non-blocking post-save metadata (e.g. budget overspend notice)
    validation: bool = False     # True = user-input ValueError (shown inline in main forms, not a modal)

    @classmethod
    def success(cls, message: str = "", data: Any = None) -> "Result":
        return cls(True, message, data)

    @classmethod
    def fail(cls, message: str, *, validation: bool = False) -> "Result":
        return cls(False, message, validation=validation)

    @classmethod
    def needs_confirmation(cls, message: str, kind: str = "surplus") -> "Result":
        """Signal that no database write occurred and the view should ask `message`, then retry
        with `confirm_<kind>=True` if approved (`ok=False` so non-interactive callers treat it as failure)."""
        return cls(False, message, None, True, kind)


def safe(fn: Callable) -> Callable:
    """Convert expected validation, file-permission, and SQLite errors into `Result.fail` responses.

    `PermissionError` and `sqlite3.Error` are logged (`ValueError` represents normal user validation).
    Unexpected exceptions are intentionally allowed to propagate so real bugs surface immediately.
    """
    @wraps(fn)
    def wrapper(*args, **kwargs):
        try:
            return fn(*args, **kwargs)
        except ValueError as e:
            return Result.fail(str(e), validation=True)
        except PermissionError as e:
            log.warning("%s: %s", fn.__qualname__, e)
            return Result.fail(t("common.err_file_permission"))
        except sqlite3.Error as e:
            log.exception("Database error in %s", fn.__qualname__)
            return Result.fail(t("common.err_database", error=e))
    return wrapper


class ChangeNotifier:
    """Minimal synchronous pub/sub notifier alerting subscribed views after model mutations."""
    def __init__(self) -> None:
        self._listeners: list[Callable[[], None]] = []

    def subscribe(self, callback: Callable[[], None]) -> None:
        self._listeners.append(callback)

    def notify(self) -> None:
        for cb in list(self._listeners):
            cb()


# ---------- Input parsing (UI strings -> validated domain values) ----------
def parse_amount(text: str, *, allow_empty: bool = False) -> Decimal:
    """Parse `'7,50'`, `'7.50'`, or currency-prefixed strings into a non-negative finite `Decimal`."""
    text = strip_currency_symbols(text or "").replace(",", ".").strip()
    if not text:
        if allow_empty:
            return Decimal(0)
        raise ValueError(t("common.err_amount_empty"))
    try:
        value = Decimal(text)
    except InvalidOperation:
        raise ValueError(t("common.err_amount_invalid", text=text)) from None
    if not value.is_finite():                               # reject "nan" and "inf"
        raise ValueError(t("common.err_amount_invalid", text=text))
    if value < 0:
        raise ValueError(t("common.err_amount_negative"))
    return value


def parse_quantity(text: str) -> int:
    """Parse a strictly positive integer quantity."""
    text = (text or "").strip()
    if not text.isdigit() or int(text) <= 0:
        raise ValueError(t("common.err_quantity_positive_int"))
    return int(text)


def parse_date(text: str) -> str:
    """Parse `YYYY-MM-DD`, `DD/MM/YYYY`, or `DD-MM-YYYY` into an ISO `YYYY-MM-DD` date string."""
    text = (text or "").strip()
    for fmt in ("%Y-%m-%d", "%d/%m/%Y", "%d-%m-%Y"):
        try:
            return datetime.strptime(text, fmt).date().isoformat()
        except ValueError:
            continue
    raise ValueError(t("common.err_date_invalid"))


def parse_date_range(from_text: str, to_text: str) -> tuple[Optional[str], Optional[str]]:
    """Parse an optional inclusive date range into `(iso_or_none, iso_or_none)`, validating `from <= to`."""
    date_from = parse_date(from_text) if (from_text or "").strip() else None
    date_to = parse_date(to_text) if (to_text or "").strip() else None
    if date_from and date_to and date_from > date_to:
        raise ValueError(t("common.err_date_range"))
    return date_from, date_to


def parse_amount_range(from_text: str, to_text: str) -> tuple[Optional[int], Optional[int]]:
    """Parse an optional inclusive amount range into `(cents_or_none, cents_or_none)`, validating `from <= to`."""
    amount_from = to_cents(parse_amount(from_text)) if (from_text or "").strip() else None
    amount_to = to_cents(parse_amount(to_text)) if (to_text or "").strip() else None
    if amount_from is not None and amount_to is not None and amount_from > amount_to:
        raise ValueError(t("common.err_amount_range"))
    return amount_from, amount_to


def fetch_page(query: Callable[[int, int], tuple[list, int, int]], page: int, page_size: int
               ) -> tuple[list, int, int, int, int]:
    """Execute `query(limit, offset)` and clamp `page` into `[1, pages]` (e.g. after deleting the last row on a page)."""
    page = max(1, page)
    rows, count, total = query(page_size, (page - 1) * page_size)
    pages = max(1, -(-count // page_size))                  # integer ceiling division
    if page > pages:                                         # requested page no longer exists -> clamp to last page
        page = pages
        rows, count, total = query(page_size, (page - 1) * page_size)
    return rows, count, total, page, pages


# ---------- Display formatting ----------
def format_eur(value: float) -> str:
    """Format a monetary amount using the active currency (thin wrapper around `format_money`)."""
    return format_money(value)


def format_date_gr(iso: str) -> str:
    """Format an ISO `'2026-10-01'` date string as `'01/10/2026'`."""
    return datetime.strptime(iso, "%Y-%m-%d").strftime("%d/%m/%Y")


def surplus_question(exc) -> str:
    """Build the localized confirmation prompt for `SurplusConfirmationNeeded`."""
    return t("common.confirm_surplus", surplus=format_eur(exc.surplus_cents / 100))


def negative_question(exc, subject: str) -> str:
    """Build a combined localized confirmation prompt for `NegativeBalanceConfirmationNeeded`.

    `subject` is `'expense'`, `'income'`, or `'repayment'`.
    """
    lines = []
    for item in exc.items:
        label = item.label or item.key
        available, after = format_eur(item.available / 100), format_eur(item.after / 100)
        if subject == "expense":
            charged = format_eur((item.available - item.after) / 100)
            lines.append(t(
                "common.confirm_neg_expense_line",
                label=label, available=available, charged=charged, after=after,
            ))
        else:
            what = (t("common.confirm_neg_repayment_subject") if subject == "repayment"
                    else t("common.confirm_neg_income_subject"))
            lines.append(t(
                "common.confirm_neg_other_line",
                what=what, label=label, after=after, available=available,
            ))
    return "\n".join(lines) + f"\n{t('common.confirm_continue_suffix')}"
