"""Strings for M7: Statistics, Charts, MiniBars, Budgets, and Debt views & controllers."""
from __future__ import annotations

STRINGS: dict[str, tuple[str, str]] = {
    # view/widgets/mini_bars.py
    "minibars.empty": (
        "Δεν υπάρχουν έξοδα αυτόν τον μήνα",
        "No expenses this month",
    ),
    "multiselect.prompt": (
        "Επιλέξτε ένα ή περισσότερα στοιχεία",
        "Select one or more items",
    ),
    "multiselect.all": ("Όλες", "All"),
    "multiselect.none": ("Καμία", "None"),

    # view/widgets/charts.py
    "charts.other": ("Άλλα", "Other"),
    "charts.donut_empty": (
        "Δεν υπάρχουν έξοδα\nγια την επιλεγμένη περίοδο",
        "No expenses\nfor the selected period",
    ),
    "charts.donut_total": ("Σύνολο εξόδων", "Total expenses"),
    "charts.compare_month_a": ("Μήνας Α", "Month A"),
    "charts.compare_month_b": ("Μήνας Β", "Month B"),
    "charts.compare_empty": (
        "Δεν υπάρχουν δεδομένα για σύγκριση",
        "No data available for comparison",
    ),
    "charts.trends_ylabel": (
        "Σωρευτικό υπόλοιπο (€)",
        "Cumulative balance (€)",
    ),
    "charts.trends_empty": (
        "Δεν υπάρχει ιστορικό εσόδων ή εξόδων ακόμα.",
        "No income or expense history yet.",
    ),
    "charts.trends_series": ("Υπόλοιπο", "Balance"),

    # controller/stats_controller.py & view/stats_view.py
    "stats.all_history": ("Όλο το ιστορικό", "All history"),
    "stats.debt_balance_line": (
        "Υπόλοιπο οφειλής: {amount}",
        "Debt balance: {amount}",
    ),
    "stats.net_sub_default": (
        "Άθροισμα των λογαριασμών που έχουν επιλεγεί",
        "Sum of included accounts",
    ),
    "stats.period_label": ("Περίοδος", "Period"),
    "stats.export_period": ("Εξαγωγή περιόδου", "Export period"),
    "stats.card_net": ("Καθαρό διαθέσιμο", "Net available"),
    "stats.card_income": ("Έσοδα περιόδου", "Period income"),
    "stats.card_expenses": ("Έξοδα περιόδου", "Period expenses"),
    "stats.card_diff": ("Διαφορά περιόδου", "Period net change"),
    "stats.tab_chart": ("Γράφημα", "Chart"),
    "stats.tab_detail": ("Αναλυτικά", "Breakdown"),
    "stats.tab_trends": ("Πορεία", "Trends"),
    "stats.tab_compare": ("Σύγκριση", "Comparison"),
    "stats.tab_budgets": ("Προϋπολογισμοί", "Budgets"),
    "stats.compare_title": ("Σύγκριση μηνών", "Month comparison"),
    "stats.compare_income": ("Έσοδα", "Income"),
    "stats.compare_expenses": ("Έξοδα", "Expenses"),
    "stats.compare_result": ("Αποτέλεσμα", "Net result"),
    "stats.compare_col_diff_eur": ("Διαφορά €", "Diff €"),
    "stats.compare_col_diff_pct": ("Διαφορά %", "Diff %"),
    "stats.compare_values": ("Α: {a}    Β: {b}", "A: {a}    B: {b}"),
    "stats.compare_delta": ("Δ: {delta}", "Δ: {delta}"),
    "stats.compare_legend_a": ("Μήνας Α ({month})", "Month A ({month})"),
    "stats.compare_legend_b": ("Μήνας Β ({month})", "Month B ({month})"),
    "stats.compare_no_data": (
        "Δεν υπάρχουν δεδομένα σύγκρισης",
        "No comparison data",
    ),
    "stats.budgets_month": ("Μήνας", "Month"),
    "stats.budgets_empty": (
        "Δεν έχουν οριστεί προϋπολογισμοί.\n"
        "Όρισε όρια στις Ρυθμίσεις → «Προϋπολογισμοί ανά κατηγορία».",
        "No budgets set yet.\n"
        "Set monthly limits in Settings → “Category budgets”.",
    ),
    "stats.budget_no_limit": ("Χωρίς όριο", "No limit"),
    "stats.budget_over": ("Υπέρβαση: +{amount}", "Over: +{amount}"),
    "stats.budget_remaining": ("Υπόλοιπο: {amount}", "Remaining: {amount}"),
    "stats.chart_title": ("Έξοδα ανά κατηγορία", "Expenses by category"),
    "stats.chart_title_period": (
        "Έξοδα ανά κατηγορία — {period}",
        "Expenses by category — {period}",
    ),
    "stats.trends_title": (
        "Σωρευτικό υπόλοιπο (έσοδα − έξοδα − αποπληρωμές)",
        "Cumulative balance (income − expenses − repayments)",
    ),
    "stats.trends_note": (
        "Διαφέρει από το Καθαρό διαθέσιμο: δεν λαμβάνει υπόψη τα αρχικά υπόλοιπα, "
        "τις επιλογές λογαριασμών και την οφειλή.",
        "Differs from Net available: excludes opening balances, "
        "account exclusions, and debt.",
    ),
    "stats.invalid_date_range_title": (
        "Μη έγκυρο διάστημα ημερομηνιών",
        "Invalid date range",
    ),
    "stats.detail_title": (
        "Ανάλυση ανά υποκατηγορία",
        "Breakdown by subcategory",
    ),
    "stats.search_placeholder": ("Αναζήτηση…", "Search…"),
    "stats.filter_categories": ("Κατηγορίες", "Categories"),
    "stats.filter_subcategories": ("Υποκατηγορίες", "Subcategories"),
    "stats.detail_col_item": (
        "Κατηγορία · Υποκατηγορία",
        "Category · Subcategory",
    ),
    "stats.detail_col_pct": ("% εξόδων", "% of expenses"),
    "stats.detail_note": (
        "Τα ποσοστά υπολογίζονται στο σύνολο της περιόδου.",
        "Percentages are calculated against the full period total.",
    ),
    "stats.detail_empty": ("Δεν βρέθηκαν εγγραφές", "No matching records"),

    # controller/budget_controller.py
    "budget.msg_saved": ("Ο προϋπολογισμός αποθηκεύτηκε", "Budget saved"),
    "budget.msg_cleared": ("Ο προϋπολογισμός αφαιρέθηκε", "Budget cleared"),
    "budget.overspend_line": (
        "Ξεπεράστηκε το όριο «{name}»: +{amount}",
        "Budget exceeded for “{name}”: +{amount}",
    ),

    # controller/debt_controller.py, view/widgets/debt_strip.py, view/debt_actions.py, view/debt_view.py
    "debt.kind_debt_title": ("Οφειλή", "Debt"),
    "debt.kind_debt_caption": (
        "Υπόλοιπο προς εξόφληση",
        "Remaining balance to repay",
    ),
    "debt.kind_debt_btn": ("Αποπληρωμή", "Repay"),
    "debt.kind_surplus_title": ("Πλεόνασμα", "Surplus"),
    "debt.kind_surplus_caption": (
        "Υπέρβαση αποπληρωμής",
        "Repayment surplus",
    ),
    "debt.kind_surplus_btn": ("Κατάθεση", "Deposit"),
    "debt.kind_clear_caption": ("Δεν υπάρχει οφειλή", "No active debt"),
    "debt.badge_debt": ("Οφειλή: {amount}", "Debt: {amount}"),
    "debt.badge_surplus": ("Αποταμίευση: {amount}", "Savings: {amount}"),
    "debt.badge_clear": ("Χωρίς οφειλή", "No debt"),
    "debt.form_status_debt": ("Τρέχον χρέος: {amount}", "Current debt: {amount}"),
    "debt.form_status_surplus": (
        "Πλεόνασμα στην αποταμίευση: {amount}",
        "Savings surplus: {amount}",
    ),
    "debt.form_status_clear": (
        "Δεν υπάρχει χρέος: το ποσό θα καταχωρηθεί ως πλεόνασμα στην αποταμίευση",
        "No active debt: this amount will be recorded as a savings surplus",
    ),
    "debt.err_select_wallet": (
        "Επίλεξε λογαριασμό αποπληρωμής",
        "Select a repayment account",
    ),
    "debt.msg_saved_deposit": (
        "Κατάθεση στην αποταμίευση ({wallet}). Πλεόνασμα: {surplus}",
        "Deposited to savings ({wallet}). Surplus: {surplus}",
    ),
    "debt.msg_saved_repay": (
        "Αποπληρωμή από {wallet}",
        "Repaid from {wallet}",
    ),
    "debt.msg_updated": ("Η αποπληρωμή ενημερώθηκε", "Repayment updated"),
    "debt.msg_deleted": ("Η αποπληρωμή διαγράφηκε", "Repayment deleted"),
    "debt.err_unknown_wallet": (
        "Άγνωστος λογαριασμός αποπληρωμής",
        "Unknown repayment account",
    ),
    "debt.all_wallets": ("Όλοι οι λογαριασμοί", "All accounts"),
    "debt.col_from": ("Επιστροφή από", "Repaid from"),
    "debt.history_title": (
        "Ιστορικό αποπληρωμών / καταθέσεων",
        "Repayments / deposits history",
    ),
    "debt.search_placeholder": (
        "Αναζήτηση στο σχόλιο…",
        "Search in comment…",
    ),
    "debt.empty_filtered": (
        "Δεν βρέθηκαν εγγραφές με αυτά τα κριτήρια.",
        "No records match these filters.",
    ),
    "debt.empty_all": (
        "Δεν υπάρχουν αποπληρωμές ακόμη.",
        "No repayments yet.",
    ),
    "debt.delete_confirm": (
        "Να διαγραφεί οριστικά αυτή η αποπληρωμή;\n"
        "Το υπόλοιπο της οφειλής θα προσαρμοστεί ανάλογα.",
        "Permanently delete this repayment?\n"
        "The debt balance will be adjusted accordingly.",
    ),
    "debt.delete_title": ("Διαγραφή αποπληρωμής", "Delete repayment"),
}
