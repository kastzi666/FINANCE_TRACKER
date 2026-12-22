"""Onboarding wizard, starter packs, and first-run empty-state strings (Greek, English)."""
from __future__ import annotations

STRINGS: dict[str, tuple[str, str]] = {
    # Onboarding wizard shell & navigation
    "onboarding.title": ("Οδηγός αρχικής ρύθμισης", "Initial setup wizard"),
    "onboarding.step_indicator": ("Βήμα {step} από {total}", "Step {step} of {total}"),
    "onboarding.btn_back": ("‹ Πίσω", "‹ Back"),
    "onboarding.btn_next": ("Επόμενο ›", "Next ›"),
    "onboarding.btn_finish": ("Ολοκλήρωση", "Finish"),
    "onboarding.btn_skip": ("Παράλειψη", "Skip"),

    # Step 1: Preferences
    "onboarding.step1_title": ("Καλώς ήρθες στο Finance Tracker", "Welcome to Finance Tracker"),
    "onboarding.step1_subtitle": (
        "Επίλεξε γλώσσα και νόμισμα εμφάνισης. Μπορείς να τα αλλάξεις αργότερα στις Ρυθμίσεις.",
        "Choose your language and display currency. You can change these later in Settings.",
    ),

    # Step 2: Accounts
    "onboarding.step2_title": ("Οι λογαριασμοί σου", "Your accounts"),
    "onboarding.step2_subtitle": (
        "Επίλεξε ποιους λογαριασμούς θέλεις να δημιουργήσεις και, προαιρετικά, το αρχικό τους υπόλοιπο.",
        "Select the accounts to create and optionally enter their opening balance.",
    ),
    "onboarding.col_account": ("Λογαριασμός", "Account"),
    "onboarding.col_type": ("Τύπος", "Type"),
    "onboarding.col_opening": ("Αρχικό υπόλοιπο", "Opening balance"),
    "onboarding.err_empty_account": (
        "Συμπλήρωσε όνομα για κάθε επιλεγμένο λογαριασμό.",
        "Enter a name for every selected account.",
    ),
    "onboarding.err_duplicate_account": (
        "Τα ονόματα των επιλεγμένων λογαριασμών πρέπει να είναι μοναδικά.",
        "Selected account names must be unique.",
    ),
    "onboarding.err_invalid_opening": (
        "Μη έγκυρο αρχικό υπόλοιπο για «{name}».",
        "Invalid opening balance for “{name}”.",
    ),

    # Step 3: Categories & sources
    "onboarding.step3_title": ("Κατηγορίες & πηγές εσόδων", "Categories & income sources"),
    "onboarding.step3_subtitle": (
        "Επίλεξε ένα πακέτο αρχικών κατηγοριών εξόδων (μπορείς να προσθέσεις ή να αλλάξεις όποιες θέλεις).",
        "Choose a starter expense category pack (you can add or edit them anytime).",
    ),
    "onboarding.pack_essential": (
        "Βασικό νοικοκυριό (7 κατηγορίες, 19 υποκατηγορίες)",
        "Essential household (7 categories, 19 subcategories)",
    ),
    "onboarding.pack_minimal": (
        "Ελάχιστο (4 κατηγορίες, 4 υποκατηγορίες)",
        "Minimal (4 categories, 4 subcategories)",
    ),
    "onboarding.pack_none": (
        "Κανένα (θα δημιουργήσω τις δικές μου)",
        "None (I will create my own)",
    ),
    "onboarding.include_sources": (
        "Προσθήκη αρχικών πηγών εσόδων (Μισθός, Άλλα έσοδα)",
        "Add starter income sources (Salary, Other income)",
    ),
    "onboarding.summary_heading": ("Θα δημιουργηθούν:", "Summary of items to create:"),
    "onboarding.summary_line": (
        "• {wallets} λογαριασμοί · {categories} κατηγορίες · {subcategories} υποκατηγορίες · {sources} πηγές εσόδων",
        "• {wallets} accounts · {categories} categories · {subcategories} subcategories · {sources} income sources",
    ),
    "onboarding.summary_empty": (
        "• Δεν θα δημιουργηθούν αρχικά στοιχεία (μόνο αποθήκευση προτιμήσεων).",
        "• No starter items will be created (preferences only).",
    ),

    # Controller messages
    "onboarding.err_invalid_pack": (
        "Μη έγκυρο πακέτο κατηγοριών.",
        "Invalid category pack.",
    ),
    "onboarding.err_invalid_preset": (
        "Μη έγκυρος τύπος λογαριασμού.",
        "Invalid account type.",
    ),
    "onboarding.msg_completed": (
        "Η αρχική ρύθμιση ολοκληρώθηκε",
        "Initial setup completed",
    ),
    "onboarding.msg_completed_counts": (
        "Δημιουργήθηκαν {created} στοιχεία ({skipped} υπήρχαν ήδη).",
        "Created {created} item(s) ({skipped} already existed).",
    ),

    # Suggested accounts
    "starter.acc_bank": ("Τραπεζικός λογαριασμός", "Bank account"),
    "starter.acc_cash": ("Μετρητά", "Cash"),
    "starter.acc_savings": (
        "Αποταμίευση (εκτός καθαρού)",
        "Savings (not counted in net)",
    ),

    # Starter income sources
    "starter.src_salary": ("Μισθός", "Salary"),
    "starter.src_other": ("Άλλα έσοδα", "Other income"),

    # Essential household pack
    "starter.ess_cat_housing": ("Στέγαση", "Housing"),
    "starter.ess_sub_rent": ("Ενοίκιο ή δόση δανείου", "Rent or mortgage"),
    "starter.ess_sub_utilities": ("Λογαριασμοί κοινής ωφέλειας", "Utilities"),
    "starter.ess_sub_internet": ("Internet & τηλέφωνο", "Internet & phone"),
    "starter.ess_sub_home_maint": ("Συντήρηση σπιτιού", "Home maintenance"),

    "starter.ess_cat_food": ("Τρόφιμα", "Food"),
    "starter.ess_sub_groceries": ("Σούπερ μάρκετ", "Groceries"),
    "starter.ess_sub_restaurants": ("Εστιατόρια & καφέ", "Restaurants & cafés"),
    "starter.ess_sub_delivery": ("Delivery", "Food delivery"),

    "starter.ess_cat_transport": ("Μεταφορές", "Transport"),
    "starter.ess_sub_fuel": ("Καύσιμα", "Fuel"),
    "starter.ess_sub_public": ("Μέσα μαζικής μεταφοράς", "Public transport"),
    "starter.ess_sub_taxi": ("Ταξί", "Taxi"),
    "starter.ess_sub_car_maint": ("Συντήρηση οχήματος", "Car maintenance"),

    "starter.ess_cat_health": ("Υγεία", "Health"),
    "starter.ess_sub_pharmacy": ("Φαρμακείο", "Pharmacy"),
    "starter.ess_sub_doctor": ("Γιατρός & οδοντίατρος", "Doctor & dental"),

    "starter.ess_cat_personal": ("Προσωπικά", "Personal"),
    "starter.ess_sub_clothing": ("Ρούχα", "Clothing"),
    "starter.ess_sub_care": ("Προσωπική φροντίδα", "Personal care"),

    "starter.ess_cat_leisure": ("Ψυχαγωγία", "Leisure"),
    "starter.ess_sub_subs": ("Συνδρομές", "Subscriptions"),
    "starter.ess_sub_entertainment": ("Διασκέδαση", "Entertainment"),
    "starter.ess_sub_travel": ("Ταξίδια", "Travel"),

    "starter.ess_cat_other": ("Άλλα", "Other"),
    "starter.ess_sub_misc": ("Διάφορα", "Miscellaneous"),

    # Minimal pack
    "starter.min_cat_housing": ("Σπίτι", "Housing"),
    "starter.min_sub_bills": ("Λογαριασμοί", "Bills"),

    "starter.min_cat_food": ("Φαγητό", "Food"),
    "starter.min_sub_dining": ("Φαγητό & έξοδα εστίασης", "Food & dining"),

    "starter.min_cat_transport": ("Μετακινήσεις", "Transport"),
    "starter.min_sub_transport": ("Έξοδα μετακίνησης", "Transport costs"),

    "starter.min_cat_other": ("Διάφορα", "Other"),
    "starter.min_sub_misc": ("Καθημερινά διάφορα", "Everyday misc"),
}
