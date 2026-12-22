"""Strings for M8 UI dialogs, popups, datepicker, splash, backup dialog, recurring dialog, and CSV import dialog."""
from __future__ import annotations

# Bilingual CSV header aliases (recognizes both Greek and English exported headers regardless of active UI language)
CSV_HEADER_ALIASES: dict[str, tuple[str, ...]] = {
    "date": ("date", "ημερομηνία", "ημερομηνια"),
    "amount": (
        "amount", "income", "expenses", "expense", "ποσό", "ποσο",
        "έσοδα", "εσοδα", "έξοδα", "εξοδα", "value",
    ),
    "wallet": (
        "wallet", "account", "method", "λογαριασμός", "λογαριασμος",
        "μέθοδος", "μεθοδος",
    ),
    "source": (
        "source", "subcategory", "sub-category", "πηγή", "πηγη",
        "υποκατηγορία", "υποκατηγορια",
    ),
    "category": ("category", "κατηγορία", "κατηγορια"),
    "subcategory": ("subcategory", "sub-category", "υποκατηγορία", "υποκατηγορια"),
    "quantity": ("quantity", "qty", "ποσότητα", "ποσοτητα"),
    "additional_amount": ("additional amount", "πρόσθετο ποσό", "προσθετο ποσο"),
    "comment": ("comment", "comments", "notes", "σχόλιο", "σχολιο", "σχόλια", "σχολια"),
}

STRINGS: dict[str, tuple[str, str]] = {
    # services/splash.py & main.py
    "splash.subtitle": ("Έσοδα · Έξοδα · Υπόλοιπα", "Income · Expenses · Balances"),
    "splash.loading_libs": ("Φόρτωση βιβλιοθηκών…", "Loading libraries…"),
    "splash.loading_views": ("Φόρτωση οθονών…", "Loading views…"),
    "splash.opening_db": ("Άνοιγμα βάσης δεδομένων…", "Opening database…"),
    "splash.loading_charts": ("Φόρτωση γραφημάτων…", "Loading charts…"),
    "splash.opening_window": ("Άνοιγμα παραθύρου…", "Opening window…"),
    "splash.fatal_title": (
        "Finance Tracker — σφάλμα",
        "Finance Tracker — Error",
    ),
    "splash.fatal_body": (
        "Η εφαρμογή δεν μπορεί να συνεχίσει.",
        "The application cannot continue.",
    ),
    "splash.fatal_log_details": (
        "Λεπτομέρειες στο αρχείο:\n{path}",
        "Details in log file:\n{path}",
    ),

    # view/widgets/datepicker.py
    "datepicker.title": ("Επιλογή ημερομηνίας", "Select date"),
    "datepicker.today": ("Σήμερα", "Today"),

    # view/widgets/error_dialog.py
    "err_dlg.title": ("Απρόβλεπτο σφάλμα", "Unexpected error"),
    "err_dlg.message": (
        "Παρουσιάστηκε απρόβλεπτο σφάλμα. Η εφαρμογή συνεχίζει να λειτουργεί, αλλά αν δεις "
        "παράξενη συμπεριφορά, κλείσε την και άνοιξέ την ξανά.\n\n"
        "Το σφάλμα καταγράφηκε στο αρχείο log.",
        "An unexpected error occurred. The application is still running, but if you notice "
        "unusual behavior, please close and reopen it.\n\n"
        "The error has been written to the log file.",
    ),
    "err_dlg.open_logs": ("Άνοιγμα φακέλου log", "Open log folder"),
    "err_dlg.open_logs_failed": (
        "Δεν ήταν δυνατό το άνοιγμα του φακέλου log.",
        "Could not open the log folder.",
    ),

    # view/widgets/popups.py
    "popups.input_title": ("Εισαγωγή", "Input"),
    "popups.cancel_full": ("Ακύρωση", "Cancel"),
    "popups.repay_edit_title": ("Επεξεργασία αποπληρωμής", "Edit repayment"),
    "popups.repay_debt_title": ("Αποπληρωμή οφειλής", "Repay debt"),
    "popups.repay_deposit_title": (
        "Κατάθεση στην αποταμίευση",
        "Deposit to savings",
    ),
    "popups.name_label": ("Όνομα", "Name"),
    "popups.price_future_note": (
        "Η νέα τιμή ισχύει για τα επόμενα έξοδα·\nτα παλιά κρατούν την τιμή τους.",
        "The new price applies to future expenses;\nexisting expenses keep their stored price.",
    ),
    "popups.additional_wallet_label": (
        "Πρόσθετος λογαριασμός ποσού",
        "Additional amount account",
    ),
    "popups.comment_hint_label": (
        "Υπόδειξη σχολίου (προαιρετική)",
        "Comment hint (optional)",
    ),
    "popups.new_sub_title": ("Νέα υποκατηγορία", "New subcategory"),
    "popups.category_prefix": ("Κατηγορία: {name}", "Category: {name}"),
    "popups.sub_name_label": ("Όνομα υποκατηγορίας", "Subcategory name"),
    "popups.sub_name_placeholder": ("π.χ. Καφές", "e.g. Coffee"),
    "popups.fixed_price_label": (
        "Σταθερή τιμή μονάδας (προαιρετικό)",
        "Fixed unit price (optional)",
    ),
    "popups.fixed_price_hint": (
        "Αν συμπληρωθεί, στα έξοδα θα ζητείται μόνο ποσότητα\n"
        "και το ποσό θα υπολογίζεται αυτόματα.",
        "If set, expenses will ask only for quantity\n"
        "and calculate the total amount automatically.",
    ),
    "popups.confirm_title_surplus": (
        "Πλεόνασμα στην αποταμίευση",
        "Savings surplus",
    ),
    "popups.confirm_title_negative": ("Αρνητικό υπόλοιπο", "Negative balance"),

    # view/widgets/taxonomy_dialog.py
    "taxonomy.manage_btn": ("Διαχείριση…", "Manage…"),
    "taxonomy.categories_title": (
        "Διαχείριση κατηγοριών",
        "Manage categories",
    ),
    "taxonomy.categories_subtitle": (
        "Πρόσθεσε, μετονόμασε ή διάγραψε κατηγορίες και υποκατηγορίες εξόδων.",
        "Add, rename, or delete expense categories and subcategories.",
    ),
    "taxonomy.categories_heading": ("Κατηγορίες", "Categories"),
    "taxonomy.subcategories_heading": ("Υποκατηγορίες", "Subcategories"),
    "taxonomy.subcategories_for": (
        "Υποκατηγορίες · {name}",
        "Subcategories · {name}",
    ),
    "taxonomy.no_categories": (
        "Δεν υπάρχουν κατηγορίες ακόμα.",
        "No categories yet.",
    ),
    "taxonomy.no_subcategories": (
        "Δεν υπάρχουν υποκατηγορίες.",
        "No subcategories yet.",
    ),
    "taxonomy.select_category_hint": (
        "Επίλεξε μια κατηγορία.",
        "Select a category.",
    ),
    "taxonomy.sources_title": (
        "Διαχείριση πηγών εσόδων",
        "Manage income sources",
    ),
    "taxonomy.sources_subtitle": (
        "Πρόσθεσε, μετονόμασε ή διάγραψε πηγές εσόδων.",
        "Add, rename, or delete income sources.",
    ),
    "taxonomy.no_sources": (
        "Δεν υπάρχουν πηγές εσόδων ακόμα.",
        "No income sources yet.",
    ),
    "taxonomy.select_source_msg": (
        "Επίλεξε πρώτα μια πηγή.",
        "Select a source first.",
    ),
    "taxonomy.rename": ("Μετονομασία", "Rename"),

    # view/widgets/backup_dialog.py
    "backup.title": ("Αντίγραφα ασφαλείας", "Backups"),
    "backup.subtitle": (
        "Αυτόματα αντίγραφα δημιουργούνται στην εκκίνηση (αν το τελευταίο είναι παλαιότερο από 24 ώρες) "
        "και κατά την έξοδο (διατηρούνται τα τελευταία {keep}). Τα χειροκίνητα διατηρούν τα τελευταία "
        "{manual_keep} και τα στιγμιότυπα ασφαλείας τα τελευταία {safety_keep} ανά είδος.",
        "Automatic backups are created at startup (if the last one is older than 24 h) and on exit "
        "(keeping the last {keep}). Manual backups keep the last {manual_keep}, and safety snapshots "
        "keep the last {safety_keep} per kind.",
    ),
    "backup.folder_line": ("Φάκελος: {folder}", "Folder: {folder}"),
    "backup.folder_move_note": (
        "Η αλλαγή φακέλου δεν μετακινεί τα υπάρχοντα αντίγραφα.",
        "Changing the folder does not move existing backups.",
    ),
    "backup.create_now": (
        "Δημιουργία αντιγράφου τώρα",
        "Create backup now",
    ),
    "backup.restore_selected": ("Επαναφορά επιλεγμένου", "Restore selected"),
    "backup.restore_from_file": ("Επαναφορά από αρχείο…", "Restore from file…"),
    "backup.restore_file_title": ("Επιλογή αρχείου backup", "Choose backup file"),
    "backup.filetype_db": ("Βάσεις δεδομένων SQLite", "SQLite databases"),
    "backup.delete_selected": ("Διαγραφή επιλεγμένου", "Delete selected"),
    "backup.open_folder": ("Άνοιγμα φακέλου", "Open folder"),
    "backup.change_folder": ("Αλλαγή φακέλου…", "Change folder…"),
    "backup.use_default_folder": ("Προεπιλεγμένος φάκελος", "Use default folder"),
    "backup.choose_folder_title": ("Επιλογή φακέλου αντιγράφων", "Choose backup folder"),
    "backup.empty": ("Δεν υπάρχουν αντίγραφα ακόμα.", "No backups yet."),
    "backup.select_first_msg": (
        "Επίλεξε πρώτα ένα αντίγραφο από τη λίστα.",
        "Select a backup from the list first.",
    ),
    "backup.delete_confirm": (
        "Να διαγραφεί το επιλεγμένο αντίγραφο «{name}»;",
        "Delete selected backup “{name}”?",
    ),
    "backup.delete_title": ("Διαγραφή αντιγράφου", "Delete backup"),
    "backup.open_folder_err": (
        "Δεν ήταν δυνατό το άνοιγμα του φακέλου: {error}",
        "Could not open folder: {error}",
    ),
    "backup.restore_confirm": (
        "Να γίνει επαναφορά από το αντίγραφο «{name}»;\n"
        "Τα τρέχοντα δεδομένα θα αντικατασταθούν (πρώτα φυλάσσεται αντίγραφό τους).",
        "Restore from backup “{name}”?\n"
        "Current data will be replaced (a safety backup is created first).",
    ),
    "backup.restore_title": ("Επαναφορά backup", "Restore backup"),
    "backup.restore_btn": ("Επαναφορά", "Restore"),

    # view/widgets/recurring_dialog.py
    "rec.dialog_title": (
        "Επαναλαμβανόμενη συναλλαγή",
        "Recurring transaction",
    ),
    "rec.field_kind": ("Είδος", "Type"),
    "rec.kind_income": ("Έσοδο", "Income"),
    "rec.kind_expense": ("Έξοδο", "Expense"),
    "rec.field_frequency": ("Συχνότητα", "Frequency"),
    "rec.freq_weekly": ("Εβδομαδιαία", "Weekly"),
    "rec.freq_monthly": ("Μηνιαία", "Monthly"),
    "rec.field_start": ("Έναρξη", "Start date"),
    "rec.field_end": ("Λήξη (προαιρετική)", "End date (optional)"),
    "rec.comment_placeholder": ("Προαιρετικό", "Optional"),
    "rec.extra_amount_wallet": (
        "Πρόσθετο ποσό ({wallet})",
        "Additional amount ({wallet})",
    ),
    "rec.err_select_sub": ("Επίλεξε υποκατηγορία.", "Select a subcategory."),
    "rec.err_qty_int": (
        "Η ποσότητα πρέπει να είναι ακέραιος αριθμός.",
        "Quantity must be an integer.",
    ),
    "rec.err_qty_positive": (
        "Η ποσότητα πρέπει να είναι μεγαλύτερη από το μηδέν.",
        "Quantity must be greater than zero.",
    ),
    "rec.err_qty_title": ("Μη έγκυρη ποσότητα", "Invalid quantity"),
    "rec.err_select_wallet": ("Επίλεξε λογαριασμό.", "Select an account."),
    "rec.err_select_source": (
        "Επίλεξε πηγή εσόδων.",
        "Select an income source.",
    ),

    # view/widgets/csv_import_dialog.py
    "csv_dlg.create_new": ("Δημιουργία νέου", "Create new"),
    "csv_dlg.skip_rows": ("— Παράλειψη γραμμών —", "— Skip rows —"),
    "csv_dlg.group_wallet": (
        "Λογαριασμοί (δεν δημιουργούνται αυτόματα)",
        "Accounts (never created automatically)",
    ),
    "csv_dlg.group_source": ("Πηγές εσόδων", "Income sources"),
    "csv_dlg.group_category": ("Κατηγορίες", "Categories"),
    "csv_dlg.group_subcategory": (
        "Υποκατηγορίες (οι νέες δημιουργούνται ως ελεύθερου ποσού)",
        "Subcategories (new ones are created as variable-amount)",
    ),
    "csv_dlg.title": (
        "Εισαγωγή συναλλαγών από CSV",
        "Import transactions from CSV",
    ),
    "csv_dlg.back": ("Πίσω", "Back"),
    "csv_dlg.file_label": ("Αρχείο CSV", "CSV file"),
    "csv_dlg.no_file": ("Δεν έχει επιλεγεί αρχείο", "No file selected"),
    "csv_dlg.choose_file_btn": ("Επιλογή αρχείου…", "Choose file…"),
    "csv_dlg.import_kind_label": ("Εισαγωγή", "Import"),
    "csv_dlg.choose_file_title": ("Επιλογή αρχείου CSV", "Choose CSV file"),
    "csv_dlg.filetype_csv": ("Αρχεία CSV", "CSV files"),
    "csv_dlg.filetype_all": ("Όλα τα αρχεία", "All files"),
    "csv_dlg.read_err_title": (
        "Δεν ήταν δυνατή η ανάγνωση του CSV",
        "Could not read CSV file",
    ),
    "csv_dlg.select_file_hint": (
        "Επίλεξε αρχείο για να αντιστοιχίσεις τις στήλες.",
        "Choose a file to map its columns.",
    ),
    "csv_dlg.field_source": ("Πηγή εσόδων", "Income source"),
    "csv_dlg.field_comment_opt": (
        "Σχόλιο (προαιρετικό)",
        "Comment (optional)",
    ),
    "csv_dlg.rows_status": (
        "{count} γραμμές · θα ελεγχθούν όλες στο επόμενο βήμα.",
        "{count} rows · all rows will be validated in the next step.",
    ),
    "csv_dlg.err_map_required": (
        "Αντιστοίχισε όλες τις υποχρεωτικές στήλες.",
        "Map all required columns.",
    ),
    "csv_dlg.incomplete_mapping_title": (
        "Ελλιπής αντιστοίχιση",
        "Incomplete column mapping",
    ),
    "csv_dlg.unknown_entities_title": (
        "Άγνωστες τιμές: μία επιλογή ανά μοναδική τιμή",
        "Unknown values: choose one mapping per unique value",
    ),
    "csv_dlg.import_btn": ("Εισαγωγή", "Import"),
    "csv_dlg.page_summary": (
        "Σελίδα {page} / {pages} · {rows} γραμμές",
        "Page {page} / {pages} · {rows} rows",
    ),
    "csv_dlg.counts_summary": (
        "✓ Έγκυρες: {valid}   ⚠ Διπλότυπες: {duplicate}   "
        "✕ Σφάλματα: {error}   ·   Προς εισαγωγή: {selected}",
        "✓ Valid: {valid}   ⚠ Duplicates: {duplicate}   "
        "✕ Errors: {error}   ·   Selected: {selected}",
    ),
    "csv_dlg.failed_title": ("Η εισαγωγή απέτυχε", "Import failed"),
    "csv_dlg.done_body": (
        "Εισήχθησαν: {imported}\n"
        "Διπλότυπες που παραλείφθηκαν: {skipped}\n"
        "Γραμμές με σφάλμα: {errors}",
        "Imported: {imported}\n"
        "Duplicates skipped: {skipped}\n"
        "Rows with errors: {errors}",
    ),
    "csv_dlg.done_title": ("Η εισαγωγή ολοκληρώθηκε", "Import completed"),

    # view/widgets/about_dialog.py
    "about.title": ("Σχετικά & Διαγνωστικά", "About & Diagnostics"),
    "about.version_line": ("Έκδοση {version}", "Version {version}"),
    "about.lbl_python": ("Python", "Python"),
    "about.lbl_os": ("Λειτουργικό σύστημα", "Operating system"),
    "about.lbl_ctk": ("CustomTkinter", "CustomTkinter"),
    "about.lbl_prefs": ("Γλώσσα / Θέμα / Νόμισμα", "Language / Theme / Currency"),
    "about.lbl_schema": ("Έκδοση σχήματος βάσης", "Database schema version"),
    "about.lbl_db_size": ("Μέγεθος βάσης", "Database size"),
    "about.lbl_backups": ("Αριθμός αντιγράφων", "Backups count"),
    "about.lbl_data_dir": ("Φάκελος δεδομένων", "Data folder"),
    "about.lbl_log_dir": ("Φάκελος καταγραφών", "Log folder"),
    "about.copy_btn": ("Αντιγραφή διαγνωστικών", "Copy diagnostics"),
    "about.open_data_btn": ("Φάκελος δεδομένων", "Open data folder"),
    "about.open_logs_btn": ("Φάκελος καταγραφών", "Open log folder"),
    "about.copied_toast": (
        "Τα διαγνωστικά αντιγράφηκαν στο πρόχειρο",
        "Diagnostics copied to clipboard",
    ),
    "about.privacy_note": (
        "Η αναφορά διαγνωστικών περιλαμβάνει μόνο εκδόσεις, ρυθμίσεις και πλήθος εγγραφών — ποτέ ονόματα, ποσά ή σχόλια.",
        "The diagnostics report includes only versions, settings, and row counts — never names, amounts, or comments.",
    ),
}
