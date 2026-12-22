"""Controller for application preferences, wallet definitions/presets, icons, and balance reconciliation."""
from __future__ import annotations

from pathlib import Path
import tempfile

from controller.common import ChangeNotifier, Result, safe, format_eur
from model import constants as C
from model.database import Database, from_cents, to_cents
from services.currency import CURRENCIES, DEFAULT_CURRENCY
from services.i18n import LANGUAGES, t


class SettingsController:
    """Validates and persists user preferences, wallet configurations, custom icons, and opening balances."""

    def __init__(self, db: Database, notifier: ChangeNotifier):
        self.db, self.notifier = db, notifier

    def get_preferences(self) -> dict[str, str]:
        return self.db.get_settings()

    def get_sidebar_collapsed(self) -> bool:
        return self.db.get_settings().get("sidebar_collapsed", "false") == "true"

    def set_sidebar_collapsed(self, collapsed: bool) -> None:
        self.db.set_settings({"sidebar_collapsed": "true" if collapsed else "false"})   # no notify: no refresh needed

    def get_wallets(self) -> list[dict]:
        return [dict(row) for row in self.db.get_wallets()]

    def get_wallets_with_balances(self) -> list[dict]:
        """Return all wallet definitions enriched with their live float balance."""
        wallets = self.get_wallets()
        balances = {wallet["id"]: wallet["balance"]
                    for wallet in self.db.get_balances()["wallets"]}
        return [{**wallet, "balance": balances.get(wallet["id"], 0)}
                for wallet in wallets]

    def get_wallet_preset(self, wallet: dict) -> str:
        role = C.ROLE_DEBT_SOURCE if wallet.get("role") == C.ROLE_DEBT_SOURCE else "balance"
        flags = (int(wallet.get("can_receive_income", 0)),
                 int(wallet.get("can_pay_expenses", 0)),
                 int(wallet.get("can_repay_debt", 0)),
                 int(wallet.get("tracks_balance", 0)),
                 int(wallet.get("expense_reduces_balance", 0)),
                 int(wallet.get("included_in_net", 0)),
                 role)
        for code, preset in C.WALLET_PRESETS.items():
            if tuple(flags) == tuple(preset):
                return code
        return C.WALLET_PRESET_CUSTOM

    def detect_wallet_preset(self, flags: dict) -> str:
        role = C.ROLE_DEBT_SOURCE if flags.get("debt_source") else "balance"
        values = (int(bool(flags.get("can_receive_income"))),
                  int(bool(flags.get("can_pay_expenses"))),
                  int(bool(flags.get("can_repay_debt"))),
                  int(bool(flags.get("tracks_balance"))),
                  int(bool(flags.get("expense_reduces_balance"))),
                  int(bool(flags.get("included_in_net"))),
                  role)
        for code, preset in C.WALLET_PRESETS.items():
            if tuple(values) == tuple(preset):
                return code
        return C.WALLET_PRESET_CUSTOM

    @safe
    def save_preferences(self, values: dict[str, str]) -> Result:
        allowed_tabs = {"dashboard", "income", "expenses", "transfers", "stats", "debt", "settings"}
        if values.get("theme") not in {"dark", "light"}:
            raise ValueError(t("settings.err_invalid_theme"))
        current_settings = self.db.get_settings()
        current_lang = current_settings.get("language", "en")
        language = values.get("language", current_lang)
        if language not in LANGUAGES:
            raise ValueError(t("settings.err_invalid_language"))
        current_currency = current_settings.get("currency", DEFAULT_CURRENCY)
        currency_code = values.get("currency", current_currency)
        if currency_code not in CURRENCIES:
            raise ValueError(t("settings.err_invalid_currency"))
        if values.get("initial_tab") not in allowed_tabs:
            raise ValueError(t("settings.err_invalid_tab"))
        try:
            retention = int(values.get("backup_retention", ""))
        except (TypeError, ValueError):
            raise ValueError(t("settings.err_invalid_retention")) from None
        if not 1 <= retention <= 365:
            raise ValueError(t("settings.err_invalid_retention"))
        normalized = {
            "language": language,
            "currency": currency_code,
            "theme": values["theme"],
            "initial_tab": values["initial_tab"],
            "auto_backup": "true" if values.get("auto_backup") == "true" else "false",
            "backup_retention": str(retention),
            "warn_negative_balance": ("true" if values.get("warn_negative_balance") == "true"
                                      else "false"),
        }
        self.db.set_settings(normalized)
        self.notifier.notify()
        return Result.success(t("settings.msg_preferences_saved"))

    @safe
    def set_backup_dir(self, path_or_empty: str | Path) -> Result:
        """Validate and persist `backup_dir` (empty string resets to the default `<data_dir>/backups`).

        Writes only `backup_dir` so it never interferes with `save_preferences`.
        """
        raw = "" if path_or_empty is None else str(path_or_empty).strip()
        if not raw:
            self.db.set_settings({"backup_dir": ""})
            self.notifier.notify()
            return Result.success(t("settings.msg_backup_dir_reset"), "")
        target = Path(raw)
        if not target.is_absolute() or not target.is_dir():
            raise ValueError(t("settings.err_backup_dir_invalid"))
        try:
            with tempfile.NamedTemporaryFile(dir=target, prefix=".ft_write_test_", delete=True):
                pass
        except OSError:
            raise ValueError(t("settings.err_backup_dir_unwritable")) from None
        resolved = str(target)
        self.db.set_settings({"backup_dir": resolved})
        self.notifier.notify()
        return Result.success(t("settings.msg_backup_dir_saved"), resolved)

    @safe
    def save_wallet(self, wallet_id: str | None, name: str, values: dict) -> Result:
        role = C.ROLE_DEBT_SOURCE if values.get("debt_source") else C.ROLE_BALANCE
        flags = {
            "can_receive_income": bool(values.get("can_receive_income")),
            "can_pay_expenses": bool(values.get("can_pay_expenses")),
            "can_repay_debt": bool(values.get("can_repay_debt")),
            "tracks_balance": bool(values.get("tracks_balance")),
            "expense_reduces_balance": bool(values.get("expense_reduces_balance")),
            "included_in_net": bool(values.get("included_in_net")),
            "role": role,
        }
        if "opening_balance" in values:
            from model.database import to_cents
            flags["opening_balance_cents"] = to_cents(values["opening_balance"])
        if wallet_id is None:
            wallet_id = self.db.add_wallet(name, **flags)
            message = t("settings.msg_wallet_added")
        else:
            self.db.update_wallet(wallet_id, name=name, **flags)
            message = t("settings.msg_wallet_updated")
        self.notifier.notify()
        return Result.success(message, wallet_id)

    @safe
    def delete_wallet(self, wallet_id: str | None) -> Result:
        if not wallet_id:
            raise ValueError(t("settings.err_select_wallet"))
        self.db.delete_wallet(wallet_id)
        self.notifier.notify()
        return Result.success(t("settings.msg_wallet_deleted"))

    @safe
    def save_wallet_icon(self, wallet_id: str, source_path: str) -> Result:
        if not wallet_id:
            raise ValueError(t("settings.err_select_wallet_first"))
        from services.resources import save_wallet_icon
        save_wallet_icon(self.db.db_path, wallet_id, Path(source_path))
        self.notifier.notify()
        return Result.success(t("settings.msg_icon_saved"))

    @safe
    def remove_wallet_icon(self, wallet_id: str) -> Result:
        if not wallet_id:
            raise ValueError(t("settings.err_select_wallet_first"))
        from services.resources import remove_wallet_icon
        remove_wallet_icon(self.db.db_path, wallet_id)
        self.notifier.notify()
        return Result.success(t("settings.msg_icon_removed"))

    @safe
    def correct_wallet_balance(self, wallet_id: str, actual_balance: str) -> Result:
        corrected = self.db.correct_opening_balance(wallet_id, to_cents(actual_balance))
        self.notifier.notify()
        return Result.success(
            t("settings.correct_summary",
              current=format_eur(from_cents(corrected["current_cents"])),
              new=format_eur(from_cents(corrected["new_cents"])),
              diff=format_eur(from_cents(corrected["difference_cents"]))),
            corrected)
