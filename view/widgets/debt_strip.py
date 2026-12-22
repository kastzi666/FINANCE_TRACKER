"""Debt status banner (`title · amount · caption ............ [Repay / Deposit]`).

Displays outstanding debt (red background), surplus over borrowed funds (green amount), or a clear
zero balance (neutral card). The action button remains visible in all states—triggering repayment
when debt exists or a surplus deposit otherwise.
"""
from __future__ import annotations

from typing import Callable

import customtkinter as ctk

from controller.debt_controller import KIND_DEBT, KIND_SURPLUS
from services.i18n import t
from view import theme
from view.widgets.utils import btn_width

ACTION_H = 32           # action button height in px

# kind -> (strip_bg, amount_color, button_fg, button_hover)
STYLES = {
    KIND_DEBT:    (theme.DANGER_BG, theme.DANGER, theme.DANGER, theme.DANGER_HOVER),
    KIND_SURPLUS: (theme.CARD, theme.SUCCESS, theme.ACCENT, theme.ACCENT_HOVER),
}
DEFAULT_STYLE = (theme.CARD, theme.TEXT_MUTED, theme.ACCENT, theme.ACCENT_HOVER)    # KIND_CLEAR


class DebtStrip(ctk.CTkFrame):
    """Horizontal banner summarizing current debt/surplus state with a quick-action button."""

    def __init__(self, master, on_click: Callable[[], None]):
        super().__init__(master, corner_radius=theme.RADIUS, fg_color=theme.CARD)
        self.grid_columnconfigure(2, weight=1)
        self.title_label = ctk.CTkLabel(self, text="", anchor="w", font=theme.font(13),
                                        text_color=theme.TEXT_MUTED)
        self.title_label.grid(row=0, column=0, padx=(20, 16), pady=12)
        self.value_label = ctk.CTkLabel(self, text="–", anchor="w", font=theme.font(22, "bold"),
                                        text_color=theme.TEXT)
        self.value_label.grid(row=0, column=1, padx=(0, 16), pady=12)
        self.caption_label = ctk.CTkLabel(self, text="", anchor="w", font=theme.font(12),
                                          text_color=theme.TEXT_MUTED)
        self.caption_label.grid(row=0, column=2, sticky="ew")
        init_txt = t("debt.kind_surplus_btn")
        self.button = ctk.CTkButton(self, text=init_txt, width=btn_width(init_txt, min_w=130),
                                    height=ACTION_H, corner_radius=10, font=theme.font(13, "bold"),
                                    fg_color=theme.ACCENT, hover_color=theme.ACCENT_HOVER,
                                    text_color=theme.ON_ACCENT,
                                    command=on_click)
        self.button.grid(row=0, column=3, padx=(8, 20), pady=12)

    def update_status(self, status: dict) -> None:
        """Apply a `debt_controller.debt_status(...)` descriptor to the banner."""
        styles = {
            KIND_DEBT: (theme.DANGER_BG, theme.DANGER, theme.DANGER_SOLID,
                        theme.DANGER_SOLID_HOVER, theme.ON_DANGER),
            KIND_SURPLUS: (theme.CARD, theme.SUCCESS, theme.ACCENT,
                           theme.ACCENT_HOVER, theme.ON_ACCENT),
        }
        default = (theme.CARD, theme.TEXT_MUTED, theme.ACCENT, theme.ACCENT_HOVER, theme.ON_ACCENT)
        frame_color, value_color, btn_color, btn_hover, btn_text = styles.get(status["kind"], default)
        self.configure(fg_color=frame_color)
        self.title_label.configure(text=status["title"])
        self.value_label.configure(text=status["amount_text"], text_color=value_color)
        self.caption_label.configure(text=status["caption"])
        btn_txt = status["button_text"]
        self.button.configure(
            text=btn_txt,
            width=btn_width(btn_txt, min_w=130),
            fg_color=btn_color,
            hover_color=btn_hover,
            text_color=btn_text,
        )
