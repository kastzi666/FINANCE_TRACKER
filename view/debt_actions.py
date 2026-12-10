"""Shared UI flow for creating, editing, or repeating a debt repayment/deposit across views:
modal dialog -> `DebtController` -> surplus/negative-balance confirmations -> toast/alert result."""
from __future__ import annotations

from datetime import date
from typing import Optional

from services.i18n import t
from view.widgets import ask_debt_repayment, call_with_confirmation, notify_result, show_message


def open_repayment_dialog(parent, app, repayment_id: Optional[int] = None, *,
                          repeat_from_id: Optional[int] = None) -> bool:
    """Open the debt repayment dialog for a new entry (`repayment_id=None`), an edit (`repayment_id`),
    or a duplicate pre-filled with today's date (`repeat_from_id`).

    Returns True only when a write succeeds; subscribed views refresh automatically via `notifier`.
    """
    initial = None
    if repayment_id is not None:
        initial = app.debt.get_repayment(repayment_id)
        if initial is None:
            show_message(parent, t("history.entry_missing_msg"), t("common.warning"), "warning")
            return False
    elif repeat_from_id is not None:
        source = app.debt.get_repayment(repeat_from_id)
        if source is None:
            show_message(parent, t("history.entry_missing_msg"), t("common.warning"), "warning")
            return False
        initial = {
            "date": date.today().isoformat(),
            "amount": source["amount"],
            "money_type": source["money_type"],
            "comment": source["comment"],
        }

    choice = ask_debt_repayment(parent, app.debt.get_repay_form_data(), initial)
    if choice is None:                                     # user cancelled dialog
        return False

    if repayment_id is None:
        def action(**confirmations):
            return app.debt.repay(**choice, **confirmations)
    else:
        def action(**confirmations):
            return app.debt.update_repayment(repayment_id, **choice, **confirmations)

    res = call_with_confirmation(parent, action)           # None = user declined a confirmation prompt
    return res is not None and notify_result(parent, res)
