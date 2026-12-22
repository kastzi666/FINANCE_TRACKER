"""Compact horizontal progress bars showing top category spending and optional budget thresholds on the Dashboard."""
from __future__ import annotations

import customtkinter as ctk

from services.i18n import t
from view import theme

MIN_BAR_WIDTH = 60          # minimum allocated progress-bar width even at 1000x720 with expanded sidebar
_BAR_PAD = 12               # combined horizontal gap between columns (padx on col 0 and col 1)
_NAME_MAX_CAP = 130         # upper bound on category-name wraplength on wide viewports
_AMT_MAX_CAP = 155          # upper bound on spent/limit wraplength on wide viewports


class MiniBars(ctk.CTkFrame):
    """Renders labeled horizontal spending bars colored by budget utilization (`normal`/`warning`/`over`).

    Name and amount columns size to content up to responsive wrap maxima computed from the
    container's actual width so the progress bar in column 1 is guaranteed at least `MIN_BAR_WIDTH` px.
    """

    def __init__(self, master, *args, **kwargs):
        super().__init__(master, fg_color="transparent")
        self.grid_columnconfigure(0, weight=0)
        self.grid_columnconfigure(1, weight=1, minsize=MIN_BAR_WIDTH + 4)
        self.grid_columnconfigure(2, weight=0)
        self._name_labels: list[ctk.CTkLabel] = []
        self._amt_labels: list[ctk.CTkLabel] = []
        self.bars: list[ctk.CTkProgressBar] = []
        self._last_width = 0
        self.bind("<Configure>", self._on_configure, add="+")

    def set_items(self, items: list[dict]) -> None:
        """Rebuild the bar rows for `items` (`[{name, spent, spent_text, limit, limit_text}, ...]`)."""
        for child in self.winfo_children():
            child.destroy()
        self._name_labels.clear()
        self._amt_labels.clear()
        self.bars.clear()
        if not items:
            ctk.CTkLabel(self, text=t("minibars.empty"),
                         text_color=theme.TEXT_MUTED).grid(row=0, column=0, columnspan=3,
                                                           sticky="w", pady=12)
            return
        maximum = max((item["spent"] for item in items), default=0) or 1
        name_wrap, amt_wrap = self._compute_wraps(self.winfo_width())
        for row, item in enumerate(items):
            name_lbl = ctk.CTkLabel(
                self, text=item["name"], anchor="w", justify="left",
                font=theme.font(11), wraplength=name_wrap, text_color=theme.TEXT,
            )
            name_lbl.grid(row=row, column=0, sticky="w", padx=(0, 6), pady=3)
            self._name_labels.append(name_lbl)

            bar = ctk.CTkProgressBar(self, width=MIN_BAR_WIDTH, height=8,
                                     progress_color=theme.ACCENT)
            bar.grid(row=row, column=1, sticky="ew", padx=(0, 6), pady=3)
            ratio = min(1.0, item["spent"] / maximum)
            bar.set(ratio)
            if item.get("limit"):
                percent = item["spent"] / item["limit"]
                bar.configure(progress_color=(
                    theme.DANGER if percent > 1 else theme.WARNING if percent >= .8 else theme.ACCENT))
                label = f"{item['spent_text']} / {item['limit_text']}"
            else:
                label = item["spent_text"]
            self.bars.append(bar)

            amt_lbl = ctk.CTkLabel(
                self, text=label, anchor="e", justify="right",
                font=theme.font(11), wraplength=amt_wrap, text_color=theme.TEXT_MUTED,
            )
            amt_lbl.grid(row=row, column=2, sticky="e", pady=3)
            self._amt_labels.append(amt_lbl)

    @staticmethod
    def _compute_wraps(width: int) -> tuple[int, int]:
        """Compute responsive `(name_wrap, amt_wrap)` budgets leaving at least `MIN_BAR_WIDTH` for the bar."""
        if width <= 1:
            return 56, 68
        remaining = max(96, width - (MIN_BAR_WIDTH + _BAR_PAD + 4))
        name_wrap = min(_NAME_MAX_CAP, max(44, int(remaining * 0.44)))
        amt_wrap = min(_AMT_MAX_CAP, max(52, remaining - name_wrap))
        return name_wrap, amt_wrap

    def _on_configure(self, event) -> None:
        width = event.width
        if width <= 1 or abs(width - self._last_width) < 4:
            return
        self._last_width = width
        name_wrap, amt_wrap = self._compute_wraps(width)
        for lbl in self._name_labels:
            if lbl.winfo_exists():
                lbl.configure(wraplength=name_wrap)
        for lbl in self._amt_labels:
            if lbl.winfo_exists():
                lbl.configure(wraplength=amt_wrap)
