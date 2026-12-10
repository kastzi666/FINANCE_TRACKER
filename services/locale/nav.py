"""Navigation, sidebar, and keyboard shortcut strings (Greek, English)."""
from __future__ import annotations

STRINGS: dict[str, tuple[str, str]] = {
    # Navigation tabs
    "nav.dashboard": ("Επισκόπηση", "Overview"),
    "nav.income": ("Έσοδα", "Income"),
    "nav.expenses": ("Έξοδα", "Expenses"),
    "nav.transfers": ("Μεταφορές", "Transfers"),
    "nav.stats": ("Στατιστικά", "Statistics"),
    "nav.debt": ("Οφειλές", "Debt"),
    "nav.settings": ("Ρυθμίσεις", "Settings"),

    # Sidebar & global dialogs
    "sidebar.subtitle": ("Έσοδα · Έξοδα · Υπόλοιπα", "Income · Expenses · Balances"),
    "sidebar.backups": ("Αντίγραφα ασφαλείας", "Backups"),
    "sidebar.export_excel": ("Εξαγωγή σε Excel", "Export to Excel"),
    "sidebar.export_full_tooltip": (
        "Εξαγωγή σε Excel (πλήρες ιστορικό)",
        "Export to Excel (full history)",
    ),
    "sidebar.export_dialog_title": ("Εξαγωγή ιστορικού", "Export history"),

    # Shortcuts & F1 help popup
    "shortcuts.dialog_title": ("Συντομεύσεις πληκτρολογίου", "Keyboard shortcuts"),
    "shortcuts.nav_tabs": (
        "Μετάβαση στις καρτέλες με τη σειρά του μενού",
        "Switch tabs in sidebar order",
    ),
    "shortcuts.nav_to": ("Μετάβαση: {tab}", "Go to: {tab}"),
    "shortcuts.quick_add": (
        "Νέο έξοδο (γρήγορη προσθήκη)",
        "New expense (quick add)",
    ),
    "shortcuts.toggle_sidebar": ("Εμφάνιση / απόκρυψη μενού", "Show / hide sidebar"),
    "shortcuts.save_form": ("Αποθήκευση τρέχουσας φόρμας", "Save current form"),
    "shortcuts.escape": (
        "Κλείσιμο διαλόγου / ακύρωση επεξεργασίας",
        "Close dialog / cancel editing",
    ),
    "shortcuts.focus_search": (
        "Εστίαση στην αναζήτηση της καρτέλας",
        "Focus search in current tab",
    ),
    "shortcuts.edit_row": (
        "Επεξεργασία επιλεγμένης εγγραφής",
        "Edit selected record",
    ),
    "shortcuts.delete_row": (
        "Διαγραφή επιλεγμένης εγγραφής",
        "Delete selected record",
    ),
    "shortcuts.repeat_row": (
        "Επανάληψη (αντιγραφή) επιλεγμένης εγγραφής",
        "Repeat (duplicate) selected record",
    ),
    "shortcuts.export_excel": (
        "Εξαγωγή σε Excel (τρέχουσα οθόνη)",
        "Export to Excel (current screen)",
    ),
    "shortcuts.backups": ("Αντίγραφα ασφαλείας", "Backups"),
    "shortcuts.help": ("Λίστα συντομεύσεων", "Shortcuts list"),
}
