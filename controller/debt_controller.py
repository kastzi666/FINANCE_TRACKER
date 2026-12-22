"""Controller for internal debt tracking (borrowing from a `debt_source` wallet): debt/surplus status,
repayments/deposits, and paginated repayment history."""
from __future__ import annotations

from typing import Optional

from model.database import (Database, NegativeBalanceConfirmationNeeded, RepaymentFilter,
                            SurplusConfirmationNeeded, from_cents)
from controller.common import (ChangeNotifier, Result, safe, parse_amount, parse_date,
                               parse_date_range, parse_amount_range, fetch_page, format_eur,
                               format_date_gr,
                               negative_question, surplus_question)
from services.i18n import t

PAGE_SIZE = 50                                              # history rows per page

# Debt balance states: owing (> 0) | surplus (< 0) | settled (== 0)
KIND_DEBT, KIND_SURPLUS, KIND_CLEAR = "debt", "surplus", "clear"

def debt_status(debt: float) -> dict:
    """Build localized labels for the debt banner (`debt` in euros; negative denotes a surplus).

    Pure function (no DB access), shared by the Debt and Statistics views.
    """
    cents = round(debt * 100)
    amount_text = format_eur(abs(cents) / 100)
    if cents > 0:
        return {
            "kind": KIND_DEBT,
            "title": t("debt.kind_debt_title"),
            "amount_text": amount_text,
            "caption": t("debt.kind_debt_caption"),
            "button_text": t("debt.kind_debt_btn"),
        }
    if cents < 0:
        return {
            "kind": KIND_SURPLUS,
            "title": t("debt.kind_surplus_title"),
            "amount_text": amount_text,
            "caption": t("debt.kind_surplus_caption"),
            "button_text": t("debt.kind_surplus_btn"),
        }
    return {
        "kind": KIND_CLEAR,
        "title": t("debt.kind_debt_title"),
        "amount_text": amount_text,
        "caption": t("debt.kind_clear_caption"),
        "button_text": t("debt.kind_surplus_btn"),
    }


class DebtController:
    """Coordinates debt status queries, repayment/deposit mutations, and repayment history search."""

    def __init__(self, db: Database, notifier: ChangeNotifier):
        self.db, self.notifier = db, notifier

    # ------------------------------------------------------------------
    #  Status (debt / surplus / clear)
    # ------------------------------------------------------------------
    def get_status(self) -> dict:
        """Return localized display descriptors for the Debt strip (see `debt_status`)."""
        return debt_status(self.db.get_debt_balance())

    def get_debt_label(self) -> dict:
        """Return sidebar badge metadata (`debt` in euros; negative indicates surplus)."""
        debt = self.db.get_debt_balance()
        st = debt_status(debt)
        texts = {
            KIND_DEBT: t("debt.badge_debt", amount=st["amount_text"]),
            KIND_SURPLUS: t("debt.badge_surplus", amount=st["amount_text"]),
            KIND_CLEAR: t("debt.badge_clear"),
        }
        return {"debt": debt, "has_debt": debt > 0, "has_surplus": debt < 0,
                "kind": st["kind"], "text": texts[st["kind"]]}

    def get_repay_form_data(self) -> dict:
        """Return current debt summary and repayment-capable wallets for the repayment dialog."""
        debt = self.db.get_debt_balance()
        st = debt_status(debt)
        status_texts = {
            KIND_DEBT: t("debt.form_status_debt", amount=st["amount_text"]),
            KIND_SURPLUS: t("debt.form_status_surplus", amount=st["amount_text"]),
            KIND_CLEAR: t("debt.form_status_clear"),
        }
        return {"debt": debt, "debt_text": format_eur(max(debt, 0)), "kind": st["kind"],
                "status_text": status_texts[st["kind"]],
                "money_types": [(r["id"], r["name"]) for r in self.db.get_wallets("repayment")]}

    # ------------------------------------------------------------------
    #  Repayments & deposits
    # ------------------------------------------------------------------
    def _check_money_type(self, money_type: str) -> None:
        if money_type not in {r["id"] for r in self.db.get_wallets("repayment")}:
            raise ValueError(t("debt.err_select_wallet"))

    def _saved_message(self, money_type: str) -> str:
        """Return localized save confirmation (distinguishing repayment vs. surplus deposit)."""
        label = self.db.get_wallet_label(money_type)
        debt = self.db.get_debt_balance()
        if debt < 0:
            return t("debt.msg_saved_deposit", wallet=label, surplus=format_eur(-debt))
        return t("debt.msg_saved_repay", wallet=label)

    @safe
    def repay(self, date_text: str, amount_text: str, money_type: str, comment: str = "",
              confirm_surplus: bool = False, confirm_negative: bool = False) -> Result:
        """Record a debt repayment, requesting user confirmation on debt surplus or negative wallet balance."""
        self._check_money_type(money_type)
        amount = parse_amount(amount_text)
        date = parse_date(date_text)
        confirm_negative = (confirm_negative or
                            self.db.get_settings()["warn_negative_balance"] != "true")
        try:
            self.db.add_debt_repayment(date, amount, money_type, comment,
                                         allow_surplus=confirm_surplus, allow_negative=confirm_negative)
        except SurplusConfirmationNeeded as e:
            return Result.needs_confirmation(surplus_question(e), "surplus")
        except NegativeBalanceConfirmationNeeded as e:
            return Result.needs_confirmation(negative_question(e, "repayment"), "negative")
        self.notifier.notify()                              # refresh sidebar badge, stats, and history
        return Result.success(self._saved_message(money_type))

    @safe
    def update_repayment(self, repayment_id: int, date_text: str, amount_text: str,
                         money_type: str, comment: str = "",
                         confirm_surplus: bool = False, confirm_negative: bool = False) -> Result:
        self._check_money_type(money_type)
        amount = parse_amount(amount_text)
        date = parse_date(date_text)
        confirm_negative = (confirm_negative or
                            self.db.get_settings()["warn_negative_balance"] != "true")
        try:
            self.db.update_debt_repayment(repayment_id, date, amount, money_type, comment,
                                            allow_surplus=confirm_surplus,
                                            allow_negative=confirm_negative)
        except SurplusConfirmationNeeded as e:
            return Result.needs_confirmation(surplus_question(e), "surplus")
        except NegativeBalanceConfirmationNeeded as e:
            return Result.needs_confirmation(negative_question(e, "repayment"), "negative")
        self.notifier.notify()
        return Result.success(t("debt.msg_updated"))

    @safe
    def delete_repayment(self, repayment_id: int) -> Result:
        snapshot = self.db.delete_debt_repayment(repayment_id)
        self.notifier.notify()
        return Result.success(t("debt.msg_deleted"), snapshot)

    def get_repayment(self, repayment_id: int) -> Optional[dict]:
        """Return raw repayment values to pre-fill the edit dialog (or None if deleted)."""
        r = self.db.get_debt_repayment(repayment_id)
        if r is None:
            return None
        return {"id": r["id"], "date": r["date"], "amount": from_cents(r["amount"]),
                "money_type": r["money_type"], "comment": r["comment"] or ""}

    # ------------------------------------------------------------------
    #  History filtering & pagination
    # ------------------------------------------------------------------
    def get_filter_options(self) -> dict:
        return {"money_types": [(r["id"], r["name"]) for r in self.db.get_wallets("repayment")]}

    @staticmethod
    def _to_row(r) -> dict:
        """Format a database repayment row for Treeview display."""
        return {"id": r["id"], "date": format_date_gr(r["date"]),
                "date_iso": r["date"],
                "amount": format_eur(from_cents(r["amount"])),
                "amount_cents": r["amount"],
                "method": r["wallet_name"], "comment": r["comment"] or ""}

    def _search_filter(self, *, text: str = "", money_type: Optional[str] = None,
                       date_from_text: str = "", date_to_text: str = "", amount_from_text: str = "",
                       amount_to_text: str = "", order_by: Optional[str] = None,
                       order_dir: str = "desc") -> RepaymentFilter:
        if money_type is not None and money_type not in {
                wallet_id for wallet_id, _ in self.get_filter_options()["money_types"]}:
            raise ValueError(t("debt.err_unknown_wallet"))
        date_from, date_to = parse_date_range(date_from_text, date_to_text)
        amount_from, amount_to = parse_amount_range(amount_from_text, amount_to_text)
        return RepaymentFilter(text, money_type, date_from, date_to, amount_from, amount_to,
                               order_by=order_by, order_dir=order_dir)

    @safe
    def search(self, *, text: str = "", money_type: Optional[str] = None,
               date_from_text: str = "", date_to_text: str = "", amount_from_text: str = "",
               amount_to_text: str = "", order_by: Optional[str] = None,
               order_dir: str = "desc", page: int = 1) -> Result:
        """Return paginated repayment history in `Result.data` (`{rows, page, pages, count, total_text, filtered, has_comments}`)."""
        flt = self._search_filter(
            text=text, money_type=money_type, date_from_text=date_from_text,
            date_to_text=date_to_text, amount_from_text=amount_from_text,
            amount_to_text=amount_to_text, order_by=order_by, order_dir=order_dir)
        rows, count, total, page, pages = fetch_page(
            lambda limit, offset: self.db.search_debt_repayments(flt, limit, offset),
            page, PAGE_SIZE)
        return Result.success(data={
            "rows": [self._to_row(r) for r in rows], "page": page, "pages": pages,
            "count": count, "total_text": format_eur(from_cents(total)),
            "filtered": flt.is_active(),
            "has_comments": self.db.has_matching_repayment_comments(flt)})

    @safe
    def search_all(self, **filters) -> Result:
        """Return every matching record using the same filter parser as paged history."""
        flt = self._search_filter(**filters)
        rows, _, _ = self.db.search_debt_repayments(flt)
        return Result.success(data=[dict(row) for row in rows])
