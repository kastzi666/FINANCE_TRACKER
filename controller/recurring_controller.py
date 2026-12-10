"""Controller for recurring income/expense rules, due-entry generation, and cashflow projections."""
from datetime import date
from typing import Optional

from model.database import Database, from_cents, next_occurrence, to_cents
from controller.common import ChangeNotifier, Result, format_eur, parse_date, safe
from services.i18n import t


class RecurringController:
    """Manages recurring rule CRUD, due occurrence generation, and upcoming net-balance previews."""

    def __init__(self, db: Database, notifier: ChangeNotifier):
        self.db = db
        self.notifier = notifier

    @safe
    def save(self, rule_id: Optional[int], data: dict) -> Result:
        start = parse_date(str(data["start_date"]))
        end = parse_date(str(data["end_date"])) if data.get("end_date") else None
        if end and end < start:
            raise ValueError(t("rec.err_end_before_start"))
        normalized = dict(data)
        normalized["start_date"] = start
        normalized["end_date"] = end
        normalized["next_due_date"] = normalized.get("next_due_date") or start
        if normalized.get("amount") is not None:
            normalized["amount"] = to_cents(normalized["amount"])
        normalized["additional_amount"] = to_cents(normalized.get("additional_amount") or 0)
        if rule_id is None:
            new_id = self.db.add_recurring(normalized)
            msg = t("rec.msg_created")
        else:
            self.db.update_recurring(rule_id, normalized)
            new_id = rule_id
            msg = t("rec.msg_updated")
        self.notifier.notify()
        return Result.success(msg, new_id)

    @safe
    def delete(self, rule_id: int) -> Result:
        self.db.delete_recurring(rule_id)
        self.notifier.notify()
        return Result.success(t("rec.msg_deleted"))

    @safe
    def set_active(self, rule_id: int, active: bool) -> Result:
        self.db.set_recurring_active(rule_id, active)
        self.notifier.notify()
        return Result.success(t("rec.msg_activated") if active else t("rec.msg_paused"))

    @safe
    def generate_due(self) -> Result:
        count = self.db.generate_due()
        if count:
            self.notifier.notify()
            return Result.success(t("rec.msg_generated"), count)
        return Result.success(t("rec.msg_none_due"), 0)

    def list_rules(self) -> list[dict]:
        return [dict(r) for r in self.db.get_recurring()]

    def upcoming(self, days: int = 14, today: Optional[str] = None) -> dict:
        data = self.db.get_upcoming_recurring(days=days, today=today)
        data["current_net_text"] = format_eur(from_cents(data["current_net_cents"]))
        data["projected_net_text"] = format_eur(from_cents(data["projected_net_cents"]))
        data["net_delta_text"] = format_eur(from_cents(data["net_delta_cents"]))
        return data

    @staticmethod
    def next_monthly(start_iso: str, current: date) -> date:
        return next_occurrence(current, date.fromisoformat(start_iso), "monthly")
