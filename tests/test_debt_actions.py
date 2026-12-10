"""Headless tests for the debt repayment UI workflow (view/debt_actions.py) and call_with_confirmation."""
from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from controller.app_controller import AppController            # noqa: E402
from controller.common import Result                            # noqa: E402
from tests.profile_fixtures import C, balance_for, seed_profile      # noqa: E402
from view import debt_actions                                 # noqa: E402
from view.widgets import popups                                 # noqa: E402

PARENT = object()                                               # dialogs are mocked; parent handle unused


def choice(amount="5", money_type=C.WALLET_PRIMARY, date="05/10/2026", comment=""):
    """Simulate the payload returned when confirming the repayment dialog."""
    return {"date_text": date, "amount_text": amount, "money_type": money_type, "comment": comment}


class TestCallWithConfirmation(unittest.TestCase):
    @staticmethod
    def question(kind):
        return Result.needs_confirmation(f"Ερώτηση {kind};", kind)

    def test_plain_result_is_returned_without_asking(self):
        with mock.patch.object(popups, "ask_confirm") as ask:
            res = popups.call_with_confirmation(PARENT, lambda **c: Result.success("ok"))
        self.assertTrue(res.ok)
        ask.assert_not_called()

    def test_failure_that_is_not_a_question_is_returned_as_is(self):
        with mock.patch.object(popups, "ask_confirm") as ask:
            res = popups.call_with_confirmation(PARENT, lambda **c: Result.fail("κακό"))
        self.assertEqual((res.ok, res.confirm, res.message), (False, False, "κακό"))
        ask.assert_not_called()

    def test_yes_runs_the_action_again_with_that_confirmation(self):
        calls = []

        def action(**c):
            calls.append(dict(c))
            return Result.success("έγινε") if c.get("confirm_surplus") else self.question("surplus")

        with mock.patch.object(popups, "ask_confirm", return_value=True) as ask:
            res = popups.call_with_confirmation(PARENT, action)
        self.assertEqual(calls, [{}, {"confirm_surplus": True}])
        self.assertTrue(res.ok)
        self.assertEqual(ask.call_args.args[1], "Ερώτηση surplus;")
        self.assertEqual(ask.call_args.kwargs["title"], popups.CONFIRM_TITLES["surplus"])

    def test_two_different_questions_are_asked_one_after_the_other(self):
        calls = []

        def action(**c):
            calls.append(dict(c))
            if not c.get("confirm_negative"):
                return self.question("negative")
            if not c.get("confirm_surplus"):
                return self.question("surplus")
            return Result.success("έγινε")

        with mock.patch.object(popups, "ask_confirm", return_value=True) as ask:
            res = popups.call_with_confirmation(PARENT, action)
        self.assertTrue(res.ok)
        self.assertEqual(ask.call_count, 2)
        self.assertEqual(calls[-1], {"confirm_negative": True, "confirm_surplus": True})
        self.assertEqual([c.kwargs["title"] for c in ask.call_args_list],
                         [popups.CONFIRM_TITLES["negative"], popups.CONFIRM_TITLES["surplus"]])

    def test_no_to_the_second_question_returns_none(self):
        def action(**c):
            return self.question("negative" if not c else "surplus")

        with mock.patch.object(popups, "ask_confirm", side_effect=[True, False]):
            self.assertIsNone(popups.call_with_confirmation(PARENT, action))

    def test_no_returns_none_and_never_runs_the_confirmed_action(self):
        calls = []

        def action(**c):
            calls.append(dict(c))
            return self.question("negative")

        with mock.patch.object(popups, "ask_confirm", return_value=False):
            self.assertIsNone(popups.call_with_confirmation(PARENT, action))
        self.assertEqual(calls, [{}])

    def test_a_question_that_repeats_after_confirmation_is_returned_not_looped(self):
        with mock.patch.object(popups, "ask_confirm", return_value=True) as ask:
            res = popups.call_with_confirmation(PARENT, lambda **c: self.question("negative"))
        self.assertTrue(res.confirm)
        self.assertEqual(ask.call_count, 1)


class FlowTestCase(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory(prefix="finance_flow_test_")
        self.addCleanup(self._tmp.cleanup)
        self.app = AppController(Path(self._tmp.name) / "test_finance.db")
        seed_profile(self.app.db)
        cat_id = next(c["id"] for c in self.app.db.get_categories()
                      if c["name"] == "Category A")
        sub_id = next(s["id"] for s in self.app.db.get_subcategories(cat_id)
                      if s["name"] == "Item 1")
        self.app.db.add_expense("2026-10-01", cat_id, sub_id, C.WALLET_CREDIT, amount=10)   # 10 € debt
        source_id = self.app.db.get_sources()[0]["id"]
        self.app.db.add_income("2026-10-01", source_id, 100, C.WALLET_PRIMARY)              # primary/secondary balances
        self.app.db.add_income("2026-10-01", source_id, 100, C.WALLET_SECONDARY)

        self.dialog = self._patch(debt_actions, "ask_debt_repayment")
        self.notify = self._patch(debt_actions, "notify_result", side_effect=lambda p, r, *a: r.ok)
        self.message = self._patch(debt_actions, "show_message")
        self.ask_confirm = self._patch(popups, "ask_confirm", return_value=True)

    def _taxi(self):
        return next((c["id"], s["id"]) for c in self.app.db.get_categories()
                    for s in self.app.db.get_subcategories(c["id"]) if s["name"] == "Item 1")

    def _patch(self, target, name, **kw):
        p = mock.patch.object(target, name, **kw)
        self.addCleanup(p.stop)
        return p.start()

    def debt(self) -> float:
        return self.app.db.get_debt_balance()

    def repayments(self) -> int:
        return self.app.debt.search().data["count"]


class TestOpenRepaymentDialog(FlowTestCase):
    def test_cancelled_dialog_saves_nothing(self):
        self.dialog.return_value = None
        self.assertFalse(debt_actions.open_repayment_dialog(PARENT, self.app))
        self.assertEqual(self.repayments(), 0)
        self.notify.assert_not_called()

    def test_dialog_gets_the_form_data_and_no_initial_for_a_new_repayment(self):
        self.dialog.return_value = None
        debt_actions.open_repayment_dialog(PARENT, self.app)
        _, info, initial = self.dialog.call_args.args
        self.assertEqual(info["kind"], "debt")
        self.assertIsNone(initial)

    def test_normal_repayment_is_saved_without_a_question(self):
        self.dialog.return_value = choice("4")
        self.assertTrue(debt_actions.open_repayment_dialog(PARENT, self.app))
        self.assertEqual(self.debt(), 6.0)
        self.ask_confirm.assert_not_called()

    def test_above_the_debt_asks_and_yes_creates_a_surplus(self):
        self.dialog.return_value = choice("15")
        self.assertTrue(debt_actions.open_repayment_dialog(PARENT, self.app))
        self.ask_confirm.assert_called_once()
        self.assertEqual(self.debt(), -5.0)

    def test_overdrawing_the_card_asks_the_negative_question_too(self):
        self.dialog.return_value = choice("150", C.WALLET_SECONDARY)         # debt 10, balance 100: surplus AND negative balance
        self.assertTrue(debt_actions.open_repayment_dialog(PARENT, self.app))
        self.assertEqual(self.ask_confirm.call_count, 2)
        questions = [c.args[1] for c in self.ask_confirm.call_args_list]
        self.assertIn("πλεόνασμα", questions[0])
        self.assertIn("Account B", questions[1])
        self.assertEqual(balance_for(self.app.db, C.WALLET_SECONDARY), -50.0)

    def test_no_to_the_second_question_saves_nothing(self):
        self.ask_confirm.side_effect = [True, False]
        self.dialog.return_value = choice("150", C.WALLET_SECONDARY)
        self.assertFalse(debt_actions.open_repayment_dialog(PARENT, self.app))
        self.assertEqual((self.debt(), self.repayments()), (10.0, 0))

    def test_negative_only_asks_once(self):
        self.dialog.return_value = choice("9", C.WALLET_SECONDARY)
        self.app.db.add_expense("2026-10-02", *self._taxi(), C.WALLET_SECONDARY, amount=95)    # balance left: 5
        self.assertTrue(debt_actions.open_repayment_dialog(PARENT, self.app))
        self.assertEqual(self.ask_confirm.call_count, 1)
        self.assertIn("Account B", self.ask_confirm.call_args.args[1])

    def test_above_the_debt_and_no_saves_nothing_and_shows_no_error(self):
        self.ask_confirm.return_value = False
        self.dialog.return_value = choice("15")
        self.assertFalse(debt_actions.open_repayment_dialog(PARENT, self.app))
        self.assertEqual((self.debt(), self.repayments()), (10.0, 0))
        self.notify.assert_not_called()

    def test_invalid_input_goes_to_notify_result_as_an_error(self):
        self.dialog.return_value = choice("abc")
        self.assertFalse(debt_actions.open_repayment_dialog(PARENT, self.app))
        self.notify.assert_called_once()
        self.assertFalse(self.notify.call_args.args[1].ok)
        self.ask_confirm.assert_not_called()

    def test_edit_prefills_the_dialog_and_updates_the_same_row(self):
        self.assertTrue(self.app.debt.repay("01/10/2026", "4", C.WALLET_PRIMARY, "παλιό").ok)
        rid = self.app.debt.search().data["rows"][0]["id"]
        self.dialog.return_value = choice("6", C.WALLET_SECONDARY, "02/10/2026", "νέο")
        self.assertTrue(debt_actions.open_repayment_dialog(PARENT, self.app, rid))
        initial = self.dialog.call_args.args[2]
        self.assertEqual((initial["amount"], initial["comment"]), (4.0, "παλιό"))
        self.assertEqual(self.repayments(), 1)
        data = self.app.debt.get_repayment(rid)
        self.assertEqual((data["amount"], data["money_type"], data["comment"]), (6.0, C.WALLET_SECONDARY, "νέο"))

    def test_edit_of_a_missing_row_shows_a_message_and_never_opens_the_dialog(self):
        self.assertFalse(debt_actions.open_repayment_dialog(PARENT, self.app, 9999))
        self.message.assert_called_once()
        self.dialog.assert_not_called()

    def test_repeat_prefills_today_amount_wallet_comment_and_creates_new_row(self):
        from datetime import date

        self.assertTrue(self.app.debt.repay("01/10/2026", "4", C.WALLET_PRIMARY, "δόση 1").ok)
        rid = self.app.debt.search().data["rows"][0]["id"]
        self.dialog.return_value = choice("4", C.WALLET_PRIMARY, date.today().strftime("%d/%m/%Y"), "δόση 1")

        self.assertTrue(debt_actions.open_repayment_dialog(PARENT, self.app, repeat_from_id=rid))

        initial = self.dialog.call_args.args[2]
        self.assertNotIn("id", initial)
        self.assertEqual(initial["date"], date.today().isoformat())
        self.assertEqual((initial["amount"], initial["money_type"], initial["comment"]),
                         (4.0, C.WALLET_PRIMARY, "δόση 1"))
        self.assertEqual(self.repayments(), 2)
        self.assertEqual(self.debt(), 2.0)

    def test_repeat_of_a_missing_row_shows_a_message_and_never_opens_the_dialog(self):
        self.assertFalse(debt_actions.open_repayment_dialog(PARENT, self.app, repeat_from_id=9999))
        self.message.assert_called_once()
        self.dialog.assert_not_called()


if __name__ == "__main__":
    unittest.main(verbosity=2)
