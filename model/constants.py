"""Application-wide wallet roles, capability presets, and default user preferences.

All user-defined wallet names, categories, subcategories, and personal preferences are
persisted exclusively in SQLite (`wallets`, `categories`, `subcategories`, `app_settings`).
"""

ROLE_DEBT_SOURCE = "debt_source"
ROLE_BALANCE = "balance"

DEFAULT_SETTINGS = {
    "language": "en",
    "currency": "EUR",
    "theme": "dark",
    "initial_tab": "dashboard",
    "auto_backup": "true",
    "backup_retention": "7",
    "backup_dir": "",
    "onboarding_done": "false",
    "warn_negative_balance": "true",
    "sidebar_collapsed": "false",
    "last_expense_wallet": "",
    "last_expense_category": "",
    "last_expense_subcategory": "",
    "last_income_wallet": "",
    "last_income_source": "",
}

THEME_LABEL_KEYS = {"dark": "theme.dark", "light": "theme.light"}
INITIAL_TAB_LABEL_KEYS = {
    "dashboard": "nav.dashboard",
    "income": "nav.income",
    "expenses": "nav.expenses",
    "transfers": "nav.transfers",
    "statistics": "nav.stats",
    "debt": "nav.debt",
    "settings": "nav.settings",
    "stats": "nav.stats",
}

WALLET_PRESET_STANDARD = "standard"
WALLET_PRESET_TRACKING = "tracking_only"
WALLET_PRESET_DEBT = "debt_source"
WALLET_PRESET_CUSTOM = "custom"

# Ordered 3 selectable account types shown in the wallet editor dropdown;
# `custom` is appended dynamically only when a wallet has a non-preset flag mix.
WALLET_BASE_PRESETS = (
    WALLET_PRESET_STANDARD,
    WALLET_PRESET_TRACKING,
    WALLET_PRESET_DEBT,
)

# Tuple layout: (can_receive_income, can_pay_expenses, can_repay_debt,
#                tracks_balance, expense_reduces_balance, included_in_net, role)
WALLET_PRESETS = {
    WALLET_PRESET_STANDARD: (1, 1, 1, 1, 1, 1, "balance"),
    WALLET_PRESET_TRACKING: (1, 1, 0, 1, 1, 0, "balance"),
    WALLET_PRESET_DEBT: (0, 1, 0, 1, 1, 0, "debt_source"),
}

WALLET_PRESET_LABEL_KEYS = {
    WALLET_PRESET_STANDARD: "preset.standard",
    WALLET_PRESET_TRACKING: "preset.tracking_only",
    WALLET_PRESET_DEBT: "preset.debt_source",
    WALLET_PRESET_CUSTOM: "preset.custom",
}

WALLET_PRESET_DESC_KEYS = {
    WALLET_PRESET_STANDARD: "preset.desc.standard",
    WALLET_PRESET_TRACKING: "preset.desc.tracking_only",
    WALLET_PRESET_DEBT: "preset.desc.debt_source",
    WALLET_PRESET_CUSTOM: "preset.desc.custom",
}


def theme_labels() -> dict[str, str]:
    """Return theme code -> localized display label mapping."""
    from services.i18n import t
    return {k: t(v) for k, v in THEME_LABEL_KEYS.items()}


def initial_tab_labels() -> dict[str, str]:
    """Return tab identifier -> localized navigation label mapping."""
    from services.i18n import t
    return {k: t(v) for k, v in INITIAL_TAB_LABEL_KEYS.items()}


def wallet_preset_labels() -> dict[str, str]:
    """Return wallet preset code -> localized display label mapping."""
    from services.i18n import t
    return {k: t(v) for k, v in WALLET_PRESET_LABEL_KEYS.items()}


def wallet_preset_descriptions() -> dict[str, str]:
    """Return wallet preset code -> localized one-line description mapping."""
    from services.i18n import t
    return {k: t(v) for k, v in WALLET_PRESET_DESC_KEYS.items()}

SUBCATEGORY_PROPERTY_FIXED_PRICE = "fixed_price_cents"
SUBCATEGORY_PROPERTY_ADDITIONAL_WALLET = "additional_wallet_id"
SUBCATEGORY_PROPERTY_GROUP = "group_name"
SUBCATEGORY_PROPERTY_COMMENT_HINT = "comment_hint"
