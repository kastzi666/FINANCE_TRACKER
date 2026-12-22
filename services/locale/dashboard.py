"""Dashboard / Overview strings including the 14-day Upcoming card (Greek, English)."""
from __future__ import annotations

STRINGS: dict[str, tuple[str, str]] = {
    "dashboard.month_income": ("Έσοδα μήνα", "Month income"),
    "dashboard.month_expenses": ("Έξοδα μήνα", "Month expenses"),
    "dashboard.net_available": ("Καθαρό διαθέσιμο", "Net available"),
    "dashboard.no_wallets": (
        "Δεν υπάρχουν λογαριασμοί ακόμη. Πρόσθεσέ τους από τις Ρυθμίσεις.",
        "No accounts yet. Add them in Settings.",
    ),
    "dashboard.add_first_account_btn": (
        "Πρόσθεσε τον πρώτο σου λογαριασμό",
        "Add your first account",
    ),
    "dashboard.latest_title": ("Τελευταίες συναλλαγές", "Recent transactions"),
    "dashboard.latest_empty": (
        "Δεν υπάρχουν συναλλαγές ακόμα.",
        "No transactions yet.",
    ),
    "dashboard.categories_title": (
        "Έξοδα μήνα ανά κατηγορία",
        "Month expenses by category",
    ),
    "dashboard.upcoming_title": ("Επερχόμενα (14 ημ.)", "Upcoming (14 days)"),
    "dashboard.upcoming_empty": (
        "Καμία επερχόμενη συναλλαγή στις επόμενες 14 ημέρες. "
        "Ορίστε κανόνες στις Ρυθμίσεις.",
        "No upcoming transactions in the next 14 days. "
        "Set up rules in Settings.",
    ),
    "dashboard.upcoming_more.one": ("+{count} ακόμη", "+{count} more"),
    "dashboard.upcoming_more.other": ("+{count} ακόμη", "+{count} more"),
    "dashboard.projected_net": (
        "Αναμενόμενο διαθέσιμο",
        "Projected net",
    ),
    "dashboard.net_accounts_count": ("{count} λογαριασμοί", "{count} accounts"),
    "dashboard.net_no_accounts": ("Κανένας λογαριασμός", "No accounts"),
    "dashboard.net_minus_debt": (" − οφειλή", " − debt"),
}
