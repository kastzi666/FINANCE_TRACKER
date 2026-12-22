"""Tk-free starter pack definitions for the M8 onboarding wizard (Greek 'el' and English 'en').

All human-visible pack names live in `services/locale/onboarding.py` and are resolved per language
code here so runtime modules remain free of untranslated string literals. Subcategory names are
globally unique case-insensitively within each language and across both non-empty packs.
"""
from __future__ import annotations

from model import constants as C
from services.i18n import LANGUAGES
from services.locale import CATALOG

PACK_ESSENTIAL = "essential"
PACK_MINIMAL = "minimal"
PACK_NONE = "none"

VALID_PACKS: tuple[str, ...] = (PACK_ESSENTIAL, PACK_MINIMAL, PACK_NONE)

_LANG_INDEX = {"el": 0, "en": 1}

# (i18n_key, wallet_preset_code, checked_by_default)
# Debt-source accounts are intentionally omitted (deferred to v2.0.0).
_SUGGESTED_ACCOUNT_SPECS: tuple[tuple[str, str, bool], ...] = (
    ("starter.acc_bank", C.WALLET_PRESET_STANDARD, True),
    ("starter.acc_cash", C.WALLET_PRESET_STANDARD, True),
    ("starter.acc_savings", C.WALLET_PRESET_TRACKING, False),
)

_STARTER_SOURCE_KEYS: tuple[str, ...] = (
    "starter.src_salary",
    "starter.src_other",
)

# Category pack definitions: pack_code -> tuple of (category_key, tuple[subcategory_key, ...])
_EXPENSE_PACK_SPECS: dict[str, tuple[tuple[str, tuple[str, ...]], ...]] = {
    PACK_ESSENTIAL: (
        (
            "starter.ess_cat_housing",
            (
                "starter.ess_sub_rent",
                "starter.ess_sub_utilities",
                "starter.ess_sub_internet",
                "starter.ess_sub_home_maint",
            ),
        ),
        (
            "starter.ess_cat_food",
            (
                "starter.ess_sub_groceries",
                "starter.ess_sub_restaurants",
                "starter.ess_sub_delivery",
            ),
        ),
        (
            "starter.ess_cat_transport",
            (
                "starter.ess_sub_fuel",
                "starter.ess_sub_public",
                "starter.ess_sub_taxi",
                "starter.ess_sub_car_maint",
            ),
        ),
        (
            "starter.ess_cat_health",
            (
                "starter.ess_sub_pharmacy",
                "starter.ess_sub_doctor",
            ),
        ),
        (
            "starter.ess_cat_personal",
            (
                "starter.ess_sub_clothing",
                "starter.ess_sub_care",
            ),
        ),
        (
            "starter.ess_cat_leisure",
            (
                "starter.ess_sub_subs",
                "starter.ess_sub_entertainment",
                "starter.ess_sub_travel",
            ),
        ),
        (
            "starter.ess_cat_other",
            (
                "starter.ess_sub_misc",
            ),
        ),
    ),
    PACK_MINIMAL: (
        ("starter.min_cat_housing", ("starter.min_sub_bills",)),
        ("starter.min_cat_food", ("starter.min_sub_dining",)),
        ("starter.min_cat_transport", ("starter.min_sub_transport",)),
        ("starter.min_cat_other", ("starter.min_sub_misc",)),
    ),
    PACK_NONE: (),
}


def _resolve(key: str, lang: str) -> str:
    """Resolve `key` in `lang` (`'el'` or `'en'`), falling back to English for unknown codes."""
    idx = _LANG_INDEX.get(lang, 1)
    pair = CATALOG[key]
    return pair[idx]


def get_suggested_accounts(lang: str) -> list[dict]:
    """Return suggested starter accounts for `lang` as `[{name, preset, checked}]`."""
    code = lang if lang in LANGUAGES else "en"
    return [
        {"name": _resolve(key, code), "preset": preset, "checked": checked}
        for key, preset, checked in _SUGGESTED_ACCOUNT_SPECS
    ]


def get_expense_pack(pack: str, lang: str) -> list[tuple[str, list[str]]]:
    """Return `[(category_name, [subcategory_name, ...])]` for `pack` in `lang`."""
    if pack not in _EXPENSE_PACK_SPECS:
        raise ValueError(f"Unknown starter pack: {pack!r}")
    code = lang if lang in LANGUAGES else "en"
    return [
        (_resolve(cat_key, code), [_resolve(sub_key, code) for sub_key in sub_keys])
        for cat_key, sub_keys in _EXPENSE_PACK_SPECS[pack]
    ]


def get_starter_sources(lang: str) -> list[str]:
    """Return the starter income source names for `lang`."""
    code = lang if lang in LANGUAGES else "en"
    return [_resolve(key, code) for key in _STARTER_SOURCE_KEYS]


def pack_counts(pack: str, lang: str = "en") -> tuple[int, int]:
    """Return `(category_count, subcategory_count)` for `pack`."""
    items = get_expense_pack(pack, lang)
    return len(items), sum(len(subs) for _, subs in items)
