"""Tk-free onboarding controller: first-run gating and idempotent application of starter plans."""
from __future__ import annotations

from decimal import InvalidOperation

from controller.common import ChangeNotifier, Result, safe
from model import constants as C
from model.database import Database, to_cents
from services.currency import CURRENCIES, DEFAULT_CURRENCY
from services.i18n import LANGUAGES, get_language, t
from services.starter_packs import (
    PACK_NONE,
    VALID_PACKS,
    get_expense_pack,
    get_starter_sources,
)


def should_show_onboarding(app) -> bool:
    """Return True only when `onboarding_done != 'true'` and the database has no user data yet."""
    onboarding = getattr(app, "onboarding", None)
    if onboarding is not None and hasattr(onboarding, "should_show"):
        return bool(onboarding.should_show())
    prefs = app.settings.get_preferences()
    if prefs.get("onboarding_done") == "true":
        return False
    return not app.db.has_user_data()


class OnboardingController:
    """Validates and idempotently applies onboarding wizard choices to the database."""

    def __init__(self, db: Database, notifier: ChangeNotifier):
        self.db = db
        self.notifier = notifier

    def should_show(self) -> bool:
        """Return True when onboarding has not been completed and the database has no user data."""
        prefs = self.db.get_settings()
        if prefs.get("onboarding_done") == "true":
            return False
        return not self.db.has_user_data()

    @safe
    def mark_done(self) -> Result:
        """Persist `onboarding_done = 'true'` so the wizard is not auto-shown again."""
        self.db.set_settings({"onboarding_done": "true"})
        return Result.success(t("onboarding.msg_completed"), True)

    @staticmethod
    def _preset_flags(preset_code: str) -> dict:
        """Convert a `WALLET_PRESETS` tuple into keyword arguments accepted by `Database.add_wallet`."""
        if preset_code not in C.WALLET_PRESETS:
            raise ValueError(t("onboarding.err_invalid_preset"))
        can_inc, can_exp, can_rep, tracks, reduces, in_net, role = C.WALLET_PRESETS[preset_code]
        return {
            "can_receive_income": bool(can_inc),
            "can_pay_expenses": bool(can_exp),
            "can_repay_debt": bool(can_rep),
            "tracks_balance": bool(tracks),
            "expense_reduces_balance": bool(reduces),
            "included_in_net": bool(in_net),
            "role": role,
        }

    @safe
    def apply(self, plan: dict) -> Result:
        """Validate `plan` up front, then idempotently create accounts, categories, and sources.

        Existing items (matched case-insensitively) are skipped rather than failing, so re-running
        the wizard from Settings is safe and reports both `created` and `skipped` counts.
        """
        current = self.db.get_settings()
        language = plan.get("language", current.get("language", "en"))
        if language not in LANGUAGES:
            raise ValueError(t("settings.err_invalid_language"))
        currency_code = plan.get("currency", current.get("currency", DEFAULT_CURRENCY))
        if currency_code not in CURRENCIES:
            raise ValueError(t("settings.err_invalid_currency"))

        pack = plan.get("category_pack", PACK_NONE)
        if pack not in VALID_PACKS:
            raise ValueError(t("onboarding.err_invalid_pack"))
        pack_lang = plan.get("pack_language", language)
        if pack_lang not in LANGUAGES:
            pack_lang = get_language()

        # --- Up-front validation before any write ---
        validated_accounts: list[tuple[str, dict, int]] = []
        seen_accounts: set[str] = set()
        for raw_acc in plan.get("accounts") or []:
            name = str(raw_acc.get("name", "")).strip()
            if not name:
                raise ValueError(t("onboarding.err_empty_account"))
            key = name.casefold()
            if key in seen_accounts:
                raise ValueError(t("onboarding.err_duplicate_account"))
            seen_accounts.add(key)

            preset = raw_acc.get("preset", C.WALLET_PRESET_STANDARD)
            flags = self._preset_flags(preset)

            raw_opening = raw_acc.get("opening_balance", "")
            raw_text = "" if raw_opening is None else str(raw_opening).strip()
            if raw_text:
                try:
                    opening_cents = to_cents(raw_text)
                except (ValueError, InvalidOperation):
                    raise ValueError(t("onboarding.err_invalid_opening", name=name)) from None
            else:
                opening_cents = 0
            validated_accounts.append((name, flags, opening_cents))

        categories_plan = get_expense_pack(pack, pack_lang)
        # Verify global case-insensitive uniqueness of subcategory names inside the plan itself.
        seen_subs: set[str] = set()
        for _cat_name, sub_names in categories_plan:
            for sub_name in sub_names:
                sub_key = sub_name.strip().casefold()
                if sub_key in seen_subs:
                    raise ValueError(f"Duplicate subcategory name in pack: {sub_name!r}")
                seen_subs.add(sub_key)

        include_sources = bool(plan.get("include_sources", False))
        sources_plan = get_starter_sources(pack_lang) if include_sources else []

        # --- Apply preferences ---
        lang_changed = language != current.get("language")
        curr_changed = currency_code != current.get("currency")
        self.db.set_settings({
            "language": language,
            "currency": currency_code,
            "onboarding_done": "true",
        })

        created = {"wallets": 0, "categories": 0, "subcategories": 0, "sources": 0}
        skipped = {"wallets": 0, "categories": 0, "subcategories": 0, "sources": 0}

        # --- Apply accounts (skip existing case-insensitively) ---
        existing_wallets = {r["name"].strip().casefold() for r in self.db.get_wallets()}
        for name, flags, opening_cents in validated_accounts:
            if name.casefold() in existing_wallets:
                skipped["wallets"] += 1
                continue
            self.db.add_wallet(name, opening_balance_cents=opening_cents, **flags)
            existing_wallets.add(name.casefold())
            created["wallets"] += 1

        # --- Apply categories & subcategories (free-amount, no fixed price) ---
        existing_cats = {
            r["name"].strip().casefold(): r["id"] for r in self.db.get_categories()
        }
        existing_subs = {
            r["name"].strip().casefold() for r in self.db.get_all_subcategories()
        }
        for cat_name, sub_names in categories_plan:
            cat_key = cat_name.strip().casefold()
            if cat_key in existing_cats:
                cat_id = existing_cats[cat_key]
                skipped["categories"] += 1
            else:
                cat_id = self.db.add_category(cat_name)
                existing_cats[cat_key] = cat_id
                created["categories"] += 1

            for sub_name in sub_names:
                sub_key = sub_name.strip().casefold()
                if sub_key in existing_subs:
                    skipped["subcategories"] += 1
                    continue
                self.db.add_subcategory(cat_id, sub_name)
                existing_subs.add(sub_key)
                created["subcategories"] += 1

        # --- Apply income sources ---
        existing_sources = {r["name"].strip().casefold() for r in self.db.get_sources()}
        for src_name in sources_plan:
            src_key = src_name.strip().casefold()
            if src_key in existing_sources:
                skipped["sources"] += 1
                continue
            self.db.add_source(src_name)
            existing_sources.add(src_key)
            created["sources"] += 1

        self.notifier.notify()
        total_created = sum(created.values())
        total_skipped = sum(skipped.values())
        msg = (
            t("onboarding.msg_completed_counts", created=total_created, skipped=total_skipped)
            if total_skipped > 0
            else t("onboarding.msg_completed")
        )
        return Result.success(
            msg,
            {
                "created": created,
                "skipped": skipped,
                "language": language,
                "currency": currency_code,
                "language_changed": lang_changed,
                "currency_changed": curr_changed,
            },
        )
