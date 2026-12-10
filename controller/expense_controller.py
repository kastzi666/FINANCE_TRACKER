"""Expense controller: dynamic form metadata (`kind`), taxonomy CRUD, validation, and paginated search."""
from __future__ import annotations

from typing import Optional

from controller.budget_controller import BudgetController
from model.database import (Database, ExpenseFilter, NegativeBalanceConfirmationNeeded,
                            SurplusConfirmationNeeded, from_cents)
from controller.common import (ChangeNotifier, Result, safe, parse_amount, parse_date,
                               parse_quantity, format_eur, format_date_gr, parse_date_range, parse_amount_range,
                               fetch_page,
                               negative_question, surplus_question)
from services.i18n import t

PAGE_SIZE = 50                                              # history rows per page

class ExpenseController:
    """Manages expense categories/subcategories, expense CRUD with balance/budget checks, and history search."""

    def __init__(self, db: Database, notifier: ChangeNotifier):
        self.db, self.notifier = db, notifier
        self._budgets = BudgetController(db, notifier)

    # ------------------------------------------------------------------
    #  Form metadata (views build dynamic fields from subcategory "kind")
    # ------------------------------------------------------------------
    def get_form_data(self) -> dict:
        return {"categories": [(r["id"], r["name"]) for r in self.db.get_categories()],
                "payment_methods": [(r["id"], r["name"]) for r in self.db.get_wallets("expense")]}

    def get_last_defaults(self) -> dict:
        """Return the last valid expense wallet, category, and subcategory choices (with safe fallbacks)."""
        data = self.get_form_data()
        categories = data["categories"]
        wallets = data["payment_methods"]
        settings = self.db.get_settings()

        valid_wallets = {wid for wid, _ in wallets}
        saved_wallet = settings.get("last_expense_wallet", "")
        payment_method = (saved_wallet if saved_wallet in valid_wallets
                          else (wallets[0][0] if wallets else ""))

        valid_cats = {cid for cid, _ in categories}
        try:
            saved_cat = int(settings.get("last_expense_category", ""))
        except (TypeError, ValueError):
            saved_cat = None
        category_id = (saved_cat if saved_cat in valid_cats
                       else (categories[0][0] if categories else None))

        subcategory_id = None
        if category_id is not None:
            subs = self.db.get_subcategories(category_id)
            valid_subs = {s["id"] for s in subs}
            try:
                saved_sub = int(settings.get("last_expense_subcategory", ""))
            except (TypeError, ValueError):
                saved_sub = None
            subcategory_id = (saved_sub if saved_sub in valid_subs
                              else (subs[0]["id"] if subs else None))
        return {
            "payment_method": payment_method,
            "category_id": category_id,
            "subcategory_id": subcategory_id,
        }

    def get_subcategory_options(self, category_id: int) -> list[dict]:
        """Return subcategory UI descriptors derived strictly from stored database properties."""
        subs = self.db.get_subcategories(category_id)
        options = []
        for s in subs:
            options.append(self._subcategory_option(s))
        return options

    def _subcategory_option(self, row) -> dict:
        name = row["name"]
        wallet_id = row["additional_wallet_id"]
        wallet = self.db.get_wallet_label(wallet_id) if wallet_id else None
        kind = "fixed" if row["fixed_price_cents"] is not None else (
            "double" if wallet_id else "free")
        return {
            "label": name, "kind": kind, "subcategory_id": row["id"],
            "unit_price": from_cents(row["fixed_price_cents"]) if row["fixed_price_cents"] else None,
            "additional_wallet_id": wallet_id, "additional_wallet": wallet,
            "comment_hint": row["comment_hint"] or "", "group_name": row["group_name"],
        }

    # ------------------------------------------------------------------
    #  Categories & subcategories
    # ------------------------------------------------------------------
    @safe
    def add_category(self, name: str) -> Result:
        return Result.success(t("expense.msg_cat_added"), self.db.add_category(name))

    @safe
    def add_subcategory(self, category_id: Optional[int], name: str,
                        price_text: str = "") -> Result:
        """Create a subcategory (`price_text` empty -> free-form amount; otherwise fixed unit price)."""
        if category_id is None:
            raise ValueError(t("expense.err_select_cat_first"))
        price = None
        if (price_text or "").strip():
            price = parse_amount(price_text)
            if price <= 0:
                raise ValueError(t("expense.err_fixed_price_positive"))
        return Result.success(t("expense.msg_sub_added"),
                              self.db.add_subcategory(category_id, name, price))

    @safe
    def rename_category(self, category_id: Optional[int], new_name: str) -> Result:
        if category_id is None:
            raise ValueError(t("expense.err_select_cat"))
        self.db.rename_category(category_id, new_name)
        self.notifier.notify()                      # refresh history and statistics with renamed category
        return Result.success(t("expense.msg_cat_renamed"))

    @safe
    def delete_category(self, category_id: Optional[int]) -> Result:
        if category_id is None:
            raise ValueError(t("expense.err_select_cat"))
        self.db.delete_category(category_id)
        self.notifier.notify()
        return Result.success(t("expense.msg_cat_deleted"))

    @safe
    def rename_subcategory(self, sub_id: Optional[int], new_name: str) -> Result:
        if sub_id is None:
            raise ValueError(t("expense.err_select_sub"))
        self.db.rename_subcategory(sub_id, new_name)
        self.notifier.notify()
        return Result.success(t("expense.msg_sub_renamed"))

    @safe
    def edit_subcategory(self, sub_id: Optional[int], new_name: Optional[str] = None,
                         price_text: Optional[str] = None,
                         properties: Optional[dict] = None) -> Result:
        """Rename a subcategory, update its fixed unit price, and/or update behavioral properties."""
        if sub_id is None:
            raise ValueError(t("expense.err_select_sub"))
        price = None
        if price_text is not None:
            price = parse_amount(price_text)
            if price <= 0:
                raise ValueError(t("expense.err_fixed_price_positive"))
        if new_name is None and price is None and not properties:
            raise ValueError(t("expense.err_no_changes"))
        if new_name is not None or price is not None:
            self.db.update_subcategory(sub_id, new_name, price)
        if properties:
            self.db.update_subcategory_properties(sub_id, **properties)
        self.notifier.notify()
        if price is not None:
            return Result.success(
                t("expense.msg_sub_updated_with_note", note=t("expense.price_note"))
            )
        return Result.success(t("expense.msg_sub_renamed"))

    @safe
    def set_unit_prices(self, prices: dict[int, str]) -> Result:
        """Atomically update fixed unit prices for multiple subcategories (all-or-nothing)."""
        parsed = {}
        for sub_id, text in prices.items():
            value = parse_amount(text)
            if value <= 0:
                raise ValueError(t("expense.err_fixed_price_positive"))
            parsed[sub_id] = value
        self.db.update_fixed_prices(parsed)
        self.notifier.notify()
        return Result.success(
            t("expense.msg_prices_updated_with_note", note=t("expense.price_note"))
        )

    @safe
    def delete_subcategory(self, sub_id: Optional[int]) -> Result:
        if sub_id is None:
            raise ValueError(t("expense.err_select_sub"))
        self.db.delete_subcategory(sub_id)
        self.notifier.notify()
        return Result.success(t("expense.msg_sub_deleted"))

    @staticmethod
    def preview_total(unit_price: float, quantity_text: str) -> str:
        """Compute live formatted total for fixed-price quantity previews; never raises."""
        try:
            return format_eur(unit_price * parse_quantity(quantity_text))
        except ValueError:
            return format_eur(0)

    # ------------------------------------------------------------------
    #  CRUD
    # ------------------------------------------------------------------
    def _validate_method(self, method: str) -> None:
        if method not in {wallet_id for wallet_id, _ in self.get_form_data()["payment_methods"]}:
            raise ValueError(t("expense.err_select_wallet"))

    @safe
    def save_expense(self, date_text: str, category_id: Optional[int],
                     subcategory_id: Optional[int], payment_method: str, *,
                     quantity_text: str = "", amount_text: str = "",
                     additional_text: str = "", comment: str = "",
                     expense_id: Optional[int] = None, confirm_surplus: bool = False,
                     confirm_negative: bool = False, check_budgets: bool = False) -> Result:
        """Create (`expense_id=None`) or update an expense according to the subcategory's pricing mode.

        Returns `Result.needs_confirmation` if the change would trigger a negative wallet balance
        (`kind='negative'`) or a debt surplus (`kind='surplus'`), so the view can prompt and retry
        with `confirm_negative=True` / `confirm_surplus=True`.
        """
        if category_id is None or subcategory_id is None:
            raise ValueError(t("expense.err_select_cat_and_sub"))
        self._validate_method(payment_method)
        date = parse_date(date_text)
        sub = self.db.get_subcategory(subcategory_id)
        if sub is None:
            raise ValueError(t("expense.err_unknown_sub"))

        quantity, amount, additional = None, None, 0
        if sub["fixed_price_cents"] is not None:            # fixed unit price -> quantity input
            quantity = parse_quantity(quantity_text)
            if sub["additional_wallet_id"]:
                additional = parse_amount(additional_text, allow_empty=True)
        else:
            double = bool(sub["additional_wallet_id"])
            amount = parse_amount(amount_text, allow_empty=double)
            if double:
                additional = parse_amount(additional_text, allow_empty=True)
            elif amount <= 0:
                raise ValueError(t("common.err_amount_positive"))

        kwargs = dict(quantity=quantity, amount=amount, additional_amount=additional, comment=comment)
        allow_negative = (confirm_negative or
                          self.db.get_settings()["warn_negative_balance"] != "true")
        try:
            if expense_id is None:
                new_id = self.db.add_expense(date, category_id, subcategory_id, payment_method,
                                             additional_wallet_id=sub["additional_wallet_id"],
                                             allow_negative=allow_negative, **kwargs)
                self.db.set_settings({
                    "last_expense_wallet": payment_method,
                    "last_expense_category": str(category_id),
                    "last_expense_subcategory": str(subcategory_id),
                })
                msg = t("expense.msg_saved")
            else:
                self.db.update_expense(expense_id, date, category_id, subcategory_id, payment_method,
                                       allow_surplus=confirm_surplus, allow_negative=allow_negative,
                                       additional_wallet_id=sub["additional_wallet_id"],
                                       **kwargs)
                new_id, msg = expense_id, t("expense.msg_updated")
        except NegativeBalanceConfirmationNeeded as e:
            return Result.needs_confirmation(negative_question(e, "expense"), "negative")
        except SurplusConfirmationNeeded as e:
            return Result.needs_confirmation(surplus_question(e), "surplus")
        self.notifier.notify()
        result = Result.success(msg, new_id)
        if check_budgets:                                   # non-blocking notice: expense is already saved
            result.info = self._budgets.get_overspend_notice(category_id, subcategory_id, date[:7])
        return result

    @safe
    def delete(self, expense_id: int, confirm_surplus: bool = False) -> Result:
        try:
            snapshot = self.db.delete_expense(expense_id, allow_surplus=confirm_surplus)
        except SurplusConfirmationNeeded as e:
            return Result.needs_confirmation(surplus_question(e), "surplus")
        self.notifier.notify()
        return Result.success(t("expense.msg_deleted"), snapshot)

    def get(self, expense_id: int) -> Optional[dict]:
        """Return raw expense values to pre-fill the edit form (or None if deleted)."""
        r = self.db.get_expense(expense_id)
        if r is None:
            return None
        return {"id": r["id"], "date": r["date"], "category_id": r["category_id"],
                "subcategory_id": r["subcategory_id"], "payment_method": r["payment_method"],
                "quantity": r["quantity"], "amount": from_cents(r["amount"]),
                "additional_amount": from_cents(r["additional_amount"]),
                "additional_wallet_id": r["additional_wallet_id"],
                "comment": r["comment"] or ""}

    # ------------------------------------------------------------------
    #  History filtering & pagination
    # ------------------------------------------------------------------
    def get_filter_options(self) -> dict:
        return {"categories": [(r["id"], r["name"]) for r in self.db.get_categories()],
                "payment_methods": [(r["id"], r["name"]) for r in self.db.get_wallets("expense")]}

    @staticmethod
    def _to_row(r) -> dict:
        """Format a database expense row for Treeview display."""
        return {"id": r["id"], "date": format_date_gr(r["date"]),
                "category": r["category"], "subcategory": r["subcategory"],
                "quantity": r["quantity"],
                "amount": format_eur(from_cents(r["amount"])),
                "additional": format_eur(from_cents(r["additional_amount"]))
                if r["additional_amount"] else "",
                "method": r["wallet_name"],
                "comment": r["comment"] or ""}

    def _search_filter(self, *, text: str = "", category_id: Optional[int] = None,
                       payment_method: Optional[str] = None, date_from_text: str = "",
                       date_to_text: str = "", amount_from_text: str = "",
                       amount_to_text: str = "") -> ExpenseFilter:
        if payment_method is not None and payment_method not in {
                wallet_id for wallet_id, _ in self.get_form_data()["payment_methods"]}:
            raise ValueError(t("common.err_unknown_wallet"))
        date_from, date_to = parse_date_range(date_from_text, date_to_text)
        amount_from, amount_to = parse_amount_range(amount_from_text, amount_to_text)   # effective total (primary + secondary)
        return ExpenseFilter(text, category_id, payment_method, date_from, date_to,
                             amount_from, amount_to)

    @safe
    def search(self, *, text: str = "", category_id: Optional[int] = None,
               payment_method: Optional[str] = None, date_from_text: str = "",
               date_to_text: str = "", amount_from_text: str = "", amount_to_text: str = "",
               page: int = 1) -> Result:
        """Return paginated expense history in `Result.data` (`{rows, page, pages, count, total_text, filtered, has_comments}`)."""
        flt = self._search_filter(
            text=text, category_id=category_id, payment_method=payment_method,
            date_from_text=date_from_text, date_to_text=date_to_text,
            amount_from_text=amount_from_text, amount_to_text=amount_to_text)
        rows, count, total, page, pages = fetch_page(
            lambda limit, offset: self.db.search_expenses(flt, limit, offset), page, PAGE_SIZE)
        return Result.success(data={
            "rows": [self._to_row(r) for r in rows], "page": page, "pages": pages,
            "count": count, "total_text": format_eur(from_cents(total)),
            "filtered": flt.is_active(),
            "has_comments": self.db.has_matching_expense_comments(flt)})

    @safe
    def search_all(self, **filters) -> Result:
        """Return every matching record using the same filter parser as paged history."""
        flt = self._search_filter(**filters)
        rows, _, _ = self.db.search_expenses(flt)
        return Result.success(data=[dict(row) for row in rows])
