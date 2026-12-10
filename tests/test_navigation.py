"""Tests for primary sidebar navigation tab registration and bilingual labels."""
from __future__ import annotations

import unittest

from services.i18n import get_language, set_language, t
from view.main_window import NAV_ITEMS


class NavigationRegistrationTests(unittest.TestCase):
    def setUp(self) -> None:
        self._prev_lang = get_language()
        self.addCleanup(set_language, self._prev_lang)

    def test_all_primary_sections_are_registered_in_sidebar(self):
        set_language("el")
        labels_el = {key: t(label_key) for key, label_key, _ in NAV_ITEMS}
        self.assertEqual(
            labels_el,
            {
                "dashboard": "Επισκόπηση",
                "income": "Έσοδα",
                "expenses": "Έξοδα",
                "transfers": "Μεταφορές",
                "stats": "Στατιστικά",
                "debt": "Οφειλές",
                "settings": "Ρυθμίσεις",
            },
        )
        set_language("en")
        labels_en = {key: t(label_key) for key, label_key, _ in NAV_ITEMS}
        self.assertEqual(
            labels_en,
            {
                "dashboard": "Overview",
                "income": "Income",
                "expenses": "Expenses",
                "transfers": "Transfers",
                "stats": "Statistics",
                "debt": "Debt",
                "settings": "Settings",
            },
        )


if __name__ == "__main__":
    unittest.main()
