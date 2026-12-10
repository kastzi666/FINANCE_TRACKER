"""Unit tests for controller parsing, formatting, pagination, and @safe helpers (controller/common.py)."""
from __future__ import annotations

import sqlite3
import sys
import unittest
from decimal import Decimal
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from controller.common import (ChangeNotifier, fetch_page, format_date_gr, format_eur,   # noqa: E402
                               parse_amount, parse_amount_range, parse_date, parse_date_range,
                               parse_quantity, safe)


class TestParseAmount(unittest.TestCase):
    def test_accepts_comma_dot_and_euro_sign(self):
        for text in ("7,50", "7.50", " 7,5 € ", "€7.50"):
            with self.subTest(text=text):
                self.assertEqual(parse_amount(text), Decimal("7.5"))

    def test_empty_needs_explicit_permission(self):
        for text in ("", "   ", None):
            with self.subTest(text=text):
                with self.assertRaises(ValueError):
                    parse_amount(text)
        self.assertEqual(parse_amount("  ", allow_empty=True), Decimal(0))

    def test_rejects_negative_and_garbage(self):
        for text in ("-1", "abc", "1,2,3", "7,5€€x"):
            with self.subTest(text=text):
                with self.assertRaises(ValueError):
                    parse_amount(text)

    def test_rejects_nan_and_infinity(self):
        for text in ("nan", "NaN", "inf", "Infinity", "-inf"):
            with self.subTest(text=text):
                with self.assertRaises(ValueError):
                    parse_amount(text)


class TestParseQuantity(unittest.TestCase):
    def test_accepts_positive_integers(self):
        self.assertEqual(parse_quantity("3"), 3)
        self.assertEqual(parse_quantity(" 12 "), 12)

    def test_rejects_zero_negative_fractions_and_empty(self):
        for text in ("0", "-1", "1.5", "1,5", "", "  ", "abc", None):
            with self.subTest(text=text):
                with self.assertRaises(ValueError):
                    parse_quantity(text)


class TestParseDate(unittest.TestCase):
    def test_accepts_the_three_formats(self):
        for text in ("2026-10-01", "01/10/2026", "01-10-2026"):
            with self.subTest(text=text):
                self.assertEqual(parse_date(text), "2026-10-01")

    def test_rejects_garbage_and_impossible_dates(self):
        for text in ("", "xx", "31/02/2026", "2026/10/01"):
            with self.subTest(text=text):
                with self.assertRaises(ValueError):
                    parse_date(text)


class TestParseDateRange(unittest.TestCase):
    def test_empty_means_open_ended(self):
        self.assertEqual(parse_date_range("", "  "), (None, None))

    def test_one_sided_ranges(self):
        self.assertEqual(parse_date_range("01/10/2026", ""), ("2026-10-01", None))
        self.assertEqual(parse_date_range("", "31/10/2026"), (None, "2026-10-31"))

    def test_accepts_greek_format(self):
        self.assertEqual(parse_date_range("01/10/2026", "31/10/2026"), ("2026-10-01", "2026-10-31"))

    def test_same_day_range_is_allowed(self):
        self.assertEqual(parse_date_range("05/10/2026", "05/10/2026"), ("2026-10-05", "2026-10-05"))

    def test_reversed_range_rejected(self):
        with self.assertRaises(ValueError):
            parse_date_range("05/10/2026", "01/10/2026")

    def test_invalid_date_rejected(self):
        with self.assertRaises(ValueError):
            parse_date_range("31/02/2026", "")


class TestParseAmountRange(unittest.TestCase):
    def test_empty_means_open_ended(self):
        self.assertEqual(parse_amount_range("", "  "), (None, None))
        self.assertEqual(parse_amount_range(None, None), (None, None))

    def test_one_sided_ranges_in_cents(self):
        self.assertEqual(parse_amount_range("5", ""), (500, None))
        self.assertEqual(parse_amount_range("", "7,50"), (None, 750))

    def test_accepts_comma_dot_and_euro_sign(self):
        self.assertEqual(parse_amount_range("€7,5", "10.25"), (750, 1025))

    def test_zero_is_a_valid_bound_not_open_ended(self):
        self.assertEqual(parse_amount_range("0", "0"), (0, 0))

    def test_equal_bounds_are_allowed(self):
        self.assertEqual(parse_amount_range("5", "5,00"), (500, 500))

    def test_reversed_range_rejected(self):
        with self.assertRaises(ValueError):
            parse_amount_range("10", "5")

    def test_garbage_and_negative_rejected(self):
        for args in (("abc", ""), ("", "1,2,3"), ("-1", ""), ("", "-5"), ("nan", "")):
            with self.subTest(args=args):
                with self.assertRaises(ValueError):
                    parse_amount_range(*args)


class TestFetchPage(unittest.TestCase):
    DATA = list(range(7))

    def query(self, limit, offset):
        return self.DATA[offset:offset + limit], len(self.DATA), sum(self.DATA)

    def test_first_page(self):
        rows, count, total, page, pages = fetch_page(self.query, 1, 3)
        self.assertEqual((rows, count, page, pages), ([0, 1, 2], 7, 1, 3))

    def test_middle_and_last_page(self):
        self.assertEqual(fetch_page(self.query, 2, 3)[0], [3, 4, 5])
        self.assertEqual(fetch_page(self.query, 3, 3)[0], [6])

    def test_exact_multiple_has_no_extra_page(self):
        _, _, _, _, pages = fetch_page(self.query, 1, 7)
        self.assertEqual(pages, 1)

    def test_page_below_one_is_clamped_to_first(self):
        rows, _, _, page, _ = fetch_page(self.query, -4, 3)
        self.assertEqual((rows, page), ([0, 1, 2], 1))

    def test_page_beyond_end_is_clamped_to_last(self):
        rows, _, _, page, pages = fetch_page(self.query, 99, 3)
        self.assertEqual((rows, page, pages), ([6], 3, 3))

    def test_empty_result_has_one_page(self):
        rows, _, _, page, pages = fetch_page(lambda limit, offset: ([], 0, 0), 5, 3)
        self.assertEqual((rows, page, pages), ([], 1, 1))


class TestFormatting(unittest.TestCase):
    def test_format_eur_uses_greek_separators(self):
        self.assertEqual(format_eur(0), "0,00 €")
        self.assertEqual(format_eur(7.5), "7,50 €")
        self.assertEqual(format_eur(1234.5), "1.234,50 €")
        self.assertEqual(format_eur(1234567.891), "1.234.567,89 €")
        self.assertEqual(format_eur(-5), "-5,00 €")

    def test_format_date_gr(self):
        self.assertEqual(format_date_gr("2026-10-01"), "01/10/2026")


class TestSafeDecorator(unittest.TestCase):
    def test_maps_known_errors_to_failed_results(self):
        @safe
        def boom(exc):
            raise exc

        res = boom(ValueError("κακό"))
        self.assertEqual((res.ok, res.message), (False, "κακό"))
        self.assertIn("Excel", boom(PermissionError()).message)
        self.assertTrue(boom(sqlite3.OperationalError("locked"))
                        .message.startswith("Σφάλμα βάσης δεδομένων"))

    def test_passes_success_through(self):
        @safe
        def fine():
            return 42

        self.assertEqual(fine(), 42)

    def test_unexpected_errors_are_not_swallowed(self):
        @safe
        def bug():
            raise RuntimeError("bug")

        with self.assertRaises(RuntimeError):
            bug()


class TestChangeNotifier(unittest.TestCase):
    def test_every_subscriber_is_called_per_notify(self):
        calls = []
        n = ChangeNotifier()
        n.subscribe(lambda: calls.append("a"))
        n.subscribe(lambda: calls.append("b"))
        n.notify()
        n.notify()
        self.assertEqual(calls, ["a", "b", "a", "b"])


if __name__ == "__main__":
    unittest.main(verbosity=2)