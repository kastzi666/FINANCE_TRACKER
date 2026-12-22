"""Bilingual strings for startup single-instance notice and database recovery dialog."""
from __future__ import annotations

STRINGS: dict[str, tuple[str, str]] = {
    # Single-instance guard
    "startup.already_running_title": (
        "Finance Tracker — Ήδη ανοιχτό",
        "Finance Tracker — Already running",
    ),
    "startup.already_running_body": (
        "Το Finance Tracker εκτελείται ήδη.",
        "Finance Tracker is already running.",
    ),

    # Corrupt database recovery dialog (plain Tk, shown before CustomTkinter starts)
    "startup.recovery_title": (
        "Finance Tracker — Ανάκτηση βάσης δεδομένων",
        "Finance Tracker — Database recovery",
    ),
    "startup.recovery_heading": (
        "Εντοπίστηκε πρόβλημα στη βάση δεδομένων",
        "Database problem detected",
    ),
    "startup.recovery_body": (
        "Το αρχείο της βάσης δεδομένων (finance.db) φαίνεται κατεστραμμένο και δεν μπορεί να ανοίξει.\n"
        "Το αρχικό αρχείο δεν θα διαγραφεί — θα μετακινηθεί σε ασφαλές αντίγραφο καραντίνας πριν από κάθε ενέργεια.",
        "The database file (finance.db) appears to be corrupted and cannot be opened.\n"
        "Your original file will never be deleted — it will be renamed to a quarantine copy before any action.",
    ),
    "startup.recovery_detail": (
        "Λεπτομέρεια: {detail}",
        "Detail: {detail}",
    ),
    "startup.recovery_backups_label": (
        "Διαθέσιμα έγκυρα αντίγραφα ασφαλείας:",
        "Available valid backups:",
    ),
    "startup.recovery_no_backups": (
        "Δεν βρέθηκαν έγκυρα αντίγραφα ασφαλείας στον προεπιλεγμένο φάκελο.",
        "No valid backups were found in the default backup folder.",
    ),
    "startup.recovery_restore_btn": (
        "Επαναφορά επιλεγμένου",
        "Restore selected backup",
    ),
    "startup.recovery_browse_btn": (
        "Επιλογή αρχείου από δίσκο…",
        "Choose backup file…",
    ),
    "startup.recovery_fresh_btn": (
        "Έναρξη με κενή βάση",
        "Start with empty database",
    ),
    "startup.recovery_quit_btn": (
        "Έξοδος",
        "Quit",
    ),
    "startup.recovery_choose_title": (
        "Επιλογή αρχείου backup",
        "Choose backup file",
    ),
    "startup.recovery_filetype_db": (
        "Βάσεις δεδομένων SQLite",
        "SQLite databases",
    ),
    "startup.recovery_select_backup": (
        "Επίλεξε ένα έγκυρο αντίγραφο από τη λίστα.",
        "Select a valid backup from the list.",
    ),
    "startup.recovery_fresh_confirm": (
        "Το κατεστραμμένο αρχείο θα μετονομαστεί σε αντίγραφο καραντίνας και θα δημιουργηθεί νέα κενή βάση.\n"
        "Θέλεις να συνεχίσεις;",
        "The corrupted file will be renamed to a quarantine copy and a new empty database will be created.\n"
        "Do you want to continue?",
    ),
    "startup.recovery_error_title": (
        "Αποτυχία ανάκτησης",
        "Recovery failed",
    ),
    "startup.recovery_max_attempts": (
        "Η ανάκτηση της βάσης δεδομένων απέτυχε μετά από επανειλημμένες προσπάθειες.",
        "Database recovery failed after repeated attempts.",
    ),
}
