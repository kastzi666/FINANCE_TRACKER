"""CSV transaction import helpers: encoding/delimiter detection and date/euro-cent parsing."""
import csv
from datetime import datetime
from pathlib import Path
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP

from services.currency import strip_currency_symbols
from services.i18n import t


class NonPositiveImportAmountError(ValueError):
    """Raised when a parsed CSV amount is <= 0 (allowing optional 0 fields to distinguish from malformed text)."""


def detect_encoding(path) -> str:
    """Probe UTF-8 (with/without BOM) and Greek Windows-1253 (`cp1253`), falling back to UTF-8."""
    data = Path(path).read_bytes()
    for encoding in ("utf-8-sig", "utf-8", "cp1253"):
        try:
            data.decode(encoding)
            return encoding
        except UnicodeDecodeError:
            pass
    return "utf-8"


def detect_delimiter(text: str) -> str:
    """Pick the most frequent delimiter (`;`, `,`, or tab) within the first 4 KB of CSV text."""
    sample = text[:4096]
    counts = {d: sample.count(d) for d in (";", ",", "\t")}
    return max(counts, key=counts.get)


def parse_import_date(value: str):
    """Parse common European/ISO date formats into an ISO `YYYY-MM-DD` string."""
    value = (value or "").strip()
    for fmt in ("%d/%m/%Y", "%d/%m/%y", "%Y-%m-%d", "%d.%m.%Y"):
        try:
            return datetime.strptime(value, fmt).date().isoformat()
        except ValueError:
            pass
    raise ValueError(t("common.err_date_invalid"))


def parse_import_amount(value) -> int:
    """Parse a localized currency string into positive integer cents using `Decimal` half-up rounding."""
    text = strip_currency_symbols(str(value or "").strip()).replace(" ", "")
    if not text:
        raise ValueError(t("csv.err_empty_amount"))
    # Remove thousands separators; accept comma or dot as decimal separator.
    if "," in text and "." in text:
        if text.rfind(",") > text.rfind("."):
            text = text.replace(".", "").replace(",", ".")
        else:
            text = text.replace(",", "")
    elif "," in text:
        text = text.replace(".", "").replace(",", ".")
    else:
        text = text.replace(",", "")
    try:
        cents = (Decimal(text) * 100).quantize(Decimal("1"), rounding=ROUND_HALF_UP)
    except InvalidOperation:
        raise ValueError(t("db.err_invalid_amount")) from None
    if cents <= 0:
        raise NonPositiveImportAmountError(t("csv.err_amount_positive"))
    return int(cents)


def read_csv(path) -> tuple[list[str], list[list[str]]]:
    """Read a CSV file with auto-detected encoding and delimiter; return `(headers, data_rows)`."""
    encoding = detect_encoding(path)
    raw = Path(path).read_text(encoding=encoding)
    delimiter = detect_delimiter(raw)
    reader = csv.reader(raw.splitlines(), delimiter=delimiter)
    rows = list(reader)
    if not rows:
        return [], []
    return [str(x).strip() for x in rows[0]], rows[1:]
