"""Read-only statistics controller: wallet balances, category breakdowns, month comparisons, and trends."""
from __future__ import annotations

import calendar
from datetime import date, timedelta
from typing import Optional

from model.database import Database, from_cents
from controller.common import format_eur, parse_date_range
from controller.debt_controller import debt_status
from services.i18n import t


class StatsController:
    """Read-only analytics service aggregating period totals, category shares, comparisons, and balance trends."""

    def __init__(self, db: Database):
        self.db = db

    def get_months(self) -> list[str]:
        """Return `'YYYY-MM'` months with recorded transactions or repayments, newest first."""
        return self.db.get_statistics_months()

    def get_period_totals(self, date_from: Optional[str] = None,
                          date_to: Optional[str] = None) -> dict:
        where = []
        params = []
        if date_from:
            where.append("date>=?")
            params.append(date_from)
        if date_to:
            where.append("date<=?")
            params.append(date_to)
        sql = (" WHERE "+" AND ".join(where)) if where else ""
        with self.db._conn() as c:
            income = c.execute("SELECT COALESCE(SUM(amount),0) FROM income"+sql, params).fetchone()[0]
            expense = c.execute("SELECT COALESCE(SUM(amount+additional_amount),0) FROM expenses"+sql, params).fetchone()[0]
        return {
            "income_cents": income,
            "expense_cents": expense,
            "difference_cents": income - expense,
        }

    def get_month_comparison(self, month_a: str, month_b: str) -> dict:
        def breakdown(month):
            rows = self.db.get_category_breakdown(month)
            details = self.db.get_category_subcategory_breakdown(month)
            return rows, details
        rows_a, details_a = breakdown(month_a)
        rows_b, details_b = breakdown(month_b)
        names = {r["category"] for r in rows_a} | {r["category"] for r in rows_b}
        categories = []
        amounts_a = {r["category"]: int(round(r["amount"] * 100)) for r in rows_a}
        amounts_b = {r["category"]: int(round(r["amount"] * 100)) for r in rows_b}
        for name in sorted(names):
            a, b = amounts_a.get(name, 0), amounts_b.get(name, 0)
            difference = a - b
            percent = (difference * 100 / b) if b else None
            categories.append({"category": name, "amount_a_cents": a,
                               "amount_b_cents": b, "difference_cents": difference,
                               "difference_percent": percent})
        return {"categories": categories,
                "totals": {
                    "a": details_a["total_income_cents"] - details_a["total_expenses_cents"],
                    "b": details_b["total_income_cents"] - details_b["total_expenses_cents"],
                    "income_a": details_a["total_income_cents"],
                    "income_b": details_b["total_income_cents"],
                    "expense_a": details_a["total_expenses_cents"],
                    "expense_b": details_b["total_expenses_cents"],
                }}

    def get_trends(self, year_month: Optional[str] = None, date_from_text: str = "",
                   date_to_text: str = "") -> dict:
        """Return closing balances by month, selected month, or inclusive trend-only date range."""
        date_from, date_to = parse_date_range(date_from_text, date_to_text)
        first_date, last_date = self.db.get_statistics_date_bounds()
        if first_date is None or last_date is None:
            return {"has_history": False, "interval": "month", "periods": [], "balance": []}

        if date_from is None and date_to is None and year_month is None:
            rows = self.db.get_monthly_statistics()
            totals = {row["period"]: row for row in rows}
            start = date.fromisoformat(first_date).replace(day=1)
            end = date.fromisoformat(last_date).replace(day=1)
            periods, balance = [], []
            current_balance = 0
            current = start
            while current <= end:
                key = current.strftime("%Y-%m")
                row = totals.get(key, {})
                current_balance += (row.get("income_cents", 0) - row.get("expense_cents", 0)
                                    - row.get("repayment_cents", 0))
                periods.append(key)
                balance.append(from_cents(current_balance))
                current = (current.replace(year=current.year + 1, month=1)
                           if current.month == 12 else current.replace(month=current.month + 1))
            return {"has_history": True, "interval": "month", "periods": periods,
                    "balance": balance}

        if date_from is not None or date_to is not None:
            start = date.fromisoformat(date_from or first_date)
            end = date.fromisoformat(date_to or last_date)
        else:
            start = date.fromisoformat(f"{year_month}-01")
            end = start.replace(day=calendar.monthrange(start.year, start.month)[1])
            today = date.today()
            if start.year == today.year and start.month == today.month:
                end = min(end, today)

        if start > end:
            if date_from:
                end = start
            else:
                start = end

        start_text, end_text = start.isoformat(), end.isoformat()
        totals = {row["period"]: row
                  for row in self.db.get_daily_statistics(start_text, end_text)}
        current_balance = self.db.get_statistics_balance_before(start_text)
        periods, balance = [], []
        current = start
        while current <= end:
            key = current.isoformat()
            row = totals.get(key, {})
            current_balance += (row.get("income_cents", 0) - row.get("expense_cents", 0)
                                - row.get("repayment_cents", 0))
            periods.append(key)
            balance.append(from_cents(current_balance))
            current += timedelta(days=1)
        return {"has_history": True, "interval": "day", "periods": periods,
                "balance": balance}

    def get_dashboard(self, year_month: Optional[str] = None) -> dict:
        """Assemble all data required by `StatsView` & `DashboardView` (raw numbers plus formatted strings).

        Wallet and debt balances always reflect current live state; `year_month` filters only
        period income/expense totals and category breakdowns.
        """
        bal = self.db.get_balances()
        breakdown = self.db.get_category_breakdown(year_month)
        details = self.db.get_category_subcategory_breakdown(year_month)
        total_expenses_cents = details["total_expenses_cents"]
        total_income_cents = details["total_income_cents"]
        total = from_cents(total_expenses_cents)
        net = bal["net_available"]
        wallets = [{**wallet, "balance_text": format_eur(wallet["balance"])}
                   for wallet in bal["wallets"]]
        for b in breakdown:
            b["amount_text"] = format_eur(b["amount"])
            b["percent_text"] = f"{b['percent']:.1f}%".replace(".", ",")
        detail_rows = []
        for row in details["rows"]:
            amount = from_cents(row["amount_cents"])
            expense_percent = (row["amount_cents"] * 100 / total_expenses_cents
                               if total_expenses_cents else None)
            detail_rows.append({
                "category_id": row["category_id"], "category": row["category"],
                "subcategory_id": row["subcategory_id"], "subcategory": row["subcategory"],
                "amount": amount, "amount_text": format_eur(amount),
                "expense_percent": expense_percent,
                "expense_percent_text": (f"{expense_percent:.1f}%".replace(".", ",")
                                         if expense_percent is not None else "—"),
            })
        return {
            "period": year_month or t("stats.all_history"),
            "wallets": wallets,
            "debt_balance": bal["debt_balance"],
            "debt": debt_status(bal["debt_balance"]),
            "debt_amount_text": format_eur(abs(bal["debt_balance"])),
            "debt_text": t("stats.debt_balance_line", amount=format_eur(bal["debt_balance"])),
            "has_debt": bal["debt_balance"] > 0,
            "net": net, "net_text": format_eur(net),
            "net_sub": t("stats.net_sub_default"),
            "total_expenses": total, "total_text": format_eur(total),
            "total_income": from_cents(total_income_cents),
            "total_income_text": format_eur(from_cents(total_income_cents)),
            "breakdown": breakdown,       # [{category, amount, percent, amount_text, percent_text}]
            "detail_breakdown": detail_rows,
        }

    @staticmethod
    def filter_detail_rows(rows: list[dict], category_ids: Optional[set[int]] = None,
                           subcategory_ids: Optional[set[int]] = None) -> list[dict]:
        """Filter subcategory detail rows for display while preserving full-period percentage shares."""
        return [row for row in rows
                if (category_ids is None or row["category_id"] in category_ids)
                and (subcategory_ids is None or row["subcategory_id"] in subcategory_ids)]
