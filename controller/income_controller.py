"""Income controller: source CRUD, validation, negative-balance guards on edit/delete, and paginated history."""
from __future__ import annotations

from typing import Optional

from model.database import Database, IncomeFilter, NegativeBalanceConfirmationNeeded, from_cents
from controller.common import (ChangeNotifier, Result, safe, parse_amount, parse_date,
                               parse_date_range, parse_amount_range, fetch_page, format_eur,
                               format_date_gr, negative_question)
from services.i18n import t

PAGE_SIZE = 50                                              # history rows per page

class IncomeController:
    """Manages income sources, income CRUD, and paginated income history search."""

    def __init__(self, db: Database, notifier: ChangeNotifier):
        self.db, self.notifier = db, notifier

    # --- Form metadata ---
    def get_form_data(self) -> dict:
        return {"sources": [(r["id"], r["name"]) for r in self.db.get_sources()],
                "money_types": [(r["id"], r["name"]) for r in self.db.get_wallets("income")]}

    def get_last_defaults(self) -> dict:
        """Return the last valid income wallet and source choices (with safe fallbacks)."""
        data = self.get_form_data()
        sources = data["sources"]
        wallets = data["money_types"]
        settings = self.db.get_settings()

        valid_wallets = {wid for wid, _ in wallets}
        saved_wallet = settings.get("last_income_wallet", "")
        money_type = (saved_wallet if saved_wallet in valid_wallets
                      else (wallets[0][0] if wallets else ""))

        valid_sources = {sid for sid, _ in sources}
        saved_source_raw = settings.get("last_income_source", "")
        try:
            saved_source = int(saved_source_raw)
        except (TypeError, ValueError):
            saved_source = None
        source_id = (saved_source if saved_source in valid_sources
                     else (sources[0][0] if sources else None))
        return {"money_type": money_type, "source_id": source_id}

    # --- Sources (adding a source does not emit notify: the view reloads its own dropdown) ---
    @safe
    def add_source(self, name: str) -> Result:
        return Result.success(t("income.msg_source_added"), self.db.add_source(name))

    @safe
    def rename_source(self, source_id: Optional[int], new_name: str) -> Result:
        if source_id is None:
            raise ValueError(t("income.err_select_source"))
        self.db.rename_source(source_id, new_name)
        self.notifier.notify()                              # refresh history rows displaying the source name
        return Result.success(t("income.msg_source_renamed"))

    @safe
    def delete_source(self, source_id: Optional[int]) -> Result:
        if source_id is None:
            raise ValueError(t("income.err_select_source"))
        self.db.delete_source(source_id)
        self.notifier.notify()
        return Result.success(t("income.msg_source_deleted"))

    # --- CRUD ---
    @safe
    def save(self, date_text: str, source_id: Optional[int], amount_text: str,
             money_type: str, income_id: Optional[int] = None,
             confirm_negative: bool = False) -> Result:
        """Create (`income_id=None`) or update an income record after validation.

        Returns `Result.needs_confirmation` (`kind='negative'`) if reducing/moving an existing
        income record would drive a wallet balance negative.
        """
        if source_id is None:
            raise ValueError(t("income.err_select_source"))
        if money_type not in {wallet_id for wallet_id, _ in self.get_form_data()["money_types"]}:
            raise ValueError(t("income.err_select_wallet"))
        date = parse_date(date_text)
        amount = parse_amount(amount_text)
        if amount <= 0:
            raise ValueError(t("common.err_amount_positive"))
        allow_negative = (confirm_negative or
                          self.db.get_settings()["warn_negative_balance"] != "true")
        if income_id is None:
            new_id = self.db.add_income(date, source_id, amount, money_type)
            self.db.set_settings({
                "last_income_wallet": money_type,
                "last_income_source": str(source_id),
            })
            msg = t("income.msg_saved")
        else:
            try:
                self.db.update_income(income_id, date, source_id, amount, money_type,
                                      allow_negative=allow_negative)
            except NegativeBalanceConfirmationNeeded as e:
                return Result.needs_confirmation(negative_question(e, "income"), "negative")
            new_id, msg = income_id, t("income.msg_updated")
        self.notifier.notify()
        return Result.success(msg, new_id)

    @safe
    def delete(self, income_id: int, confirm_negative: bool = False) -> Result:
        try:
            snapshot = self.db.delete_income(
                income_id, allow_negative=(confirm_negative or
                                           self.db.get_settings()["warn_negative_balance"] != "true"))
        except NegativeBalanceConfirmationNeeded as e:       # deleting income would leave wallet negative
            return Result.needs_confirmation(negative_question(e, "income"), "negative")
        self.notifier.notify()
        return Result.success(t("income.msg_deleted"), snapshot)

    def get(self, income_id: int) -> Optional[dict]:
        """Return raw income values to pre-fill the edit form (or None if deleted)."""
        r = self.db.get_income_row(income_id)
        if r is None:
            return None
        return {"id": r["id"], "date": r["date"], "source_id": r["source_id"],
                "amount": from_cents(r["amount"]), "money_type": r["money_type"]}

    @staticmethod
    def _to_row(r) -> dict:
        """Format a database income row for Treeview display."""
        return {"id": r["id"], "date": format_date_gr(r["date"]), "source": r["source"],
                "amount": format_eur(from_cents(r["amount"])),
                "money_type": r["wallet_name"]}

    def _search_filter(self, *, text: str = "", source_id: Optional[int] = None,
                       money_type: Optional[str] = None, date_from_text: str = "",
                       date_to_text: str = "", amount_from_text: str = "",
                       amount_to_text: str = "", order_by: Optional[str] = None,
                       order_dir: str = "desc") -> IncomeFilter:
        if money_type is not None and money_type not in {
                wallet_id for wallet_id, _ in self.get_form_data()["money_types"]}:
            raise ValueError(t("common.err_unknown_wallet"))
        date_from, date_to = parse_date_range(date_from_text, date_to_text)
        amount_from, amount_to = parse_amount_range(amount_from_text, amount_to_text)
        return IncomeFilter(text, source_id, money_type, date_from, date_to,
                            amount_from, amount_to, order_by=order_by, order_dir=order_dir)

    @safe
    def search(self, *, text: str = "", source_id: Optional[int] = None,
               money_type: Optional[str] = None, date_from_text: str = "",
               date_to_text: str = "", amount_from_text: str = "", amount_to_text: str = "",
               order_by: Optional[str] = None, order_dir: str = "desc",
               page: int = 1) -> Result:
        """Return paginated income history in `Result.data` (`{rows, page, pages, count, total_text, filtered}`)."""
        flt = self._search_filter(
            text=text, source_id=source_id, money_type=money_type,
            date_from_text=date_from_text, date_to_text=date_to_text,
            amount_from_text=amount_from_text, amount_to_text=amount_to_text,
            order_by=order_by, order_dir=order_dir)
        rows, count, total, page, pages = fetch_page(
            lambda limit, offset: self.db.search_income(flt, limit, offset), page, PAGE_SIZE)
        return Result.success(data={
            "rows": [self._to_row(r) for r in rows], "page": page, "pages": pages,
            "count": count, "total_text": format_eur(from_cents(total)),
            "filtered": flt.is_active()})

    @safe
    def search_all(self, **filters) -> Result:
        """Return every matching record using the same filter parser as paged history."""
        flt = self._search_filter(**filters)
        rows, _, _ = self.db.search_income(flt)
        return Result.success(data=[dict(row) for row in rows])
