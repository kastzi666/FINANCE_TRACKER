"""Strings for controller/common.py, history widgets, and Income / Expense / Transfer views & controllers."""
from __future__ import annotations

STRINGS: dict[str, tuple[str, str]] = {
    # controller/common.py — safe wrapper, parsing, and confirmation questions
    "common.err_file_permission": (
        "Δεν είναι δυνατή η εγγραφή του αρχείου. "
        "Αν είναι ανοιχτό στο Excel, κλείστο και δοκίμασε ξανά.",
        "Cannot write the file. "
        "If it is open in Excel, close it and try again.",
    ),
    "common.err_database": (
        "Σφάλμα βάσης δεδομένων: {error}",
        "Database error: {error}",
    ),
    "common.err_amount_empty": ("Συμπλήρωσε το ποσό", "Enter an amount"),
    "common.err_amount_invalid": (
        "Μη έγκυρο ποσό: «{text}»",
        "Invalid amount: “{text}”",
    ),
    "common.err_amount_negative": (
        "Το ποσό δεν μπορεί να είναι αρνητικό",
        "Amount cannot be negative",
    ),
    "common.err_amount_positive": (
        "Το ποσό πρέπει να είναι > 0",
        "Amount must be > 0",
    ),
    "common.err_quantity_positive_int": (
        "Η ποσότητα πρέπει να είναι θετικός ακέραιος",
        "Quantity must be a positive integer",
    ),
    "common.err_date_invalid": ("Μη έγκυρη ημερομηνία", "Invalid date"),
    "common.err_date_range": (
        "Η ημερομηνία «Από» είναι μεταγενέστερη της «Έως»",
        "“From” date is later than “To” date",
    ),
    "common.err_amount_range": (
        "Το ποσό «Από» είναι μεγαλύτερο από το «Έως»",
        "“From” amount is greater than “To” amount",
    ),
    "common.err_unknown_wallet": ("Άγνωστος λογαριασμός", "Unknown account"),
    "common.confirm_surplus": (
        "Η ενέργεια ξεπερνά το τρέχον χρέος.\n"
        "Θα προκύψει πλεόνασμα {surplus}.\n"
        "Να συνεχίσω;",
        "This action exceeds the current debt.\n"
        "It will create a surplus of {surplus}.\n"
        "Continue?",
    ),
    "common.confirm_neg_expense_line": (
        "Το υπόλοιπο {label} είναι {available}. Το έξοδο είναι {charged} "
        "και το υπόλοιπο θα γίνει {after}.",
        "Balance of {label} is {available}. This expense is {charged} "
        "and the balance will become {after}.",
    ),
    "common.confirm_neg_repayment_subject": ("Η αποπληρωμή", "This repayment"),
    "common.confirm_neg_income_subject": (
        "Η αλλαγή του εσόδου",
        "This income change",
    ),
    "common.confirm_neg_other_line": (
        "{what} θα κάνει το υπόλοιπο {label} {after} (τώρα: {available}).",
        "{what} will bring {label} to {after} (currently: {available}).",
    ),
    "common.confirm_continue_suffix": ("Να συνεχίσω;", "Continue?"),

    # Shared history widgets (FilterBar, HistoryTree, Pager, HistoryView)
    "filter.toggle": ("Φίλτρα {arrow}", "Filters {arrow}"),
    "filter.toggle_count": ("Φίλτρα ({n}) {arrow}", "Filters ({n}) {arrow}"),
    "filter.amount_from": ("Από ποσό", "Min amount"),
    "filter.amount_to": ("Έως ποσό", "Max amount"),
    "filter.invalid_title": ("Μη έγκυρο φίλτρο", "Invalid filter"),
    "pager.prev": ("‹ Προηγούμενη", "‹ Previous"),
    "pager.next": ("Επόμενη ›", "Next ›"),
    "pager.page_of": ("Σελίδα {page} / {pages}", "Page {page} / {pages}"),
    "tree.hint": (
        "Κλικ σε γραμμή: ✎ ⧉ ✕  ·  Δεξί κλικ: μενού  ·  Enter: επεξεργασία  ·  Del: διαγραφή  ·  Ctrl+R: αντιγραφή",
        "Click row: ✎ ⧉ ✕  ·  Right-click: menu  ·  Enter: edit  ·  Del: delete  ·  Ctrl+R: duplicate",
    ),
    "tree.menu_duplicate": ("Αντιγραφή", "Duplicate"),
    "tree.edit_tooltip": ("Επεξεργασία (Enter)", "Edit (Enter)"),
    "tree.delete_tooltip": ("Διαγραφή (Del)", "Delete (Del)"),
    "tree.repeat_tooltip": ("Αντιγραφή (Ctrl+R)", "Duplicate (Ctrl+R)"),
    "history.count_summary": (
        "{count} εγγραφές{filtered} · Σύνολο: {total}",
        "{count} records{filtered} · Total: {total}",
    ),
    "history.filtered_tag": (" (φιλτραρισμένες)", " (filtered)"),
    "history.export_empty_msg": (
        "Δεν υπάρχουν καταχωρήσεις με αυτά τα φίλτρα για εξαγωγή.",
        "No matching records to export with the current filters.",
    ),
    "history.export_empty_title": ("Δεν υπάρχουν δεδομένα", "No data"),
    "history.export_dialog_title": (
        "Εξαγωγή φιλτραρισμένου ιστορικού",
        "Export filtered history",
    ),
    "history.entry_missing_msg": (
        "Η καταχώρηση δεν υπάρχει πια.",
        "This record no longer exists.",
    ),
    "history.entry_deleted_toast": (
        "Η καταχώρηση διαγράφηκε",
        "Record deleted",
    ),

    # IncomeController & IncomeView
    "income.msg_source_added": ("Η πηγή προστέθηκε", "Source added"),
    "income.err_select_source": ("Επίλεξε πηγή", "Select a source"),
    "income.msg_source_renamed": ("Η πηγή μετονομάστηκε", "Source renamed"),
    "income.msg_source_deleted": ("Η πηγή διαγράφηκε", "Source deleted"),
    "income.err_select_wallet": (
        "Επίλεξε λογαριασμό εσόδου",
        "Select an income account",
    ),
    "income.msg_saved": ("Το έσοδο καταχωρήθηκε", "Income recorded"),
    "income.msg_updated": ("Το έσοδο ενημερώθηκε", "Income updated"),
    "income.msg_deleted": ("Το έσοδο διαγράφηκε", "Income deleted"),
    "income.title_new": ("Νέο έσοδο", "New income"),
    "income.title_edit": ("Επεξεργασία εσόδου", "Edit income"),
    "income.col_source": ("Πηγή", "Source"),
    "income.all_sources": ("Όλες οι πηγές", "All sources"),
    "income.all_wallets": ("Όλοι οι λογαριασμοί", "All accounts"),
    "income.no_wallets_hint": (
        "Πρόσθεσε λογαριασμό εσόδων στις Ρυθμίσεις.",
        "Add an income-capable account in Settings.",
    ),
    "income.no_sources_hint": (
        "Δεν υπάρχουν πηγές εσόδων ακόμα.",
        "No income sources yet.",
    ),
    "income.add_source_cta_btn": (
        "Διαχείριση πηγών…",
        "Manage sources…",
    ),
    "expense.no_categories_hint": (
        "Δεν υπάρχουν κατηγορίες εξόδων ακόμα.",
        "No expense categories yet.",
    ),
    "expense.add_category_cta_btn": (
        "Διαχείριση κατηγοριών…",
        "Manage categories…",
    ),
    "form.go_to_settings_accounts_btn": (
        "Άνοιγμα Ρυθμίσεων…",
        "Open Settings…",
    ),
    "income.history_title": ("Ιστορικό εσόδων", "Income history"),
    "income.search_placeholder": (
        "Αναζήτηση στο όνομα της πηγής…",
        "Search by source name…",
    ),
    "income.empty_filtered": (
        "Δεν βρέθηκαν έσοδα με αυτά τα κριτήρια.",
        "No income records match these filters.",
    ),
    "income.empty_all": (
        "Δεν υπάρχουν έσοδα ακόμα.",
        "No income records yet.",
    ),
    "income.add_source_prompt": ("Όνομα νέας πηγής:", "New source name:"),
    "income.add_source_title": ("Νέα πηγή", "New source"),
    "income.add_source_placeholder": ("π.χ. Μισθός", "e.g. Salary"),
    "income.rename_source_prompt": ("Νέο όνομα πηγής:", "New source name:"),
    "income.rename_source_title": ("Μετονομασία πηγής", "Rename source"),
    "income.delete_source_confirm": (
        "Να διαγραφεί η πηγή «{name}»;",
        "Delete source “{name}”?",
    ),
    "income.delete_source_title": ("Διαγραφή πηγής", "Delete source"),
    "income.repeat_missing_source": (
        "Η πηγή της αρχικής καταχώρησης δεν υπάρχει πια. Επίλεξε πηγή.",
        "The original record's source no longer exists. Please select a source.",
    ),
    "income.delete_confirm": (
        "Να διαγραφεί οριστικά αυτό το έσοδο;",
        "Permanently delete this income record?",
    ),
    "income.delete_title": ("Διαγραφή εσόδου", "Delete income"),

    # ExpenseController & ExpenseView
    "expense.msg_cat_added": ("Η κατηγορία προστέθηκε", "Category added"),
    "expense.err_select_cat_first": (
        "Επίλεξε πρώτα κατηγορία",
        "Select a category first",
    ),
    "expense.err_fixed_price_positive": (
        "Η σταθερή τιμή πρέπει να είναι > 0",
        "Fixed unit price must be > 0",
    ),
    "expense.msg_sub_added": ("Η υποκατηγορία προστέθηκε", "Subcategory added"),
    "expense.err_select_cat": ("Επίλεξε κατηγορία", "Select a category"),
    "expense.msg_cat_renamed": ("Η κατηγορία μετονομάστηκε", "Category renamed"),
    "expense.msg_cat_deleted": ("Η κατηγορία διαγράφηκε", "Category deleted"),
    "expense.err_select_sub": ("Επίλεξε υποκατηγορία", "Select a subcategory"),
    "expense.msg_sub_renamed": (
        "Η υποκατηγορία μετονομάστηκε",
        "Subcategory renamed",
    ),
    "expense.price_note": (
        "Ισχύει για τα επόμενα έξοδα· τα παλιά κρατούν την τιμή τους.",
        "Applies to future expenses; existing expenses keep their stored price.",
    ),
    "expense.err_no_changes": (
        "Δεν υπάρχουν αλλαγές για αποθήκευση",
        "No changes to save",
    ),
    "expense.msg_sub_updated_with_note": (
        "Η υποκατηγορία ενημερώθηκε. {note}",
        "Subcategory updated. {note}",
    ),
    "expense.msg_prices_updated_with_note": (
        "Οι τιμές άλλαξαν. {note}",
        "Prices updated. {note}",
    ),
    "expense.msg_sub_deleted": ("Η υποκατηγορία διαγράφηκε", "Subcategory deleted"),
    "expense.err_select_wallet": (
        "Επίλεξε λογαριασμό εξόδου",
        "Select an expense account",
    ),
    "expense.err_select_cat_and_sub": (
        "Επίλεξε κατηγορία και υποκατηγορία",
        "Select a category and subcategory",
    ),
    "expense.err_unknown_sub": ("Άγνωστη υποκατηγορία", "Unknown subcategory"),
    "expense.msg_saved": ("Το έξοδο καταχωρήθηκε", "Expense recorded"),
    "expense.msg_updated": ("Το έξοδο ενημερώθηκε", "Expense updated"),
    "expense.msg_deleted": ("Το έξοδο διαγράφηκε", "Expense deleted"),
    "expense.title_new": ("Νέο έξοδο", "New expense"),
    "expense.title_edit": ("Επεξεργασία εξόδου", "Edit expense"),
    "expense.col_item": ("Είδος", "Item"),
    "expense.all_categories": ("Όλες οι κατηγορίες", "All categories"),
    "expense.all_wallets": ("Όλοι οι λογαριασμοί", "All accounts"),
    "expense.no_wallets_hint": (
        "Πρόσθεσε λογαριασμό με χρήση εξόδων στις Ρυθμίσεις.",
        "Add an expense-capable account in Settings.",
    ),
    "expense.history_title": ("Ιστορικό εξόδων", "Expense history"),
    "expense.search_placeholder": (
        "Αναζήτηση σε σχόλιο, κατηγορία, υποκατηγορία…",
        "Search in comment, category, subcategory…",
    ),
    "expense.empty_filtered": (
        "Δεν βρέθηκαν έξοδα με αυτά τα κριτήρια.",
        "No expenses match these filters.",
    ),
    "expense.empty_all": (
        "Δεν υπάρχουν έξοδα ακόμα.",
        "No expenses yet.",
    ),
    "expense.add_cat_prompt": ("Όνομα νέας κατηγορίας:", "New category name:"),
    "expense.add_cat_title": ("Νέα κατηγορία", "New category"),
    "expense.add_cat_placeholder": ("π.χ. Ρούχα", "e.g. Groceries"),
    "expense.select_cat_first_msg": (
        "Επίλεξε πρώτα κατηγορία.",
        "Select a category first.",
    ),
    "expense.no_sub_selected_msg": (
        "Δεν υπάρχει επιλεγμένη υποκατηγορία.",
        "No subcategory selected.",
    ),
    "expense.rename_cat_prompt": ("Νέο όνομα κατηγορίας:", "New category name:"),
    "expense.rename_cat_title": ("Μετονομασία κατηγορίας", "Rename category"),
    "expense.delete_cat_confirm": (
        "Να διαγραφεί η κατηγορία «{name}»;\n"
        "Θα διαγραφούν και οι υποκατηγορίες της, αν υπάρχουν.",
        "Delete category “{name}”?\n"
        "Its subcategories, if any, will also be deleted.",
    ),
    "expense.delete_cat_title": ("Διαγραφή κατηγορίας", "Delete category"),
    "expense.unit_price_label": ("Τιμή μονάδας", "Unit price"),
    "expense.edit_sub_title": ("Επεξεργασία υποκατηγορίας", "Edit subcategory"),
    "expense.delete_sub_confirm": (
        "Να διαγραφεί η υποκατηγορία «{name}»;",
        "Delete subcategory “{name}”?",
    ),
    "expense.delete_sub_title": ("Διαγραφή υποκατηγορίας", "Delete subcategory"),
    "expense.additional_with_wallet": (
        "Πρόσθετο ποσό · {wallet}",
        "Additional amount · {wallet}",
    ),
    "expense.select_or_add_sub_msg": (
        "Επίλεξε ή πρόσθεσε πρώτα υποκατηγορία.",
        "Select or add a subcategory first.",
    ),
    "expense.repeat_missing_cat": (
        "Η κατηγορία της αρχικής καταχώρησης δεν υπάρχει πια. "
        "Επίλεξε κατηγορία και υποκατηγορία.",
        "The original record's category no longer exists. "
        "Please select a category and subcategory.",
    ),
    "expense.repeat_missing_sub": (
        "Η υποκατηγορία της αρχικής καταχώρησης δεν υπάρχει πια. "
        "Επίλεξε υποκατηγορία.",
        "The original record's subcategory no longer exists. "
        "Please select a subcategory.",
    ),
    "expense.delete_confirm": (
        "Να διαγραφεί οριστικά αυτό το έξοδο;",
        "Permanently delete this expense?",
    ),
    "expense.delete_title": ("Διαγραφή εξόδου", "Delete expense"),

    # TransferController & TransferView
    "transfer.msg_saved": ("Η μεταφορά καταχωρήθηκε", "Transfer recorded"),
    "transfer.msg_updated": ("Η μεταφορά ενημερώθηκε", "Transfer updated"),
    "transfer.msg_deleted": ("Η μεταφορά διαγράφηκε", "Transfer deleted"),
    "transfer.title_new": ("Νέα μεταφορά", "New transfer"),
    "transfer.title_edit": ("Επεξεργασία μεταφοράς", "Edit transfer"),
    "transfer.col_from": ("Από", "From"),
    "transfer.col_to": ("Προς", "To"),
    "transfer.from_wallet": ("Από λογαριασμό", "From account"),
    "transfer.to_wallet": ("Προς λογαριασμό", "To account"),
    "transfer.all_wallets": ("Όλοι οι λογαριασμοί", "All accounts"),
    "transfer.history_title": ("Ιστορικό μεταφορών", "Transfer history"),
    "transfer.search_placeholder": (
        "Αναζήτηση σε σχόλιο ή λογαριασμό…",
        "Search in comment or account…",
    ),
    "transfer.empty_filtered": (
        "Δεν βρέθηκαν μεταφορές με αυτά τα κριτήρια.",
        "No transfers match these filters.",
    ),
    "transfer.empty_all": (
        "Δεν υπάρχουν μεταφορές ακόμα.",
        "No transfers yet.",
    ),
    "transfer.same_wallet_msg": (
        "Επίλεξε διαφορετικούς λογαριασμούς για την μεταφορά.",
        "Select two different accounts for the transfer.",
    ),
    "transfer.invalid_title": ("Μη έγκυρη μεταφορά", "Invalid transfer"),
    "transfer.delete_confirm": (
        "Να διαγραφεί η επιλεγμένη μεταφορά;",
        "Delete the selected transfer?",
    ),
    "transfer.delete_title": ("Διαγραφή μεταφοράς", "Delete transfer"),
}
