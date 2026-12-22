"""Theme-aware Matplotlib chart widgets embedded inside CustomTkinter frames.

Uses object-oriented `Figure` + `FigureCanvasTkAgg` directly (never `matplotlib.pyplot`) so there is
no global figure registry and window shutdown stays leak-free. Matplotlib is imported lazily inside
each widget constructor to avoid slowing down module imports.
"""
from __future__ import annotations

import textwrap

import customtkinter as ctk

from controller.common import format_eur
from services.currency import format_money
from services.i18n import t
from view import theme

AXES_RECT = (0.01, 0.04, 0.44, 0.92)      # donut axes bounds (left side of Figure; legend occupies right side)
TREND_POINT_PICK_RADIUS_PX = 12
RING_WIDTH = 0.34                         # donut ring thickness in radius units (smaller = wider center hole)
PIE_SPAN = 2.5                            # Matplotlib pie spans [-1.25, 1.25] -> 2.5 data units across
MIN_FONT, MAX_FONT = 8.0, 16.0            # center total font-size clamp bounds (pt)
CHAR_WIDTH = 0.62                         # approximate bold glyph width relative to font size
HOLE_FILL = 0.80                          # maximum fraction of center hole diameter occupied by text
LEGEND_X = 0.47                           # legend left anchor as a fraction of Figure width
LEGEND_FONT, LEGEND_SPACING = 9.5, 0.9    # comfortable default legend font size (pt) and row spacing
LEGEND_MIN_FONT, LEGEND_MIN_SPACING = 7.0, 0.25
LEGEND_CHAR_WIDTH = 0.56                  # approximate legend glyph width relative to font size
LEGEND_HANDLE_PX = 46                     # horizontal px reserved for color swatch + padding before label text
LEGEND_ROW_HEIGHT = 1.25                  # base line height multiple (excluding inter-row spacing)
LEGEND_FILL = 0.90                        # maximum fraction of Figure height occupied by the legend


def monthly_trend_layout(width_px: int, height_px: int, month_count: int) -> tuple[tuple[float, float], int]:
    """Responsive Figure size in inches and x-label interval for the monthly line chart."""
    width = max(width_px, 360)
    height = max(height_px, 260)
    tick_step = max(1, (month_count + 9) // 10)
    return (width / 100, height / 100), tick_step


def legend_layout(fig_w_px: float, fig_h_px: float, dpi: float, rows: int,
                  max_chars: int) -> tuple[float, float]:
    """Compute `(font_pt, label_spacing)` so the donut legend fits without clipping.

    Tightens vertical spacing first before shrinking font size. Pure function for direct unit testing.
    """
    px = dpi / 72                                                   # points -> pixels
    max_font_by_width = ((fig_w_px * (1 - LEGEND_X) * 0.97 - LEGEND_HANDLE_PX)
                         / (LEGEND_CHAR_WIDTH * max(max_chars, 1)) / px)
    font = max(LEGEND_MIN_FONT, min(LEGEND_FONT, max_font_by_width))
    spacing = LEGEND_SPACING
    budget = fig_h_px * LEGEND_FILL

    def height(f: float, sp: float) -> float:
        return max(rows, 1) * f * px * (LEGEND_ROW_HEIGHT + sp)

    while height(font, spacing) > budget and spacing > LEGEND_MIN_SPACING:
        spacing = max(LEGEND_MIN_SPACING, round(spacing - 0.05, 2))
    while height(font, spacing) > budget and font > LEGEND_MIN_FONT:
        font = max(LEGEND_MIN_FONT, font - 0.25)
    return font, spacing


def center_font_size(fig_w_px: float, fig_h_px: float, dpi: float, text: str) -> float:
    """Compute font size (pt) so `text` fits cleanly inside the donut hole (pure, window-free function)."""
    axes_w, axes_h = fig_w_px * AXES_RECT[2], fig_h_px * AXES_RECT[3]
    pie_diameter = min(axes_w, axes_h) * 2 / PIE_SPAN
    hole_diameter = pie_diameter * (1 - RING_WIDTH)
    available = hole_diameter * HOLE_FILL
    font_px = available / (CHAR_WIDTH * max(len(text), 1))
    return max(MIN_FONT, min(MAX_FONT, font_px * 72 / dpi))


def group_donut_breakdown(breakdown: list[dict]) -> list[dict]:
    """Keep the 7 largest categories and aggregate any remaining categories into a localized 'Other' slice."""
    if len(breakdown) <= 8:
        return breakdown
    ordered = sorted(breakdown, key=lambda r: r["amount"], reverse=True)
    kept = ordered[:7]
    other = ordered[7:]
    other_amount = sum(r["amount"] for r in other)
    total = sum(r["amount"] for r in breakdown)
    kept.append({
        "category": t("charts.other"),
        "amount": other_amount,
        "amount_text": format_eur(other_amount),
        "percent_text": f"{(other_amount * 100 / total):.1f}%".replace(".", ",") if total else "0%",
    })
    return kept


def group_month_comparison(data: list[dict], top_count: int = 8) -> list[dict]:
    """Keep the `top_count` largest categories and aggregate remaining month totals into 'Other'."""
    if len(data) <= top_count:
        return data
    ordered = sorted(data, key=lambda row: row["amount_a_cents"] + row["amount_b_cents"],
                     reverse=True)
    kept = ordered[:top_count]
    other_a = sum(row["amount_a_cents"] for row in ordered[top_count:])
    other_b = sum(row["amount_b_cents"] for row in ordered[top_count:])
    difference = other_a - other_b
    kept.append({
        "category": t("charts.other"),
        "amount_a_cents": other_a,
        "amount_b_cents": other_b,
        "difference_cents": difference,
        "difference_percent": difference * 100 / other_b if other_b else None,
    })
    return kept


class CategoryDonut(ctk.CTkFrame):
    """Donut chart of category expenses with a responsive center total and amount/percentage legend."""

    def __init__(self, master):
        super().__init__(master, fg_color="transparent")
        # Lazy import so Matplotlib loads only when a chart widget is constructed
        from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg
        from matplotlib.figure import Figure

        self.figure = Figure(figsize=(7, 3.6), dpi=100, facecolor=theme.CARD)
        self.canvas = FigureCanvasTkAgg(self.figure, master=self)
        widget = self.canvas.get_tk_widget()
        widget.configure(bg=theme.CARD, highlightthickness=0)    # prevent white flash or 1px Tk border
        widget.pack(fill="both", expand=True)

        self._breakdown: list[dict] = []
        self._total_text = ""
        self._chart_redraw_pending = False
        widget.bind("<Configure>", lambda e: self._schedule_chart_redraw(), add="+")   # rescale center text on resize
        self.update_data([], "")                                  # render initial empty state

    def update_data(self, breakdown: list[dict], total_text: str) -> None:
        """Render `breakdown` (`[{category, amount, amount_text, percent_text}]`) from `StatsController`."""
        self._breakdown, self._total_text = breakdown, total_text
        self._render_chart()

    def _schedule_chart_redraw(self) -> None:
        """Debounce rapid `<Configure>` resize events into a single redraw after 120 ms."""
        if not self._chart_redraw_pending:
            self._chart_redraw_pending = True
            self.after(120, self._redraw_chart)

    def _redraw_chart(self) -> None:
        self._chart_redraw_pending = False
        if self.winfo_exists():
            self._render_chart()

    def _render_chart(self) -> None:
        fig, breakdown, total_text = self.figure, self._breakdown, self._total_text
        breakdown = group_donut_breakdown(breakdown)
        fig.clear()
        fig.set_facecolor(theme.CARD)

        ax = fig.add_axes(list(AXES_RECT))                        # donut on left, legend on right
        ax.set_facecolor(theme.CARD)
        ax.axis("off")

        if not breakdown:
            ax.text(0.5, 0.5, t("charts.donut_empty"),
                    ha="center", va="center", transform=ax.transAxes,
                    color=theme.TEXT_MUTED, fontsize=12)
        else:
            colors = [theme.CHART_COLORS[i % len(theme.CHART_COLORS)] for i in range(len(breakdown))]
            wedges, _ = ax.pie(
                [b["amount"] for b in breakdown], colors=colors, startangle=90,
                counterclock=False,
                wedgeprops=dict(width=RING_WIDTH, edgecolor=theme.CARD, linewidth=2))
            # Center total inside the donut hole, dynamically sized to fit current Figure dimensions
            w_px, h_px = fig.get_size_inches() * fig.dpi
            size = center_font_size(w_px, h_px, fig.dpi, total_text)
            ax.text(0, 0.08, total_text, ha="center", va="center",
                    color=theme.TEXT, fontsize=size, fontweight="bold")
            ax.text(0, -0.17, t("charts.donut_total"), ha="center", va="center",
                    color=theme.TEXT_MUTED, fontsize=max(7.0, size * 0.62))

            labels = [f"{b['category']}  ·  {b['amount_text']}  ({b['percent_text']})"
                      for b in breakdown]
            legend_font, legend_spacing = legend_layout(
                w_px, h_px, fig.dpi, len(labels), max(len(t) for t in labels))
            fig.legend(wedges, labels, loc="center left", bbox_to_anchor=(LEGEND_X, 0.5),
                       frameon=False, labelcolor=theme.TEXT, fontsize=legend_font,
                       labelspacing=legend_spacing)

        self.canvas.draw_idle()


class MonthComparisonChart(ctk.CTkFrame):
    """Grouped horizontal bar chart for two-month category comparison."""

    def __init__(self, master):
        super().__init__(master, fg_color="transparent")
        from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg
        from matplotlib.figure import Figure

        self.figure = Figure(figsize=(8, 4.5), dpi=100, facecolor=theme.CARD)
        self.canvas = FigureCanvasTkAgg(self.figure, master=self)
        widget = self.canvas.get_tk_widget()
        widget.configure(bg=theme.CARD, highlightthickness=0)
        widget.pack(fill="both", expand=True)
        self._data: list[dict] = []
        self._month_labels = (t("charts.compare_month_a"), t("charts.compare_month_b"))
        self._redraw_pending = False
        widget.bind("<Configure>", lambda _: self._schedule_redraw(), add="+")
        self._render_chart()

    def update_data(self, data: list[dict], month_a_label: str | None = None,
                    month_b_label: str | None = None) -> None:
        self._data = data
        self._month_labels = (
            month_a_label if month_a_label is not None else t("charts.compare_month_a"),
            month_b_label if month_b_label is not None else t("charts.compare_month_b"),
        )
        self._render_chart()

    def _schedule_redraw(self) -> None:
        if not self._redraw_pending:
            self._redraw_pending = True
            self.after(120, self._redraw_chart)

    def _redraw_chart(self) -> None:
        self._redraw_pending = False
        if self.winfo_exists():
            self._render_chart()

    def _render_chart(self) -> None:
        width = max(self.winfo_width(), 360)
        height = max(self.winfo_height(), 260)
        self.figure.set_size_inches(width / 100, height / 100, forward=False)
        self.figure.clear()
        ax = self.figure.add_subplot(111)
        ax.set_facecolor(theme.CARD)
        ax.tick_params(colors=theme.TEXT_MUTED)
        for spine in ax.spines.values():
            spine.set_color(theme.BORDER)
        ax.grid(axis="x", color=theme.BORDER, alpha=0.55, linewidth=0.8)
        ax.set_axisbelow(True)
        data = group_month_comparison(self._data)
        if not data:
            ax.text(0.5, 0.5, t("charts.compare_empty"),
                    ha="center", va="center", transform=ax.transAxes,
                    color=theme.TEXT_MUTED)
        else:
            names = [r["category"] for r in data]
            labels = [textwrap.fill(name, width=24, break_long_words=True,
                                    break_on_hyphens=False) for name in names]
            longest_label = max(len(line) for label in labels for line in label.splitlines())
            left_margin = min(0.40, max(0.12, (longest_label * 7 + 30) / width))
            a = [r["amount_a_cents"] / 100 for r in data]
            b = [r["amount_b_cents"] / 100 for r in data]
            y = range(len(names))
            ax.barh([v - 0.18 for v in y], a, height=0.36,
                    color=theme.ACCENT, label=self._month_labels[0])
            ax.barh([v + 0.18 for v in y], b, height=0.36,
                    color=theme.WARNING, label=self._month_labels[1])
            ax.set_yticks(list(y), labels)
            ax.invert_yaxis()
            ax.legend(loc="lower center", bbox_to_anchor=(0.5, 1.01), ncol=2,
                      frameon=False, labelcolor=theme.TEXT)
            ax.tick_params(colors=theme.TEXT_MUTED, axis="y", labelsize=9, pad=6)
            from matplotlib.ticker import FuncFormatter
            ax.xaxis.set_major_formatter(FuncFormatter(
                lambda value, _: format_money(value, decimals=0)))
            self.figure.subplots_adjust(left=left_margin, right=0.98, top=0.82, bottom=0.07)
        self.canvas.draw_idle()


class BalanceTrendLineChart(ctk.CTkFrame):
    """Responsive closing-balance line chart."""

    def __init__(self, master):
        super().__init__(master, fg_color="transparent")
        from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg
        from matplotlib.figure import Figure

        self.figure = Figure(figsize=(9, 4.8), dpi=100, facecolor=theme.CARD)
        self.canvas = FigureCanvasTkAgg(self.figure, master=self)
        self.canvas.mpl_connect("button_press_event", self._on_chart_click)
        widget = self.canvas.get_tk_widget()
        widget.configure(bg=theme.CARD, highlightthickness=0)
        widget.pack(fill="both", expand=True)
        self._periods: list[str] = []
        self._balance: list[float] = []
        self._interval = "month"
        self._has_history = False
        self._axes = None
        self._point_annotation = None
        self._redraw_pending = False
        widget.bind("<Configure>", lambda _: self._schedule_redraw(), add="+")
        self._render_chart()

    def update_data(self, trends: dict) -> None:
        self._periods = trends["periods"]
        self._balance = trends["balance"]
        self._interval = trends.get("interval", "month")
        self._has_history = trends["has_history"]
        self._render_chart()

    def _schedule_redraw(self) -> None:
        if not self._redraw_pending:
            self._redraw_pending = True
            self.after(120, self._redraw_chart)

    def _redraw_chart(self) -> None:
        self._redraw_pending = False
        if self.winfo_exists():
            self._render_chart()

    def _render_chart(self) -> None:
        width, height = self.winfo_width(), self.winfo_height()
        figure_size, tick_step = monthly_trend_layout(width, height, len(self._periods))
        self.figure.set_size_inches(*figure_size, forward=False)
        self.figure.clear()
        self.figure.set_facecolor(theme.CARD)
        ax = self.figure.add_subplot(111)
        self._axes = ax
        self._point_annotation = None
        ax.set_facecolor(theme.CARD)
        ax.tick_params(colors=theme.TEXT_MUTED)
        for spine in ax.spines.values():
            spine.set_color(theme.BORDER)
        ax.grid(axis="y", color=theme.BORDER, alpha=0.55, linewidth=0.8)
        ax.set_ylabel(t("charts.trends_ylabel"), color=theme.TEXT_MUTED)

        if not self._has_history:
            ax.axis("off")
            ax.text(0.5, 0.5, t("charts.trends_empty"),
                    ha="center", va="center", transform=ax.transAxes,
                    color=theme.TEXT_MUTED, fontsize=13)
        else:
            x = list(range(len(self._periods)))
            ax.plot(x, self._balance, marker="o", markersize=4, linewidth=2,
                    color=theme.ACCENT, label=t("charts.trends_series"))
            self._point_annotation = ax.annotate(
                "", xy=(0, 0), xytext=(10, 10), textcoords="offset points",
                color=theme.TEXT,
                bbox={"boxstyle": "round,pad=0.35", "fc": theme.CARD_ALT,
                      "ec": theme.BORDER, "alpha": 0.98},
                arrowprops={"arrowstyle": "->", "color": theme.ACCENT},
                annotation_clip=False)
            self._point_annotation.set_visible(False)
            tick_indices = list(range(0, len(x), tick_step))
            if x and tick_indices[-1] != x[-1]:
                tick_indices.append(x[-1])
            ax.set_xticks(tick_indices)
            labels = ([self._periods[index][5:7] + "/" + self._periods[index][:4]
                       for index in tick_indices] if self._interval == "month"
                      else [self._periods[index][8:10] + "/" + self._periods[index][5:7]
                            for index in tick_indices])
            ax.set_xticklabels(labels, rotation=30, ha="right")
            ax.margins(x=0.03, y=0.12)
        self.figure.tight_layout()
        self.canvas.draw_idle()

    def _on_chart_click(self, event) -> None:
        """Show the nearest plotted balance point, or hide its details when clicking away."""
        ax, annotation = self._axes, self._point_annotation
        if (ax is None or annotation is None or event.inaxes is not ax
                or event.x is None or event.y is None):
            self._hide_point_details()
            return

        candidates = []
        for index, value in enumerate(self._balance):
            point_x, point_y = ax.transData.transform((index, value))
            distance = ((point_x - event.x) ** 2 + (point_y - event.y) ** 2) ** 0.5
            candidates.append((distance, index))
        if not candidates:
            self._hide_point_details()
            return
        distance, index = min(candidates)
        if distance > TREND_POINT_PICK_RADIUS_PX:
            self._hide_point_details()
            return

        point_x, point_y = ax.transData.transform((index, self._balance[index]))
        x_fraction = (point_x - ax.bbox.x0) / ax.bbox.width
        y_fraction = (point_y - ax.bbox.y0) / ax.bbox.height
        offset_x = -12 if x_fraction > 0.78 else 10
        offset_y = -36 if y_fraction > 0.78 else (18 if y_fraction < 0.22 else 10)
        period = self._periods[index]
        label = (f"{period[5:7]}/{period[:4]}" if self._interval == "month"
                 else f"{period[8:10]}/{period[5:7]}/{period[:4]}")
        annotation.xy = (index, self._balance[index])
        annotation.set_position((offset_x, offset_y))
        annotation.set_ha("right" if offset_x < 0 else "left")
        annotation.set_va("top" if offset_y < 0 else "bottom")
        annotation.set_text(f"{label}\n{format_eur(self._balance[index])}")
        annotation.set_visible(True)
        self.canvas.draw_idle()

    def _hide_point_details(self) -> None:
        if self._point_annotation is not None and self._point_annotation.get_visible():
            self._point_annotation.set_visible(False)
            self.canvas.draw_idle()
