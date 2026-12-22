"""Excel (.xlsx) export of unified transaction history, transfers, and wallet balances.

`openpyxl` is imported lazily inside `export_history` to keep startup lightweight.
"""
from __future__ import annotations

from pathlib import Path

from services.currency import get_excel_format
from services.i18n import t

TYPE_INCOME = "income"
TYPE_EXPENSE = "expense"
TYPE_REPAYMENT = "repayment"

_EXPORT_LABEL_KEYS = {
    "sheet_history": "export.sheet_history",
    "sheet_transfers": "export.sheet_transfers",
    "sheet_wallets": "export.sheet_wallets",
    "col_date": "export.col_date",
    "col_category": "export.col_category",
    "col_subcategory": "export.col_subcategory",
    "col_income": "export.col_income",
    "col_expense": "export.col_expense",
    "col_wallet": "export.col_wallet",
    "col_comment": "export.col_comment",
    "income_category": "export.income_category",
    "repayment_category": "export.repayment_category",
    "transfer_from": "export.transfer_from",
    "transfer_to": "export.transfer_to",
    "transfer_amount": "export.transfer_amount",
    "transfer_comment": "export.transfer_comment",
    "wallet_name": "export.wallet_name",
    "wallet_opening": "export.wallet_opening",
    "wallet_balance": "export.wallet_balance",
}


def export_labels() -> dict[str, str]:
    """Return all export labels translated in the currently active language."""
    return {name: t(i18n_key) for name, i18n_key in _EXPORT_LABEL_KEYS.items()}


def export_columns(labels: dict[str, str] | None = None) -> list[str]:
    """Return ordered column headers for the main transaction history worksheet."""
    lbl = labels if labels is not None else export_labels()
    return [
        lbl["col_date"],
        lbl["col_category"],
        lbl["col_subcategory"],
        lbl["col_income"],
        lbl["col_expense"],
        lbl["col_wallet"],
        lbl["col_comment"],
    ]


# Backwards-compatible defaults (evaluated via t() for callers importing module constants)
SHEET = t("export.sheet_history")
INCOME_CATEGORY = t("export.income_category")
REPAYMENT_CATEGORY = t("export.repayment_category")
COLUMNS = export_columns()
COLUMN_WIDTHS = {"A": 13, "B": 28, "C": 26, "D": 12, "E": 12, "F": 20, "G": 40}
MONEY_FORMAT = get_excel_format("EUR")


def _clean_cell(value: str | None) -> str | None:
    if value in (None, "", "-"):
        return None
    return value


def _to_export_values(r: dict, labels: dict[str, str]) -> list:
    """Convert a `Database.get_full_history()` row into ordered cell values for the history sheet."""
    row_type = r["type"]
    is_income = row_type == TYPE_INCOME
    is_repayment = row_type == TYPE_REPAYMENT
    amount = round(r["amount"], 2)
    if is_income:
        category = _clean_cell(r.get("category")) or labels["income_category"]
    elif is_repayment:
        category = labels["repayment_category"]
    else:
        category = _clean_cell(r.get("category"))
    subcategory = None if is_repayment else _clean_cell(r.get("subcategory"))
    return [
        r["date"],
        category,
        subcategory,
        amount if is_income else None,
        None if is_income else amount,
        r["wallet"],
        _clean_cell(r.get("comment")),
    ]


def export_history(rows: list[dict], path, transfers: list[dict] | None = None,
                   wallets: list[dict] | None = None) -> Path:
    """Write history (and optional transfers/wallets sheets) to `.xlsx` with frozen headers,
    configured column widths, and Euro number formatting; return the written file path."""
    from openpyxl import Workbook
    from openpyxl.styles import Font

    labels = export_labels()
    columns = export_columns(labels)
    money_format = get_excel_format()

    path = Path(path)
    if path.suffix.lower() != ".xlsx":
        path = path.with_suffix(".xlsx")

    workbook = Workbook()
    ws = workbook.active
    ws.title = labels["sheet_history"]
    ws.append(columns)
    for cell in ws[1]:
        cell.font = Font(bold=True)
    for row in rows:
        ws.append(_to_export_values(row, labels))

    ws.freeze_panes = "A2"
    for column, width in COLUMN_WIDTHS.items():
        ws.column_dimensions[column].width = width
    if ws.max_row > 1:
        for row in ws.iter_rows(min_row=2, max_row=ws.max_row, min_col=4, max_col=5):
            for cell in row:
                cell.number_format = money_format
    if transfers is not None:
        ws_t = workbook.create_sheet(labels["sheet_transfers"])
        ws_t.append([
            labels["col_date"], labels["transfer_from"], labels["transfer_to"],
            labels["transfer_amount"], labels["transfer_comment"],
        ])
        for r in transfers:
            ws_t.append([r.get("date"), r.get("from_wallet"), r.get("to_wallet"),
                         r.get("amount"), r.get("comment")])
        ws_t.freeze_panes = "A2"
        for cell in ws_t[1]:
            cell.font = Font(bold=True)
        for c in range(1, 6):
            ws_t.column_dimensions[chr(64+c)].width = [13, 20, 20, 12, 40][c-1]
        for row in ws_t.iter_rows(min_row=2, min_col=4, max_col=4):
            for cell in row:
                cell.number_format = money_format
    if wallets is not None:
        ws_w = workbook.create_sheet(labels["sheet_wallets"])
        ws_w.append([labels["wallet_name"], labels["wallet_opening"], labels["wallet_balance"]])
        for r in wallets:
            ws_w.append([r.get("name"), r.get("opening_balance"), r.get("balance")])
        ws_w.freeze_panes = "A2"
        for cell in ws_w[1]:
            cell.font = Font(bold=True)
        for col, width in {"A": 28, "B": 18, "C": 18}.items():
            ws_w.column_dimensions[col].width = width
        for row in ws_w.iter_rows(min_row=2, min_col=2, max_col=3):
            for cell in row:
                cell.number_format = money_format
    workbook.save(path)
    return path


def export_rows(rows: list[dict], path) -> Path:
    """Alias for `export_history` exporting only the main transaction history sheet."""
    return export_history(rows, path)
