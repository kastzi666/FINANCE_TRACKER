"""Controller for wallet-to-wallet transfers between tracked non-debt accounts."""
from typing import Optional

from model.database import Database, TransferFilter, NegativeBalanceConfirmationNeeded, from_cents
from controller.common import (ChangeNotifier, Result, safe, parse_amount, parse_date,
                               parse_date_range, parse_amount_range, fetch_page,
                               format_eur, format_date_gr, negative_question)
from services.i18n import t

PAGE_SIZE = 50


class TransferController:
    """Manages transfer CRUD with negative-balance confirmation and paginated transfer history."""

    def __init__(self, db: Database, notifier: ChangeNotifier):
        self.db = db
        self.notifier = notifier

    def get_form_data(self) -> dict:
        wallets = [(r["id"], r["name"]) for r in self.db.get_wallets()
                    if r["tracks_balance"] and r["role"] != "debt_source"]
        return {"wallets": wallets}

    @safe
    def save(self, date_text: str, from_wallet_id: str, to_wallet_id: str,
             amount_text: str, comment: str = "", transfer_id: Optional[int] = None,
             confirm_negative: bool = False) -> Result:
        date = parse_date(date_text)
        amount = parse_amount(amount_text)
        allow_negative = confirm_negative or self.db.get_settings()["warn_negative_balance"] != "true"
        try:
            if transfer_id is None:
                new_id = self.db.add_transfer(date, from_wallet_id, to_wallet_id, amount,
                                              comment, allow_negative)
                msg = t("transfer.msg_saved")
            else:
                self.db.update_transfer(transfer_id, date, from_wallet_id, to_wallet_id,
                                        amount, comment, allow_negative)
                new_id = transfer_id
                msg = t("transfer.msg_updated")
        except NegativeBalanceConfirmationNeeded as exc:
            return Result.needs_confirmation(negative_question(exc, "expense"), "negative")
        self.notifier.notify()
        return Result.success(msg, new_id)

    @safe
    def delete(self, transfer_id: int, confirm_negative: bool = False) -> Result:
        allow_negative = confirm_negative or self.db.get_settings()["warn_negative_balance"] != "true"
        try:
            snapshot = self.db.delete_transfer(transfer_id, allow_negative)
        except NegativeBalanceConfirmationNeeded as exc:
            return Result.needs_confirmation(negative_question(exc, "expense"), "negative")
        self.notifier.notify()
        return Result.success(t("transfer.msg_deleted"), snapshot)

    def get(self, transfer_id: int) -> Optional[dict]:
        row = self.db.get_transfer(transfer_id)
        if row is None:
            return None
        return {"id": row["id"], "date": row["date"],
                "from_wallet_id": row["from_wallet_id"],
                "to_wallet_id": row["to_wallet_id"],
                "amount": from_cents(row["amount"]), "comment": row["comment"] or ""}

    def _search_filter(self, *, text: str = "", from_wallet_id: Optional[str] = None,
                       to_wallet_id: Optional[str] = None, date_from_text: str = "",
                       date_to_text: str = "", amount_from_text: str = "",
                       amount_to_text: str = "", order_by: Optional[str] = None,
                       order_dir: str = "desc") -> TransferFilter:
        date_from, date_to = parse_date_range(date_from_text, date_to_text)
        amount_from, amount_to = parse_amount_range(amount_from_text, amount_to_text)
        return TransferFilter(text, from_wallet_id, to_wallet_id, date_from, date_to,
                              amount_from, amount_to, order_by=order_by, order_dir=order_dir)

    @safe
    def search(self, *, text: str = "", from_wallet_id: Optional[str] = None,
               to_wallet_id: Optional[str] = None, date_from_text: str = "",
               date_to_text: str = "", amount_from_text: str = "",
               amount_to_text: str = "", order_by: Optional[str] = None,
               order_dir: str = "desc", page: int = 1) -> Result:
        f = self._search_filter(
            text=text, from_wallet_id=from_wallet_id, to_wallet_id=to_wallet_id,
            date_from_text=date_from_text, date_to_text=date_to_text,
            amount_from_text=amount_from_text, amount_to_text=amount_to_text,
            order_by=order_by, order_dir=order_dir)
        rows, count, total, page, pages = fetch_page(
            lambda limit, offset: self.db.search_transfers(f, limit, offset), page, PAGE_SIZE)
        return Result.success(data={
            "rows": [{"id": r["id"], "date": format_date_gr(r["date"]),
                      "from_wallet": r["from_wallet"], "to_wallet": r["to_wallet"],
                      "amount": format_eur(from_cents(r["amount"])),
                      "comment": r["comment"] or ""}
                     for r in rows],
            "page": page, "pages": pages, "count": count,
            "total_text": format_eur(from_cents(total)), "filtered": f.is_active(),
            "has_comments": self.db.has_matching_transfer_comments(f),
        })

    @safe
    def search_all(self, **filters) -> Result:
        """Return every matching record using the same filter parser as paged history."""
        flt = self._search_filter(**filters)
        rows, _, _ = self.db.search_transfers(flt)
        return Result.success(data=[dict(row) for row in rows])
