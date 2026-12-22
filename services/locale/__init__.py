"""Explicit registry of bilingual string tables (bundled cleanly by PyInstaller)."""
from __future__ import annotations

from services.locale import (
    common,
    dashboard,
    dialogs,
    export,
    model_msgs,
    nav,
    onboarding,
    settings,
    startup,
    stats_debt,
    transactions,
)

MODULES = (
    common,
    nav,
    export,
    settings,
    dashboard,
    transactions,
    stats_debt,
    model_msgs,
    dialogs,
    startup,
    onboarding,
)


def build_catalog() -> dict[str, tuple[str, str]]:
    catalog: dict[str, tuple[str, str]] = {}
    for mod in MODULES:
        for key, pair in mod.STRINGS.items():
            if key in catalog:
                raise RuntimeError(f"Duplicate i18n key across locale modules: {key!r}")
            catalog[key] = pair
    return catalog


CATALOG: dict[str, tuple[str, str]] = build_catalog()
