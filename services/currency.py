"""Display-only currency configuration, formatting, and symbol-stripping helpers.

Kept strictly Tk-free so models, controllers, exporters, and tests can import it
without initializing a GUI toolkit. The active currency mirrors `services.i18n`
via module-level state updated at startup, after preference saves, and after
backup restores.

Number formatting stays Greek/European-style across all currencies (dot for
thousands, comma for decimals, e.g. `1.234,56`). Only the symbol, prefix/suffix
placement, and Excel number format vary by currency:
  - EUR: `1.234,56 €`, `-5,00 €`, `+12,00 €`
  - USD: `$1.234,56`, `-$5,00`, `+$12,00`
  - GBP: `£1.234,56`, `-£5,00`, `+£12,00`
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Optional

from services.i18n import t


@dataclass(frozen=True)
class CurrencySpec:
    """Immutable formatting specification for a supported display currency."""

    code: str
    symbol: str
    position: str          # "suffix" (with leading space) or "prefix" (attached)
    excel_format: str      # openpyxl number_format string
    label_key: str         # i18n catalog key for Settings dropdown


DEFAULT_CURRENCY = "EUR"

CURRENCY_SPECS: dict[str, CurrencySpec] = {
    "EUR": CurrencySpec("EUR", "€", "suffix", '#,##0.00 "€"', "currency.EUR"),
    "USD": CurrencySpec("USD", "$", "prefix", '"$"#,##0.00', "currency.USD"),
    "GBP": CurrencySpec("GBP", "£", "prefix", '"£"#,##0.00', "currency.GBP"),
}

CURRENCIES: tuple[str, ...] = tuple(CURRENCY_SPECS.keys())

_active_currency: str = DEFAULT_CURRENCY


def get_currency() -> str:
    """Return the active currency code (`'EUR'`, `'USD'`, or `'GBP'`)."""
    return _active_currency


def set_currency(code: Optional[str]) -> str:
    """Set the active currency code, falling back safely to `DEFAULT_CURRENCY` if invalid."""
    global _active_currency
    normalized = str(code or "").strip().upper()
    _active_currency = normalized if normalized in CURRENCY_SPECS else DEFAULT_CURRENCY
    return _active_currency


def get_spec(code: Optional[str] = None) -> CurrencySpec:
    """Return the `CurrencySpec` for `code` (or the active currency when omitted)."""
    resolved = str(code).strip().upper() if code is not None else _active_currency
    return CURRENCY_SPECS.get(resolved, CURRENCY_SPECS[DEFAULT_CURRENCY])


def get_symbol(code: Optional[str] = None) -> str:
    """Return the display symbol (`'€'`, `'$'`, or `'£'`) for `code` or active currency."""
    return get_spec(code).symbol


def get_position(code: Optional[str] = None) -> str:
    """Return `'prefix'` or `'suffix'` for `code` or active currency."""
    return get_spec(code).position


def get_excel_format(code: Optional[str] = None) -> str:
    """Return the openpyxl `number_format` string for `code` or active currency."""
    return get_spec(code).excel_format


def all_symbols() -> tuple[str, ...]:
    """Return all supported currency symbols for input sanitization."""
    return tuple(spec.symbol for spec in CURRENCY_SPECS.values())


def strip_currency_symbols(text: str) -> str:
    """Remove any known currency symbol (`€`, `$`, `£`) from a user or CSV string."""
    result = text
    for sym in all_symbols():
        if sym in result:
            result = result.replace(sym, "")
    return result


def currency_labels() -> dict[str, str]:
    """Return currency code -> localized display label mapping for Settings UI."""
    return {code: t(spec.label_key) for code, spec in CURRENCY_SPECS.items()}


def format_money(
    value: float,
    *,
    decimals: int = 2,
    signed: bool = False,
    code: Optional[str] = None,
) -> str:
    """Format a numeric monetary amount using Greek-style separators and active currency symbol.

    Signs always precede the entire figure (`-5,00 €`, `-$5,00`, `+$12,00`).
    """
    spec = get_spec(code)
    number = f"{abs(value):,.{decimals}f}".replace(",", "X").replace(".", ",").replace("X", ".")
    if value < 0:
        sign = "-"
    elif signed:
        sign = "+"
    else:
        sign = ""
    if spec.position == "prefix":
        return f"{sign}{spec.symbol}{number}"
    return f"{sign}{number} {spec.symbol}"
