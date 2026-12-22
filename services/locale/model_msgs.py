"""Strings for M8: Database validation errors, backup kinds, AppController, RecurringController, and CSV Importer."""
from __future__ import annotations

STRINGS: dict[str, tuple[str, str]] = {
    # Backup kinds (Database.BACKUP_KINDS & list_backups)
    "backup.kind_auto": ("Αυτόματο (κλείσιμο)", "Automatic (on exit)"),
    "backup.kind_manual": ("Χειροκίνητο", "Manual"),
    "backup.kind_pre_schema": ("Πριν από αναβάθμιση", "Before upgrade"),
    "backup.kind_before_restore": ("Πριν από επαναφορά", "Before restore"),
    "backup.kind_pre_import": ("Πριν από εισαγωγή", "Before import"),
    "backup.kind_other": ("Άλλο", "Other"),

    # Database confirmation exceptions & migration errors
    "db.err_negative_balance": (
        "Η αλλαγή θα κάνει αρνητικό ένα υπόλοιπο",
        "This change would make an account balance negative",
    ),
    "db.err_surplus_debt": (
        "Η αλλαγή ξεπερνά το τρέχον χρέος και θα δημιουργήσει πλεόνασμα στην αποταμίευση",
        "This change exceeds the current debt and would create a savings surplus",
    ),
    "db.err_pre_upgrade_backup": (
        "Αποτυχία δημιουργίας αντιγράφου πριν την αναβάθμιση· η αναβάθμιση ακυρώθηκε",
        "Failed to create pre-upgrade backup; upgrade aborted",
    ),
    "db.err_migration_row_count": (
        "Migration '{name}': αντιγράφηκαν {n_new} από {n_old} γραμμές",
        "Migration '{name}': copied {n_new} of {n_old} rows",
    ),
    "db.err_migration_fk": (
        "Migration '{name}': παραβίαση foreign key",
        "Migration '{name}': foreign key violation",
    ),

    # Database backup validation & restore
    "db.err_select_backup": ("Επίλεξε ένα backup", "Select a backup"),
    "db.err_invalid_backup": ("Μη έγκυρο αντίγραφο", "Invalid backup"),
    "db.err_not_app_backup": (
        "Το αρχείο δεν είναι αντίγραφο της εφαρμογής",
        "File is not an application backup",
    ),
    "db.err_backup_not_found": (
        "Το αντίγραφο δεν βρέθηκε",
        "Backup not found",
    ),
    "db.err_invalid_backup_file": (
        "Μη έγκυρο αρχείο backup: {error}",
        "Invalid backup file: {error}",
    ),
    "db.err_not_valid_sqlite": (
        "Το αρχείο δεν είναι έγκυρη βάση SQLite",
        "File is not a valid SQLite database",
    ),
    "db.err_corrupt_backup": (
        "Το αρχείο backup είναι κατεστραμμένο (απέτυχε ο έλεγχος ακεραιότητας)",
        "Backup file is corrupted (integrity check failed)",
    ),
    "db.err_missing_backup_tables": (
        "Το αρχείο δεν είναι backup του Finance Tracker (λείπουν πίνακες)",
        "File is not a Finance Tracker backup (missing tables)",
    ),
    "db.err_backup_file_not_found": (
        "Το αρχείο backup δεν βρέθηκε",
        "Backup file not found",
    ),

    # Database wallets & settings
    "db.err_unknown_wallet_capability": (
        "Άγνωστη χρήση λογαριασμού",
        "Unknown account capability",
    ),
    "db.err_empty_wallet_name": (
        "Κενό όνομα λογαριασμού",
        "Empty account name",
    ),
    "db.err_empty_group_name": ("Κενό όνομα ομάδας", "Empty group name"),
    "db.err_empty_source_name": ("Κενό όνομα πηγής", "Empty source name"),
    "db.err_empty_category_name": (
        "Κενό όνομα κατηγορίας",
        "Empty category name",
    ),
    "db.err_empty_subcategory_name": (
        "Κενό όνομα υποκατηγορίας",
        "Empty subcategory name",
    ),
    "db.err_wallet_needs_capability": (
        "Ο λογαριασμός πρέπει να έχει τουλάχιστον μία χρήση",
        "Account must have at least one allowed use",
    ),
    "db.err_unknown_wallet_role": (
        "Άγνωστος ρόλος λογαριασμού",
        "Unknown account role",
    ),
    "db.err_debt_wallet_exists": (
        "Υπάρχει ήδη λογαριασμός με ρόλο οφειλής",
        "A debt-source account already exists",
    ),
    "db.err_select_valid_wallet_for_use": (
        "Επίλεξε έγκυρο λογαριασμό για αυτή τη χρήση",
        "Select a valid account for this transaction type",
    ),
    "db.err_no_changes": ("Δεν υπάρχουν αλλαγές", "No changes"),
    "db.err_no_change_single": ("Δεν υπάρχει αλλαγή", "No change"),
    "db.err_wallet_missing": (
        "Ο λογαριασμός δεν υπάρχει πια",
        "Account no longer exists",
    ),
    "db.err_wallet_used_in_transfers": (
        "Ο λογαριασμός χρησιμοποιείται σε μεταφορές και δεν μπορεί να γίνει μη παρακολουθούμενος ή λογαριασμός οφειλής",
        "This account is used in transfers and cannot become untracked or a debt-source account",
    ),
    "db.usage_income": ("έσοδα", "income records"),
    "db.usage_expenses": ("έξοδα", "expenses"),
    "db.usage_allocations": ("πρόσθετες κατανομές", "additional allocations"),
    "db.usage_sub_settings": (
        "ρυθμίσεις υποκατηγοριών",
        "subcategory settings",
    ),
    "db.usage_repayments": ("αποπληρωμές", "repayments"),
    "db.err_wallet_capability_in_use": (
        "Δεν μπορεί να απενεργοποιηθεί η χρήση· ο λογαριασμός εμφανίζεται σε {details}.",
        "Cannot disable this capability; the account is used in {details}.",
    ),
    "db.err_wallet_delete_in_use": (
        "Δεν μπορεί να διαγραφεί ο λογαριασμός «{name}»: χρησιμοποιείται σε {count} εγγραφή(ές) ή ρύθμιση.",
        "Cannot delete account “{name}”: it is used in {count} record(s) or setting(s).",
    ),
    "db.err_unknown_setting": ("Άγνωστη ρύθμιση", "Unknown setting"),

    # Database taxonomy (sources, categories, subcategories)
    "db.err_category_exists": (
        "Υπάρχει ήδη κατηγορία «{name}»",
        "Category “{name}” already exists",
    ),
    "db.err_unknown_category": ("Άγνωστη κατηγορία", "Unknown category"),
    "db.err_group_requires_fixed_no_alloc": (
        "Τα στοιχεία μιας ομάδας χρειάζονται σταθερή τιμή και χωρίς πρόσθετη κατανομή",
        "Grouped items require a fixed unit price and no additional allocation",
    ),
    "db.err_subcategory_exists": (
        "Η υποκατηγορία «{name}» υπάρχει ήδη στην κατηγορία «{category}»",
        "Subcategory “{name}” already exists in category “{category}”",
    ),
    "db.err_source_missing": (
        "Η πηγή δεν υπάρχει πια",
        "Source no longer exists",
    ),
    "db.err_source_exists": (
        "Υπάρχει ήδη πηγή «{name}»",
        "Source “{name}” already exists",
    ),
    "db.err_source_delete_in_use.one": (
        "Δεν μπορείτε να διαγράψετε την πηγή «{name}» γιατί έχει {n} καταχωρημένο έσοδο",
        "Cannot delete source “{name}” because it has {n} recorded income entry",
    ),
    "db.err_source_delete_in_use.other": (
        "Δεν μπορείτε να διαγράψετε την πηγή «{name}» γιατί έχει {n} καταχωρημένα έσοδα",
        "Cannot delete source “{name}” because it has {n} recorded income entries",
    ),
    "db.err_source_delete_in_recurring.one": (
        "Δεν μπορείτε να διαγράψετε την πηγή «{name}» γιατί χρησιμοποιείται σε {n} επαναλαμβανόμενη συναλλαγή. "
        "Επεξεργαστείτε ή διαγράψτε τον κανόνα στις Ρυθμίσεις → Επαναλαμβανόμενες συναλλαγές πρώτα.",
        "Cannot delete source “{name}” because it is used by {n} recurring rule. "
        "Edit or delete the rule in Settings → Recurring transactions first.",
    ),
    "db.err_source_delete_in_recurring.other": (
        "Δεν μπορείτε να διαγράψετε την πηγή «{name}» γιατί χρησιμοποιείται σε {n} επαναλαμβανόμενες συναλλαγές. "
        "Επεξεργαστείτε ή διαγράψτε τους κανόνες στις Ρυθμίσεις → Επαναλαμβανόμενες συναλλαγές πρώτα.",
        "Cannot delete source “{name}” because it is used by {n} recurring rules. "
        "Edit or delete the rules in Settings → Recurring transactions first.",
    ),
    "db.err_category_missing": (
        "Η κατηγορία δεν υπάρχει πια",
        "Category no longer exists",
    ),
    "db.err_category_delete_in_use.one": (
        "Δεν μπορείτε να διαγράψετε την κατηγορία «{name}» γιατί περιέχει {n} καταχωρημένο έξοδο",
        "Cannot delete category “{name}” because it contains {n} recorded expense",
    ),
    "db.err_category_delete_in_use.other": (
        "Δεν μπορείτε να διαγράψετε την κατηγορία «{name}» γιατί περιέχει {n} καταχωρημένα έξοδα",
        "Cannot delete category “{name}” because it contains {n} recorded expenses",
    ),
    "db.err_category_delete_in_recurring.one": (
        "Δεν μπορείτε να διαγράψετε την κατηγορία «{name}» γιατί χρησιμοποιείται σε {n} επαναλαμβανόμενη συναλλαγή. "
        "Επεξεργαστείτε ή διαγράψτε τον κανόνα στις Ρυθμίσεις → Επαναλαμβανόμενες συναλλαγές πρώτα.",
        "Cannot delete category “{name}” because it is used by {n} recurring rule. "
        "Edit or delete the rule in Settings → Recurring transactions first.",
    ),
    "db.err_category_delete_in_recurring.other": (
        "Δεν μπορείτε να διαγράψετε την κατηγορία «{name}» γιατί χρησιμοποιείται σε {n} επαναλαμβανόμενες συναλλαγές. "
        "Επεξεργαστείτε ή διαγράψτε τους κανόνες στις Ρυθμίσεις → Επαναλαμβανόμενες συναλλαγές πρώτα.",
        "Cannot delete category “{name}” because it is used by {n} recurring rules. "
        "Edit or delete the rules in Settings → Recurring transactions first.",
    ),
    "db.err_subcategory_missing": (
        "Η υποκατηγορία δεν υπάρχει πια",
        "Subcategory no longer exists",
    ),
    "db.err_subcategory_not_fixed": (
        "Η υποκατηγορία «{name}» δεν έχει σταθερή τιμή",
        "Subcategory “{name}” does not have a fixed price",
    ),
    "db.err_subcategory_delete_in_use.one": (
        "Δεν μπορείτε να διαγράψετε την υποκατηγορία «{name}» γιατί έχει {n} καταχωρημένο έξοδο",
        "Cannot delete subcategory “{name}” because it has {n} recorded expense",
    ),
    "db.err_subcategory_delete_in_use.other": (
        "Δεν μπορείτε να διαγράψετε την υποκατηγορία «{name}» γιατί έχει {n} καταχωρημένα έξοδα",
        "Cannot delete subcategory “{name}” because it has {n} recorded expenses",
    ),
    "db.err_subcategory_delete_in_recurring.one": (
        "Δεν μπορείτε να διαγράψετε την υποκατηγορία «{name}» γιατί χρησιμοποιείται σε {n} επαναλαμβανόμενη συναλλαγή. "
        "Επεξεργαστείτε ή διαγράψτε τον κανόνα στις Ρυθμίσεις → Επαναλαμβανόμενες συναλλαγές πρώτα.",
        "Cannot delete subcategory “{name}” because it is used by {n} recurring rule. "
        "Edit or delete the rule in Settings → Recurring transactions first.",
    ),
    "db.err_subcategory_delete_in_recurring.other": (
        "Δεν μπορείτε να διαγράψετε την υποκατηγορία «{name}» γιατί χρησιμοποιείται σε {n} επαναλαμβανόμενες συναλλαγές. "
        "Επεξεργαστείτε ή διαγράψτε τους κανόνες στις Ρυθμίσεις → Επαναλαμβανόμενες συναλλαγές πρώτα.",
        "Cannot delete subcategory “{name}” because it is used by {n} recurring rules. "
        "Edit or delete the rules in Settings → Recurring transactions first.",
    ),

    # Database transactions, transfers, budgets, recurring, undo
    "db.err_income_missing": (
        "Το έσοδο δεν υπάρχει πια",
        "Income record no longer exists",
    ),
    "db.err_sub_wrong_category": (
        "Η υποκατηγορία δεν ανήκει στην κατηγορία",
        "Subcategory does not belong to this category",
    ),
    "db.err_total_amount_positive": (
        "Το συνολικό ποσό πρέπει να είναι > 0",
        "Total amount must be > 0",
    ),
    "db.err_select_allocation_wallet": (
        "Επίλεξε λογαριασμό για την πρόσθετη κατανομή",
        "Select an account for the additional allocation",
    ),
    "db.err_record_missing": (
        "Η καταχώρηση δεν υπάρχει",
        "Record does not exist",
    ),
    "db.err_expense_missing": (
        "Το έξοδο δεν υπάρχει πια",
        "Expense record no longer exists",
    ),
    "db.err_invalid_amount": ("Μη έγκυρο ποσό", "Invalid amount"),
    "db.err_invalid_sort": (
        "Μη έγκυρο πεδίο ταξινόμησης: {field}",
        "Invalid sort field: {field}",
    ),
    "db.err_invalid_sort_dir": (
        "Μη έγκυρη κατεύθυνση ταξινόμησης: {direction}",
        "Invalid sort direction: {direction}",
    ),
    "db.err_repayment_missing": (
        "Η αποπληρωμή δεν υπάρχει πια",
        "Repayment no longer exists",
    ),
    "db.err_transfer_amount_positive": (
        "Το ποσό μεταφοράς πρέπει να είναι μεγαλύτερο από μηδέν",
        "Transfer amount must be greater than zero",
    ),
    "db.err_transfer_same_wallets": (
        "Οι λογαριασμοί μεταφοράς πρέπει να είναι διαφορετικοί",
        "Transfer accounts must be different",
    ),
    "db.err_transfer_source_missing": (
        "Ο λογαριασμός πηγής δεν υπάρχει",
        "Source account does not exist",
    ),
    "db.err_transfer_dest_missing": (
        "Ο λογαριασμός προορισμού δεν υπάρχει",
        "Destination account does not exist",
    ),
    "db.err_transfer_tracked_non_debt": (
        "Οι μεταφορές επιτρέπονται μόνο σε λογαριασμούς παρακολούθησης που δεν είναι πηγή οφειλής",
        "Transfers are only allowed between tracked accounts that are not debt sources",
    ),
    "db.err_transfer_valid_tracked": (
        "Οι μεταφορές επιτρέπονται μόνο σε έγκυρους λογαριασμούς παρακολούθησης",
        "Transfers are only allowed between valid tracked accounts",
    ),
    "db.err_transfer_missing": (
        "Η μεταφορά δεν υπάρχει πια",
        "Transfer no longer exists",
    ),
    "db.err_wallet_not_found": (
        "Ο λογαριασμός δεν υπάρχει",
        "Account does not exist",
    ),
    "db.err_opening_balance_tracked_only": (
        "Μόνο λογαριασμοί που παρακολουθούνται υπολογίζουν αρχικό υπόλοιπο",
        "Only balance-tracked accounts use an opening balance",
    ),
    "db.err_adjust_balance_tracked_only": (
        "Η διόρθωση υπολοίπου επιτρέπεται μόνο σε παρακολουθούμενους λογαριασμούς",
        "Balance adjustment is only allowed for balance-tracked accounts",
    ),
    "db.err_budget_limit_positive": (
        "Το μηνιαίο όριο πρέπει να είναι μεγαλύτερο από μηδέν",
        "Monthly limit must be greater than zero",
    ),
    "db.err_category_not_found": (
        "Η κατηγορία δεν υπάρχει",
        "Category does not exist",
    ),
    "db.err_subcategory_not_found": (
        "Η υποκατηγορία δεν υπάρχει",
        "Subcategory does not exist",
    ),
    "db.err_recurring_missing_fields": (
        "Λείπουν απαιτούμενα στοιχεία κανόνα",
        "Missing required recurring rule fields",
    ),
    "db.err_recurring_invalid_kind_freq": (
        "Μη έγκυρος τύπος ή συχνότητα",
        "Invalid recurring type or frequency",
    ),
    "db.err_recurring_not_found": (
        "Ο επαναλαμβανόμενος κανόνας δεν υπάρχει",
        "Recurring rule does not exist",
    ),
    "db.err_undo_unavailable": (
        "Δεν υπάρχει δυνατότητα αναίρεσης",
        "Undo is not available",
    ),
    "db.err_restore_entry_unsupported": (
        "Δεν είναι δυνατή η επαναφορά αυτής της καταχώρισης",
        "Cannot restore this record",
    ),

    # controller/app_controller.py
    "app.err_restore_deleted_fk": (
        "Η επαναφορά είναι αδύνατη: λείπει κάποιος σχετιζόμενος λογαριασμός ή κατηγορία",
        "Cannot undo: a related account or category no longer exists",
    ),
    "app.msg_entry_restored": (
        "Η καταχώριση επαναφέρθηκε",
        "Record restored",
    ),
    "app.err_export_empty": (
        "Δεν υπάρχουν καταχωρήσεις για εξαγωγή",
        "No records to export",
    ),
    "app.msg_export_saved": (
        "Η εξαγωγή αποθηκεύτηκε: {path}",
        "Export saved: {path}",
    ),
    "app.msg_auto_backup_disabled": (
        "Τα αυτόματα αντίγραφα είναι απενεργοποιημένα",
        "Automatic backups are disabled",
    ),
    "app.err_auto_backup_failed": (
        "Αποτυχία αυτόματου backup: {error}",
        "Automatic backup failed: {error}",
    ),
    "app.msg_auto_backup_created": (
        "Δημιουργήθηκε αυτόματο backup",
        "Automatic backup created",
    ),
    "app.msg_auto_backup_skipped": (
        "Δεν χρειάστηκε νέο αυτόματο backup",
        "Automatic backup skipped",
    ),
    "app.err_create_backup_failed": (
        "Αδυναμία δημιουργίας backup: {error}",
        "Could not create backup: {error}",
    ),
    "app.msg_backup_saved": (
        "Το backup αποθηκεύτηκε ({name})",
        "Backup saved ({name})",
    ),
    "app.msg_backup_deleted": (
        "Το επιλεγμένο αντίγραφο διαγράφηκε",
        "Selected backup deleted",
    ),
    "app.err_restore_backup_failed": (
        "Αδυναμία επαναφοράς: {error}",
        "Could not restore backup: {error}",
    ),
    "app.msg_restore_backup_done": (
        "Η επαναφορά ολοκληρώθηκε. Το προηγούμενο αρχείο φυλάχθηκε ως «Πριν από επαναφορά».",
        "Restore completed. Your previous database was saved as “Before restore”.",
    ),

    # controller/recurring_controller.py
    "rec.err_end_before_start": (
        "Η ημερομηνία λήξης είναι πριν την ημερομηνία έναρξης",
        "End date is earlier than start date",
    ),
    "rec.msg_created": (
        "Ο επαναλαμβανόμενος κανόνας δημιουργήθηκε",
        "Recurring rule created",
    ),
    "rec.msg_updated": (
        "Ο επαναλαμβανόμενος κανόνας ενημερώθηκε",
        "Recurring rule updated",
    ),
    "rec.msg_deleted": ("Ο κανόνας διαγράφηκε", "Rule deleted"),
    "rec.msg_activated": ("Ο κανόνας ενεργοποιήθηκε", "Rule resumed"),
    "rec.msg_paused": ("Ο κανόνας τέθηκε σε παύση", "Rule paused"),
    "rec.msg_generated": (
        "Δημιουργήθηκαν επαναλαμβανόμενες συναλλαγές",
        "Generated recurring transactions",
    ),
    "rec.msg_none_due": (
        "Δεν υπήρχαν επαναλαμβανόμενες συναλλαγές προς δημιουργία",
        "No recurring transactions were due",
    ),

    # services/csv_importer.py & controller/import_controller.py
    "csv.err_empty_amount": ("Κενό ποσό", "Empty amount"),
    "csv.err_amount_positive": (
        "Το ποσό πρέπει να είναι θετικό",
        "Amount must be positive",
    ),
    "csv.err_choose_kind": (
        "Επίλεξε Έσοδα ή Έξοδα",
        "Choose Income or Expenses",
    ),
    "csv.err_empty_wallet": ("Κενός λογαριασμός", "Empty account"),
    "csv.err_empty_source": ("Κενή πηγή", "Empty source"),
    "csv.err_empty_cat_or_sub": (
        "Κενή κατηγορία ή υποκατηγορία",
        "Empty category or subcategory",
    ),
    "csv.err_invalid_qty": ("Μη έγκυρη ποσότητα", "Invalid quantity"),
    "csv.dup_in_db": ("Υπάρχει ήδη στη βάση", "Already exists in database"),
    "csv.dup_in_file": ("Διπλή γραμμή στο αρχείο", "Duplicate row in file"),
    "csv.err_wallet_no_income": (
        "Ο λογαριασμός δεν δέχεται έσοδα",
        "Account does not accept income",
    ),
    "csv.err_unknown_source": ("Άγνωστη πηγή", "Unknown source"),
    "csv.err_wallet_no_expense": (
        "Ο λογαριασμός δεν δέχεται έξοδα",
        "Account does not accept expenses",
    ),
    "csv.err_sub_other_category": (
        "Η υποκατηγορία ανήκει σε άλλη κατηγορία",
        "Subcategory belongs to another category",
    ),
    "csv.err_sub_used_in_other_cat": (
        "Η υποκατηγορία χρησιμοποιείται σε άλλη κατηγορία",
        "Subcategory is used in another category",
    ),
    "csv.err_no_rows_selected": (
        "Δεν επιλέχθηκαν γραμμές για εισαγωγή",
        "No rows selected for import",
    ),
    "csv.msg_done": (
        "Η εισαγωγή ολοκληρώθηκε: {imported} εγγραφές · {skipped} διπλότυπες παραλείφθηκαν · {errors} με σφάλμα",
        "Import completed: {imported} records · {skipped} duplicates skipped · {errors} with errors",
    ),
}
