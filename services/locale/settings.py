"""Settings view, wallet presets, and settings controller strings (Greek, English)."""
from __future__ import annotations

STRINGS: dict[str, tuple[str, str]] = {
    # Themes & language labels
    "theme.dark": ("Σκούρο", "Dark"),
    "theme.light": ("Φωτεινό", "Light"),
    "settings.language_label": ("Γλώσσα / Language", "Language / Γλώσσα"),
    "settings.currency_label": ("Νόμισμα", "Currency"),
    "settings.currency_note": (
        "Μόνο σύμβολο εμφάνισης (χωρίς μετατροπή συναλλάγματος)· αλλάζει την ετικέτα σε όλα τα ποσά.",
        "Display symbol only (no conversion); relabels all historical amounts.",
    ),
    "currency.EUR": ("€ Ευρώ", "€ Euro"),
    "currency.USD": ("$ Δολάριο ΗΠΑ", "$ US Dollar"),
    "currency.GBP": ("£ Λίρα Αγγλίας", "£ Pound sterling"),

    # Wallet presets
    "preset.standard": ("Κανονικός λογαριασμός", "Regular account"),
    "preset.tracking_only": (
        "Μόνο παρακολούθηση (εκτός καθαρού)",
        "Tracking only (excluded from net)",
    ),
    "preset.debt_source": ("Πίστωση / πηγή οφειλής", "Credit / debt source"),
    "preset.custom": ("Προσαρμοσμένος", "Custom"),
    "preset.desc.standard": (
        "Συμπεριλαμβάνεται στο καθαρό διαθέσιμο· δέχεται έσοδα, πληρώνει έξοδα και αποπληρώνει οφειλές.",
        "Counts toward net available; receives income, pays expenses, and repays debt.",
    ),
    "preset.desc.tracking_only": (
        "Παρακολουθείται ξεχωριστά αλλά δεν μετρά στο καθαρό διαθέσιμο (π.χ. κουπόνια, αποταμίευση).",
        "Tracked separately but excluded from net available (e.g. vouchers, savings).",
    ),
    "preset.desc.debt_source": (
        "Τα έξοδα προστίθενται στην οφειλή και αποπληρώνονται από άλλους λογαριασμούς.",
        "Spending goes into the debt balance and is repaid from other accounts.",
    ),
    "preset.desc.custom": (
        "Προσαρμοσμένος συνδυασμός επιλογών (δείτε «Προχωρημένα» παρακάτω).",
        "Custom combination of flags (see Advanced below).",
    ),

    # Sections
    "settings.section_general": ("Γενικές ρυθμίσεις", "General settings"),
    "settings.section_wallets": ("Λογαριασμοί χρημάτων", "Money accounts"),
    "settings.section_budgets": ("Προϋπολογισμοί ανά κατηγορία", "Budgets by category"),
    "settings.section_recurring": ("Επαναλαμβανόμενες συναλλαγές", "Recurring transactions"),
    "settings.section_data": ("Δεδομένα", "Data"),

    # General preferences card
    "settings.theme": ("Θέμα", "Theme"),
    "settings.initial_tab": ("Αρχική καρτέλα", "Initial tab"),
    "settings.backup_retention": (
        "Αυτόματα αντίγραφα που διατηρούνται (1–365)",
        "Automatic backups to keep (1–365)",
    ),
    "settings.auto_backup": (
        "Αυτόματα αντίγραφα κατά την έξοδο",
        "Automatic backup on exit",
    ),
    "settings.warn_negative": (
        "Προειδοποίηση για αρνητικό υπόλοιπο",
        "Warn on negative balance",
    ),
    "settings.save_preferences": ("Αποθήκευση ρυθμίσεων", "Save settings"),

    # Wallet editor card
    "settings.new_wallet_title": ("Νέος λογαριασμός", "New account"),
    "settings.wallet_name": ("Όνομα", "Name"),
    "settings.wallet_name_placeholder": ("Όνομα λογαριασμού", "Account name"),
    "settings.wallet_type": ("Τύπος λογαριασμού", "Account type"),
    "settings.advanced_collapsed": (
        "Προχωρημένα (μεμονωμένα flags) ▾",
        "Advanced (individual flags) ▾",
    ),
    "settings.advanced_expanded": (
        "Προχωρημένα (μεμονωμένα flags) ▴",
        "Advanced (individual flags) ▴",
    ),
    "settings.flag_can_receive_income": ("Δέχεται έσοδα", "Receives income"),
    "settings.flag_can_pay_expenses": ("Χρησιμοποιείται σε έξοδα", "Pays expenses"),
    "settings.flag_can_repay_debt": ("Χρησιμοποιείται σε αποπληρωμές", "Used in repayments"),
    "settings.flag_tracks_balance": ("Παρακολουθεί υπόλοιπο", "Tracks balance"),
    "settings.flag_expense_reduces_balance": (
        "Τα έξοδα μειώνουν υπόλοιπο",
        "Expenses reduce balance",
    ),
    "settings.flag_included_in_net": (
        "Συμπεριλαμβάνεται στο καθαρό σύνολο",
        "Included in net available",
    ),
    "settings.flag_debt_source": (
        "Λογαριασμός προέλευσης οφειλής",
        "Debt source account",
    ),
    "settings.opening_balance": ("Αρχικό υπόλοιπο", "Opening balance"),
    "settings.correct_balance_btn": ("Διόρθωση υπολοίπου…", "Adjust balance…"),
    "settings.choose_icon_btn": ("Επιλογή εικονιδίου…", "Choose icon…"),
    "settings.remove_icon_btn": ("Αφαίρεση εικονιδίου", "Remove icon"),
    "settings.save_wallet": ("Αποθήκευση λογαριασμού", "Save account"),
    "settings.wallets_history_note": (
        "Οι λογαριασμοί με ιστορικό δεν διαγράφονται.",
        "Accounts referenced in history cannot be deleted.",
    ),
    "settings.select_wallet_msg": ("Επίλεξε λογαριασμό.", "Select an account."),
    "settings.delete_wallet_confirm": (
        "Να διαγραφεί ο λογαριασμός;",
        "Delete this account?",
    ),
    "settings.delete_wallet_title": ("Διαγραφή λογαριασμού", "Delete account"),
    "settings.correct_untracked_msg": (
        "Η διόρθωση ισχύει μόνο για λογαριασμούς που παρακολουθούν υπόλοιπο.",
        "Balance adjustment applies only to accounts that track balance.",
    ),
    "settings.correct_unavailable_title": (
        "Μη διαθέσιμη διόρθωση",
        "Adjustment unavailable",
    ),
    "settings.correct_prompt": (
        "Πληκτρολόγησε το πραγματικό υπόλοιπο (δέχεται και αρνητική τιμή).",
        "Enter the actual balance (negative values allowed).",
    ),
    "settings.correct_title": ("Διόρθωση υπολοίπου", "Adjust balance"),
    "settings.invalid_balance_title": ("Μη έγκυρο υπόλοιπο", "Invalid balance"),
    "settings.correct_summary": (
        "Τρέχον: {current} · Νέο: {new} · Διαφορά: {diff}",
        "Current: {current} · New: {new} · Difference: {diff}",
    ),
    "settings.correct_confirm_title": (
        "Επιβεβαίωση διόρθωσης",
        "Confirm adjustment",
    ),
    "settings.correct_confirm_btn": ("Διόρθωση", "Adjust"),
    "settings.choose_icon_title": ("Επιλογή εικονιδίου", "Choose icon"),
    "settings.icon_filetypes": ("Εικόνες PNG/JPG", "PNG/JPG images"),

    # Budgets card
    "settings.budgets_hint": (
        "Μηνιαία όρια ανά κατηγορία και υποκατηγορία (ανεξάρτητα μεταξύ τους). "
        "Η πρόοδος φαίνεται στα Στατιστικά → Προϋπολογισμοί.",
        "Monthly limits per category and subcategory (independent of each other). "
        "Progress is shown in Statistics → Budgets.",
    ),
    "settings.no_categories": ("Δεν υπάρχουν κατηγορίες.", "No categories yet."),
    "settings.no_subcategories": ("Δεν υπάρχουν υποκατηγορίες.", "No subcategories yet."),
    "settings.budget_sum_warning": (
        "Προσοχή: το άθροισμα των ορίων των υποκατηγοριών υπερβαίνει "
        "το όριο της κατηγορίας.",
        "Note: the sum of subcategory limits exceeds the category limit.",
    ),

    # Recurring card
    "settings.rec_col_kind": ("Τύπος", "Type"),
    "settings.rec_col_desc": ("Περιγραφή", "Description"),
    "settings.rec_col_amount": ("Ποσό", "Amount"),
    "settings.rec_col_freq": ("Συχνότητα", "Frequency"),
    "settings.rec_col_next": ("Επόμενη", "Next due"),
    "settings.rec_col_status": ("Κατάσταση", "Status"),
    "settings.rec_toggle": ("Παύση/Ενεργοποίηση", "Pause/Resume"),
    "settings.rec_generate_now": ("Δημιουργία εκκρεμών τώρα", "Generate due now"),
    "settings.rec_unknown_source": ("Άγνωστη πηγή", "Unknown source"),
    "settings.rec_unknown_category": ("Άγνωστη κατηγορία", "Unknown category"),
    "settings.rec_unknown_item": ("Άγνωστο είδος", "Unknown item"),
    "settings.rec_status_invalid": ("Μη έγκυρος κανόνας", "Invalid rule"),
    "settings.rec_status_active": ("Ενεργός", "Active"),
    "settings.rec_status_paused": ("Σε παύση", "Paused"),
    "settings.rec_kind_income": ("Έσοδο", "Income"),
    "settings.rec_kind_expense": ("Έξοδο", "Expense"),
    "settings.rec_freq_monthly": ("Μηνιαία", "Monthly"),
    "settings.rec_freq_weekly": ("Εβδομαδιαία", "Weekly"),
    "settings.rec_select_msg": (
        "Επίλεξε επαναλαμβανόμενη συναλλαγή.",
        "Select a recurring transaction.",
    ),
    "settings.rec_delete_confirm": (
        "Να διαγραφεί ο κανόνας; Οι ήδη δημιουργημένες εγγραφές διατηρούνται.",
        "Delete this rule? Already generated transactions are kept.",
    ),
    "settings.rec_delete_title": ("Διαγραφή κανόνα", "Delete rule"),
    "settings.rec_generated_toast.one": (
        "Δημιουργήθηκε {count} επαναλαμβανόμενη συναλλαγή",
        "Generated {count} recurring transaction",
    ),
    "settings.rec_generated_toast.other": (
        "Δημιουργήθηκαν {count} επαναλαμβανόμενες συναλλαγές",
        "Generated {count} recurring transactions",
    ),
    "settings.rec_none_due_toast": (
        "Δεν υπήρχαν εκκρεμείς συναλλαγές",
        "No due transactions to generate",
    ),

    # Data card
    "settings.import_csv_btn": ("Εισαγωγή από CSV…", "Import from CSV…"),
    "settings.run_wizard_btn": ("Οδηγός αρχικής ρύθμισης…", "Run setup wizard…"),
    "settings.about_btn": ("Σχετικά / Διαγνωστικά…", "About / Diagnostics…"),

    # SettingsController messages
    "settings.err_invalid_theme": ("Επίλεξε έγκυρο θέμα", "Select a valid theme"),
    "settings.err_invalid_language": ("Επίλεξε έγκυρη γλώσσα", "Select a valid language"),
    "settings.err_invalid_currency": ("Επίλεξε έγκυρο νόμισμα", "Select a valid currency"),
    "settings.err_invalid_tab": (
        "Επίλεξε έγκυρη αρχική καρτέλα",
        "Select a valid initial tab",
    ),
    "settings.err_invalid_retention": (
        "Η διατήρηση αντιγράφων πρέπει να είναι από 1 έως 365",
        "Backup retention must be between 1 and 365",
    ),
    "settings.msg_preferences_saved": (
        "Οι ρυθμίσεις αποθηκεύτηκαν",
        "Settings saved",
    ),
    "settings.msg_wallet_added": ("Ο λογαριασμός προστέθηκε", "Account added"),
    "settings.msg_wallet_updated": ("Ο λογαριασμός ενημερώθηκε", "Account updated"),
    "settings.err_select_wallet": ("Επίλεξε λογαριασμό", "Select an account"),
    "settings.msg_wallet_deleted": ("Ο λογαριασμός διαγράφηκε", "Account deleted"),
    "settings.err_select_wallet_first": (
        "Επίλεξε πρώτα λογαριασμό",
        "Select an account first",
    ),
    "settings.msg_icon_saved": ("Το εικονίδιο αποθηκεύτηκε", "Icon saved"),
    "settings.msg_icon_removed": ("Το εικονίδιο αφαιρέθηκε", "Icon removed"),
    "settings.err_backup_dir_invalid": (
        "Επίλεξε έναν υπάρχοντα απόλυτο φάκελο.",
        "Choose an existing absolute folder path.",
    ),
    "settings.err_backup_dir_unwritable": (
        "Ο επιλεγμένος φάκελος δεν έχει δικαίωμα εγγραφής.",
        "The selected folder is not writable.",
    ),
    "settings.msg_backup_dir_saved": (
        "Ο φάκελος αντιγράφων ενημερώθηκε",
        "Backup folder updated",
    ),
    "settings.msg_backup_dir_reset": (
        "Επαναφέρθηκε ο προεπιλεγμένος φάκελος αντιγράφων",
        "Default backup folder restored",
    ),
}
