"""Monthly category and subcategory budget limits, progress calculations, and overspend notices."""
import logging
import sqlite3
from datetime import date
from typing import Optional

from model.database import Database, to_cents
from controller.common import ChangeNotifier, Result, format_eur, parse_amount, safe
from services.i18n import t

log = logging.getLogger("financetracker.controller")


class BudgetController:
    """Manages monthly spending limits for categories and subcategories and evaluates overspend alerts."""

    def __init__(self, db: Database, notifier: ChangeNotifier):
        self.db = db
        self.notifier = notifier

    @safe
    def set_limit(self, category_id: int, amount_text: str) -> Result:
        cents = to_cents(amount_text)
        self.db.set_category_budget(category_id, cents)
        self.notifier.notify()
        return Result.success(t("budget.msg_saved"))

    @safe
    def clear_limit(self, category_id: int) -> Result:
        self.db.clear_category_budget(category_id)
        self.notifier.notify()
        return Result.success(t("budget.msg_cleared"))

    def list_budgets(self, year_month: Optional[str] = None) -> list[dict]:
        rows = []
        for r in self.db.get_category_budgets(year_month):
            limit = r["monthly_limit_cents"]
            spent = r["spent_cents"]
            rows.append({**r, "spent": spent / 100, "limit": limit / 100,
                         "percentage": round(spent * 100 / limit, 1) if limit else 0})
        return rows

    # ---------- Subcategory limits ----------
    @safe
    def set_subcategory_limit(self, subcategory_id: int, amount_text: str) -> Result:
        self.db.set_subcategory_budget(subcategory_id, to_cents(parse_amount(amount_text)))
        self.notifier.notify()
        return Result.success(t("budget.msg_saved"))

    @safe
    def clear_subcategory_limit(self, subcategory_id: int) -> Result:
        self.db.clear_subcategory_budget(subcategory_id)
        self.notifier.notify()
        return Result.success(t("budget.msg_cleared"))

    # ---------- Status (shared spent calculation with category budgets) ----------
    @staticmethod
    def _status(item_id: int, name: str, limit: Optional[int], spent: int) -> dict:
        has_limit = limit is not None
        return {"id": item_id, "name": name, "has_limit": has_limit,
                "limit_cents": limit, "spent_cents": spent,
                "remaining_cents": max(limit - spent, 0) if has_limit else None,
                "overspend_cents": max(spent - limit, 0) if has_limit else 0,
                "ratio": spent / limit if has_limit else None}

    def get_budget_status(self, year_month: Optional[str] = None) -> list[dict]:
        """Per category: status dict + 'subcategories' (same keys). Items without limit: has_limit=False."""
        month = year_month or date.today().strftime("%Y-%m")
        cat_limits, sub_limits = self.db.get_budget_limits()
        by_cat, by_sub = self.db.get_spent_totals(month)
        result = []
        for cat in self.db.get_categories():
            item = self._status(cat["id"], cat["name"], cat_limits.get(cat["id"]),
                                by_cat.get(cat["id"], 0))
            item["subcategories"] = [
                self._status(s["id"], s["name"], sub_limits.get(s["id"]), by_sub.get(s["id"], 0))
                for s in self.db.get_subcategories(cat["id"])]
            result.append(item)
        return result

    def subcategory_limits_sum_exceeds_category(self, category_id: int) -> bool:
        """Non-blocking Settings warning: sum of subcategory limits > category limit."""
        cat_limits, sub_limits = self.db.get_budget_limits()
        limit = cat_limits.get(category_id)
        if limit is None:
            return False
        total = sum(sub_limits.get(s["id"], 0) for s in self.db.get_subcategories(category_id))
        return total > limit

    def get_overspend_notice(self, category_id: int, subcategory_id: int,
                             year_month: str) -> Optional[dict]:
        """After an interactive expense save: exact overspend of the category and/or subcategory for that
        month. None if nothing is over (or limits are not set). Never raises: it must not affect the save."""
        try:
            cat_limits, sub_limits = self.db.get_budget_limits()
            by_cat, by_sub = self.db.get_spent_totals(year_month)
            items = []
            limit = cat_limits.get(category_id)
            if limit is not None and by_cat.get(category_id, 0) > limit:
                name = next((c["name"] for c in self.db.get_categories()
                             if c["id"] == category_id), "")
                items.append({"scope": "category", "name": name,
                              "overspend_cents": by_cat[category_id] - limit})
            limit = sub_limits.get(subcategory_id)
            if limit is not None and by_sub.get(subcategory_id, 0) > limit:
                sub = self.db.get_subcategory(subcategory_id)
                items.append({"scope": "subcategory", "name": sub["name"] if sub else "",
                              "overspend_cents": by_sub[subcategory_id] - limit})
        except (sqlite3.Error, ValueError, KeyError):
            log.exception("Αποτυχία ελέγχου υπέρβασης ορίου")
            return None
        if not items:
            return None
        text = "\n".join(
            t("budget.overspend_line",
              name=i["name"],
              amount=format_eur(i["overspend_cents"] / 100))
            for i in items
        )
        return {"items": items, "text": text}
