"""Excel export strings (Greek, English)."""
from __future__ import annotations

STRINGS: dict[str, tuple[str, str]] = {
    "export.sheet_history": ("Ιστορικό", "History"),
    "export.sheet_transfers": ("Μεταφορές", "Transfers"),
    "export.sheet_wallets": ("Λογαριασμοί", "Accounts"),
    "export.col_date": ("Ημερομηνία", "Date"),
    "export.col_category": ("Κατηγορία", "Category"),
    "export.col_subcategory": ("Υποκατηγορία", "Subcategory"),
    "export.col_income": ("Έσοδα", "Income"),
    "export.col_expense": ("Έξοδα", "Expenses"),
    "export.col_wallet": ("Λογαριασμός", "Account"),
    "export.col_comment": ("Σχόλια", "Comments"),
    "export.income_category": ("Έσοδα", "Income"),
    "export.repayment_category": ("Αποπληρωμή οφειλής", "Debt repayment"),
    "export.transfer_from": ("Από", "From"),
    "export.transfer_to": ("Προς", "To"),
    "export.transfer_amount": ("Ποσό", "Amount"),
    "export.transfer_comment": ("Σχόλιο", "Comment"),
    "export.wallet_name": ("Όνομα", "Name"),
    "export.wallet_opening": ("Αρχικό υπόλοιπο", "Opening balance"),
    "export.wallet_balance": ("Τρέχον υπόλοιπο", "Current balance"),
}
