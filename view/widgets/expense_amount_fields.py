"""Reusable dynamic amount/quantity input block for recurring-expense dialogs."""
import customtkinter as ctk

from services.i18n import t
from view import theme
from view.widgets.euro_entry import EuroEntry


class ExpenseAmountFields(ctk.CTkFrame):
    """Shared amount controls for the three expense subcategory modes."""

    def __init__(self, parent):
        super().__init__(parent, fg_color="transparent")
        self.grid_columnconfigure((0, 1, 2), weight=1)
        self.amount_label = ctk.CTkLabel(self, text=t("common.amount"), anchor="w",
                                         text_color=theme.TEXT_MUTED)
        self.amount = EuroEntry(self, width=150)
        self.quantity_label = ctk.CTkLabel(self, text=t("common.quantity"), anchor="w",
                                           text_color=theme.TEXT_MUTED)
        self.quantity = ctk.CTkEntry(self, width=90)
        self.unit_price = ctk.CTkLabel(self, text="", anchor="w",
                                       text_color=theme.TEXT_MUTED)
        self.additional_label = ctk.CTkLabel(self, text=t("common.additional_amount"),
                                             anchor="w", text_color=theme.TEXT_MUTED)
        self.additional = EuroEntry(self, width=150)
        self.configure_fields()

    def configure_fields(self, fixed_price: str | None = None,
                         additional_label: str | None = None) -> None:
        for widget in (self.amount_label, self.amount, self.quantity_label,
                       self.quantity, self.unit_price, self.additional_label,
                       self.additional):
            widget.grid_remove()
        if fixed_price is None:
            self.amount_label.grid(row=0, column=0, sticky="w", padx=(0, 8), pady=(0, 3))
            self.amount.grid(row=1, column=0, sticky="w", padx=(0, 12))
        else:
            self.quantity_label.grid(row=0, column=0, sticky="w", padx=(0, 8), pady=(0, 3))
            self.quantity.grid(row=1, column=0, sticky="w", padx=(0, 12))
            self.unit_price.configure(text=f"× {fixed_price}")
            self.unit_price.grid(row=1, column=1, sticky="w")
        if additional_label:
            self.additional_label.configure(text=additional_label)
            self.additional_label.grid(row=0, column=2, sticky="w", padx=(8, 0), pady=(0, 3))
            self.additional.grid(row=1, column=2, sticky="w", padx=(8, 0))
