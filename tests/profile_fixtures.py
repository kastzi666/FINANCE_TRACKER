"""Neutral, explicit test profile. Production code never imports this module."""
from __future__ import annotations

from types import SimpleNamespace

from model.database import Database


WALLET_PRIMARY = "fixture-wallet-primary"
WALLET_SECONDARY = "fixture-wallet-secondary"
WALLET_CREDIT = "fixture-wallet-credit"
WALLET_EXTRA = "fixture-wallet-extra"
WALLET_OTHER = "fixture-wallet-other"
WALLET_INCOME_ONLY = "fixture-wallet-income-only"

ITEMS = (
    "Item 1", "Item 2", "Item 3", "Item 4", "Item 5", "Item 6",
    "Item 7", "Item 8", "Item 9", "Item 10", "Item 11", "Item 12",
)
SOURCES = ("Source A", "Source B", "Source C")
CATEGORIES = {"Category A": ITEMS[:8], "Category B": ITEMS[8:]}
FIXED_PRICES = {"Item 4": 7.5, "Item 5": 0.8, "Item 6": 0.4}
GROUPS = {"Group A": ("Item 5", "Item 6")}

C = SimpleNamespace(
    WALLET_PRIMARY=WALLET_PRIMARY,
    WALLET_SECONDARY=WALLET_SECONDARY,
    WALLET_CREDIT=WALLET_CREDIT,
    WALLET_EXTRA=WALLET_EXTRA,
    WALLET_OTHER=WALLET_OTHER,
    WALLET_INCOME_ONLY=WALLET_INCOME_ONLY,
    DEFAULT_SOURCES=SOURCES,
    CATEGORIES=CATEGORIES,
    FIXED_PRICES=FIXED_PRICES,
    TICKET_GROUP=GROUPS,
    GROUPS=GROUPS,
    INCOME_MONEY_TYPES=(WALLET_PRIMARY, WALLET_SECONDARY,
                        WALLET_EXTRA, WALLET_OTHER, WALLET_INCOME_ONLY),
    EXPENSE_PAYMENT_METHODS=(WALLET_PRIMARY, WALLET_SECONDARY, WALLET_CREDIT,
                             WALLET_EXTRA, WALLET_OTHER),
    REPAYMENT_MONEY_TYPES=(WALLET_PRIMARY, WALLET_SECONDARY),
)


def seed_profile(db: Database) -> dict[str, int]:
    """Create generic accounts and taxonomy for tests that need a populated profile."""
    wallets = (
        (WALLET_PRIMARY, "Account A", True, True, True, "balance"),
        (WALLET_SECONDARY, "Account B", True, True, True, "balance"),
        (WALLET_CREDIT, "Credit account", False, True, False, "debt_source"),
        (WALLET_EXTRA, "Account C", True, True, False, "balance"),
        (WALLET_OTHER, "Account D", True, True, False, "balance"),
        (WALLET_INCOME_ONLY, "Account E", True, False, False, "balance"),
    )
    with db._conn() as conn:
        conn.executemany(
            "INSERT INTO wallets(id,name,can_receive_income,can_pay_expenses,"
            "can_repay_debt,tracks_balance,expense_reduces_balance,included_in_net,role) "
            "VALUES (?,?,?,?,?,?,?,?,?)",
            [(wallet_id, name, int(income), int(expense), int(repayment),
              int(role != "debt_source"), int(role != "debt_source"),
              int(wallet_id in {WALLET_PRIMARY, WALLET_SECONDARY}), role)
             for wallet_id, name, income, expense, repayment, role in wallets])
    for source in SOURCES:
        db.add_source(source)
    subcategory_ids = {}
    for category, subcategories in CATEGORIES.items():
        category_id = db.add_category(category)
        for name in subcategories:
            group_name = next((group for group, members in GROUPS.items()
                               if name in members), None)
            additional_wallet = WALLET_EXTRA if name == "Item 3" else None
            hint = "Add details" if name == "Item 1" else None
            sub_id = db.add_subcategory(
                category_id, name, FIXED_PRICES.get(name),
                additional_wallet_id=additional_wallet, group_name=group_name,
                comment_hint=hint)
            subcategory_ids[name] = (category_id, sub_id)
    return subcategory_ids


def balance_for(db: Database, wallet_id: str) -> float:
    return next(row["balance"] for row in db.get_balances()["wallets"]
                if row["id"] == wallet_id)
