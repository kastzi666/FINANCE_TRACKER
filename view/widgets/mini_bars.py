"""Compact horizontal progress bars showing top category spending and optional budget thresholds on the Dashboard."""
import customtkinter as ctk

from services.i18n import t
from view import theme


class MiniBars(ctk.CTkFrame):
    """Renders labeled horizontal spending bars colored by budget utilization (`normal`/`warning`/`over`)."""

    def __init__(self, master, *args, **kwargs):
        super().__init__(master, fg_color="transparent")
        self.grid_columnconfigure(1, weight=1)

    def set_items(self, items: list[dict]) -> None:
        for child in self.winfo_children():
            child.destroy()
        if not items:
            ctk.CTkLabel(self, text=t("minibars.empty"),
                         text_color=theme.TEXT_MUTED).grid(row=0, column=0, columnspan=3,
                                                           sticky="w", pady=12)
            return
        maximum = max((item["spent"] for item in items), default=0) or 1
        for row, item in enumerate(items):
            name = item["name"]
            ctk.CTkLabel(self, text=name, anchor="w", justify="left", width=120,
                         wraplength=116, text_color=theme.TEXT
                         ).grid(row=row, column=0, sticky="w", padx=(0, 8), pady=3)
            bar = ctk.CTkProgressBar(self, height=8, progress_color=theme.ACCENT)
            bar.grid(row=row, column=1, sticky="ew", padx=(0, 8), pady=3)
            ratio = min(1.0, item["spent"] / maximum)
            bar.set(ratio)
            if item.get("limit"):
                percent = item["spent"] / item["limit"]
                bar.configure(progress_color=(
                    theme.DANGER if percent > 1 else theme.WARNING if percent >= .8 else theme.ACCENT))
                label = f"{item['spent_text']} / {item['limit_text']}"
            else:
                label = item["spent_text"]
            ctk.CTkLabel(self, text=label, anchor="e", width=150,
                         text_color=theme.TEXT_MUTED).grid(row=row, column=2, sticky="e")

