"""Overview dashboard displaying current-month summary KPIs, wallet tiles with icon watermarks,
latest transactions, 14-day recurring projections, and top category spending bars."""
from __future__ import annotations

import logging
from datetime import date
from pathlib import Path

import customtkinter as ctk

from services.currency import format_money
from services.i18n import t, tn
from services.resources import remove_flat_background, resolve_wallet_icon_path
from view import theme
from view.base_view import BaseView
from view.widgets.utils import btn_width

logger = logging.getLogger("financetracker.view.dashboard")
_WATERMARK_CACHE = {}
UPCOMING_DAYS = 14
UPCOMING_MAX_ROWS = 6


def wallet_watermark_cache_key(wallet_id: str, theme_name: str, size: int,
                               icon_path: Path | None = None) -> tuple:
    signature = None
    if icon_path is not None:
        try:
            stat = icon_path.stat()
            signature = (str(icon_path), stat.st_mtime_ns, stat.st_size)
        except OSError:
            signature = (str(icon_path), None, None)
    return wallet_id, theme_name, size, signature


def _tile_background(tile) -> str:
    color = tile.cget("fg_color")
    if isinstance(color, (tuple, list)):
        color = color[1 if ctk.get_appearance_mode() == "Dark" else 0]
    return color


def compose_wallet_watermark(icon, background: str, size: int):
    """Return a faint, background-matched icon tile, or None when no icon is available."""
    if icon is None or size <= 0:
        return None
    from PIL import Image
    from PIL.ImageColor import getrgb

    image = remove_flat_background(icon).copy()
    image.thumbnail((size, size), Image.Resampling.LANCZOS)
    alpha = image.getchannel("A").point(lambda value: round(value * 0.12))
    image.putalpha(alpha)
    tile = Image.new("RGBA", (size, size), (*getrgb(background), 255))
    tile.alpha_composite(image, (size - image.width, size - image.height))
    return tile


def _cached_wallet_watermark(wallet_id: str, icon_path: Path | None,
                             mode: str, background: str, size: int):
    if icon_path is None:
        return None
    key = wallet_watermark_cache_key(wallet_id, mode, size, icon_path)
    if key not in _WATERMARK_CACHE:
        try:
            from PIL import Image
            with Image.open(icon_path) as icon:
                _WATERMARK_CACHE[key] = compose_wallet_watermark(icon, background, size)
        except (OSError, ValueError):
            logger.warning("Wallet icon watermark could not be composed: %s", icon_path,
                           exc_info=True)
            return None
    return _WATERMARK_CACHE[key]


class DashboardView(BaseView):
    """Home tab summarizing current-month cashflow, wallet balances, and upcoming recurring activity."""

    title_key = "nav.dashboard"

    def build(self) -> None:
        self.body.grid_columnconfigure((0, 1, 2), weight=1, uniform="dashboard")
        self.body.grid_rowconfigure(3, weight=1)
        self.income_card = self._metric_card(t("dashboard.month_income"), 1, 0)
        self.expense_card = self._metric_card(t("dashboard.month_expenses"), 1, 1)
        self.net_card = self._metric_card(t("dashboard.net_available"), 1, 2)
        self.wallets_frame = ctk.CTkFrame(self.body, corner_radius=theme.RADIUS,
                                          fg_color=theme.CARD)
        self.wallets_frame.grid(row=2, column=0, columnspan=3, sticky="nsew",
                                padx=(0, 6), pady=(16, 0))
        self.latest_card = ctk.CTkFrame(self.body, corner_radius=theme.RADIUS, fg_color=theme.CARD)
        self.latest_card.grid(row=3, column=0, sticky="nsew", pady=(16, 0), padx=(0, 6))
        self.upcoming_card = ctk.CTkFrame(self.body, corner_radius=theme.RADIUS, fg_color=theme.CARD)
        self.upcoming_card.grid(row=3, column=1, sticky="nsew", pady=(16, 0), padx=6)
        self.category_card = ctk.CTkFrame(self.body, corner_radius=theme.RADIUS, fg_color=theme.CARD)
        self.category_card.grid(row=3, column=2, sticky="nsew", pady=(16, 0), padx=6)

    def _metric_card(self, title: str, row: int, column: int) -> dict:
        frame = ctk.CTkFrame(self.body, corner_radius=theme.RADIUS, fg_color=theme.CARD)
        frame.grid(row=row, column=column, sticky="ew", padx=(0 if column == 0 else 6, 6))
        ctk.CTkLabel(frame, text=title, anchor="w", text_color=theme.TEXT_MUTED
                     ).pack(anchor="w", padx=18, pady=(14, 2))
        value = ctk.CTkLabel(frame, text=format_money(0), anchor="w",
                             font=theme.font(22, "bold"), text_color=theme.TEXT)
        value.pack(anchor="w", padx=18, pady=(0, 14))
        subtitle = ctk.CTkLabel(frame, text="", anchor="w", justify="left", wraplength=260,
                                font=theme.font(11), text_color=theme.TEXT_MUTED)
        subtitle.pack(anchor="w", padx=18, pady=(0, 10))
        frame.bind(
            "<Configure>",
            lambda e, lbl=subtitle: lbl.configure(wraplength=max(140, e.width - 36)),
            add="+",
        )
        return {"frame": frame, "value": value, "subtitle": subtitle}

    def refresh(self) -> None:
        current_month = date.today().strftime("%Y-%m")
        data = self.app.stats.get_dashboard(current_month)
        self.income_card["value"].configure(text=data["total_income_text"])
        self.expense_card["value"].configure(text=data["total_text"])
        self.net_card["value"].configure(text=data["net_text"])
        self.net_card["subtitle"].configure(text=self.app.get_net_available_explanation())
        for child in self.wallets_frame.winfo_children():
            child.destroy()
        if not data["wallets"]:
            empty_card = ctk.CTkFrame(
                self.wallets_frame, corner_radius=8, fg_color=theme.CARD_ALT,
            )
            empty_card.grid(row=0, column=0, columnspan=4, sticky="ew", padx=14, pady=14)
            empty_card.grid_columnconfigure(0, weight=1)
            empty_wallets = ctk.CTkLabel(
                empty_card, text=t("dashboard.no_wallets"),
                anchor="w", justify="left", wraplength=520,
                text_color=theme.TEXT_MUTED, font=theme.font(14),
            )
            empty_wallets.grid(row=0, column=0, sticky="ew", padx=16, pady=(14, 8))
            self._bind_wrap(empty_card, empty_wallets, margin=40)
            cta_txt = t("dashboard.add_first_account_btn")
            self.add_first_account_btn = ctk.CTkButton(
                empty_card, text=cta_txt,
                width=btn_width(cta_txt, font=theme.font(14, "bold"), min_w=190),
                height=36, corner_radius=8, font=theme.font(14, "bold"),
                fg_color=theme.ACCENT, hover_color=theme.ACCENT_HOVER,
                text_color=theme.ON_ACCENT,
                command=self._open_new_wallet,
            )
            self.add_first_account_btn.grid(row=1, column=0, sticky="w", padx=16, pady=(0, 14))
        else:
            self.add_first_account_btn = None
            for index, wallet in enumerate(data["wallets"]):
                column = index % 4
                row = index // 4
                cell = ctk.CTkFrame(self.wallets_frame, height=104, corner_radius=8,
                                    fg_color=theme.CARD_ALT)
                cell.grid(row=row, column=column, sticky="new", padx=12, pady=8)
                cell.grid_propagate(False)
                cell.grid_columnconfigure(0, weight=1)
                wallet_id = wallet.get("id")
                icon_path = (resolve_wallet_icon_path(
                    self.app.db_path, wallet_id, wallet["name"]) if wallet_id else None)
                text_right_pad = 68 if icon_path is not None else 8
                name_lbl = ctk.CTkLabel(
                    cell, text=wallet["name"], anchor="w", justify="left", wraplength=180,
                    font=theme.font(13, "bold"), text_color=theme.TEXT,
                )
                name_lbl.grid(row=0, column=0, sticky="ew", padx=(12, text_right_pad), pady=(10, 0))
                balance = float(str(wallet["balance"]).replace(",", "."))
                ctk.CTkLabel(cell, text=wallet["balance_text"], anchor="w",
                             font=theme.font(18, "bold"),
                             text_color=theme.DANGER if balance < 0 else theme.ACCENT_SOFT
                             ).grid(row=1, column=0, sticky="ew", padx=(12, text_right_pad))
                if not wallet["included_in_net"] or wallet["role"] == "debt_source":
                    ctk.CTkLabel(cell, text=t("common.excluded_from_net"),
                                 anchor="w", font=theme.font(10),
                                 text_color=theme.TEXT_MUTED
                                 ).grid(row=2, column=0, sticky="ew", padx=(12, text_right_pad))
                if icon_path is not None:
                    def update_watermark(_event=None, tile=cell, wid=wallet_id,
                                         path=icon_path):
                        if not tile.winfo_exists():
                            return
                        watermark_size = max(1, round(tile.winfo_height() * 0.60))
                        cache_key = wallet_watermark_cache_key(
                            wid, theme.CURRENT_MODE, watermark_size, path)
                        if getattr(tile, "_watermark_key", None) == cache_key:
                            return
                        bg = _tile_background(tile)
                        image = _cached_wallet_watermark(
                            wid, path, theme.CURRENT_MODE, bg, watermark_size)
                        if image is None:
                            return
                        tile._watermark_key = cache_key
                        old_label = getattr(tile, "_watermark_label", None)
                        if old_label is not None:
                            old_label.destroy()
                        tile._watermark_label = ctk.CTkLabel(
                            tile, text="", image=ctk.CTkImage(
                                light_image=image, dark_image=image,
                                size=(watermark_size, watermark_size)),
                            fg_color=bg)
                        tile._watermark_label.place(
                            relx=1.0, rely=1.0, x=-6, y=-5, anchor="se")

                    cell.bind("<Configure>", update_watermark, add="+")
                    cell.after_idle(update_watermark)
        for column in range(4):
            self.wallets_frame.grid_columnconfigure(column, weight=1, uniform="wallet")
        self._refresh_latest()
        self._refresh_upcoming()
        self._refresh_categories(current_month, data)

    @staticmethod
    def _bind_wrap(card: ctk.CTkFrame, label: ctk.CTkLabel, margin: int = 32) -> None:
        card.bind(
            "<Configure>",
            lambda e, lbl=label, m=margin: (
                lbl.configure(wraplength=max(130, e.width - m)) if lbl.winfo_exists() else None
            ),
            add="+",
        )

    def _refresh_latest(self) -> None:
        for child in self.latest_card.winfo_children():
            child.destroy()
        hdr = ctk.CTkLabel(
            self.latest_card, text=t("dashboard.latest_title"), anchor="w",
            justify="left", wraplength=240,
            font=theme.font(15, "bold"), text_color=theme.TEXT,
        )
        hdr.pack(anchor="w", padx=16, pady=(14, 8))
        self._bind_wrap(self.latest_card, hdr)
        rows = self.app.get_latest_transactions(5)
        if not rows:
            empty = ctk.CTkLabel(
                self.latest_card, text=t("dashboard.latest_empty"),
                anchor="w", justify="left", wraplength=240, text_color=theme.TEXT_MUTED,
            )
            empty.pack(anchor="w", padx=16, pady=12)
            self._bind_wrap(self.latest_card, empty)
            return
        for row in rows:
            line = ctk.CTkFrame(self.latest_card, fg_color="transparent", corner_radius=6,
                                cursor="hand2")
            line.pack(fill="x", padx=12, pady=2)
            display_date = date.fromisoformat(row["date"]).strftime("%d/%m/%Y")
            date_lbl = ctk.CTkLabel(line, text=display_date, width=82, anchor="w",
                                    font=theme.font(12), text_color=theme.TEXT_MUTED,
                                    cursor="hand2")
            date_lbl.pack(side="left", padx=(4, 6), pady=2)
            marker = "⇄" if row["type"] == "transfer" else ("+" if row["type"] == "income" else "−")
            amt_txt = f"{marker} {format_money(abs(row['amount']) / 100)}"
            amt_lbl = ctk.CTkLabel(line, text=amt_txt, anchor="e",
                                   text_color=(theme.ACCENT_SOFT if row["type"] == "income"
                                               else theme.TEXT_MUTED),
                                   font=theme.font(12, "bold"), cursor="hand2")
            amt_lbl.pack(side="right", padx=(6, 4), pady=2)
            name_lbl = ctk.CTkLabel(line, text=row["label"], anchor="w", justify="left",
                                    wraplength=150, font=theme.font(12), cursor="hand2")
            name_lbl.pack(side="left", fill="x", expand=True, pady=2)

            def _on_click(_e=None, kind=row["type"], rid=row.get("id")):
                if rid is not None:
                    self._open_latest_record(kind, rid)

            def _on_enter(_e=None, frame=line):
                if frame.winfo_exists():
                    frame.configure(fg_color=theme.HOVER)

            def _on_leave(_e=None, frame=line):
                if frame.winfo_exists():
                    frame.configure(fg_color="transparent")

            for widget in (line, date_lbl, amt_lbl, name_lbl):
                widget.bind("<Button-1>", _on_click)
                widget.bind("<Enter>", _on_enter)
                widget.bind("<Leave>", _on_leave)

    def _open_new_wallet(self) -> None:
        """Navigate to Settings with the new-account form ready and focused."""
        top = self.winfo_toplevel()
        if hasattr(top, "open_new_wallet"):
            top.open_new_wallet()

    def _open_latest_record(self, kind: str, record_id: int) -> None:
        """Delegate clicking a Latest-transactions row to `MainWindow.open_record`."""
        top = self.winfo_toplevel()
        if hasattr(top, "open_record"):
            top.open_record(kind, record_id)

    def _refresh_upcoming(self) -> None:
        for child in self.upcoming_card.winfo_children():
            child.destroy()
        self.upcoming_card.grid_columnconfigure(0, weight=1)
        self.upcoming_card.grid_rowconfigure(1, weight=1)

        hdr = ctk.CTkLabel(
            self.upcoming_card, text=t("dashboard.upcoming_title"), anchor="w",
            justify="left", wraplength=240,
            font=theme.font(15, "bold"), text_color=theme.TEXT,
        )
        hdr.grid(row=0, column=0, sticky="ew", padx=16, pady=(14, 8))
        self._bind_wrap(self.upcoming_card, hdr)

        upcoming = None
        recurring = getattr(self.app, "recurring", None)
        if recurring is not None and hasattr(recurring, "upcoming"):
            upcoming = recurring.upcoming(UPCOMING_DAYS)
        if not isinstance(upcoming, dict) or "items" not in upcoming:
            upcoming = {"items": [], "projected_net_cents": 0, "projected_net_text": format_money(0)}

        body = ctk.CTkFrame(self.upcoming_card, fg_color="transparent")
        body.grid(row=1, column=0, sticky="nsew", padx=16)
        items = upcoming["items"]
        if not items:
            empty = ctk.CTkLabel(
                body, text=t("dashboard.upcoming_empty"),
                anchor="w", justify="left", wraplength=240, text_color=theme.TEXT_MUTED,
            )
            empty.pack(anchor="w", pady=8)
            self._bind_wrap(self.upcoming_card, empty)
        else:
            for item in items[:UPCOMING_MAX_ROWS]:
                line = ctk.CTkFrame(body, fg_color="transparent")
                line.pack(fill="x", pady=2)
                short_date = date.fromisoformat(item["date"]).strftime("%d/%m")
                date_color = theme.WARNING if item.get("overdue") else theme.TEXT_MUTED
                ctk.CTkLabel(line, text=short_date, width=44, anchor="w",
                             font=theme.font(12), text_color=date_color
                             ).pack(side="left", padx=(0, 6))
                is_inc = item["kind"] == "income"
                sign = "+" if is_inc else "−"
                amt_txt = f"{sign} {format_money(abs(item['amount_cents']) / 100)}"
                ctk.CTkLabel(line, text=amt_txt, anchor="e",
                             text_color=theme.ACCENT_SOFT if is_inc else theme.TEXT_MUTED,
                             font=theme.font(12, "bold")).pack(side="right", padx=(6, 0))
                ctk.CTkLabel(line, text=item["label"], anchor="w", justify="left",
                             wraplength=160, font=theme.font(12)
                             ).pack(side="left", fill="x", expand=True)
            extra = len(items) - UPCOMING_MAX_ROWS
            if extra > 0:
                ctk.CTkLabel(body, text=tn("dashboard.upcoming_more", extra),
                             anchor="w", font=theme.font(11),
                             text_color=theme.TEXT_MUTED).pack(anchor="w", pady=(4, 0))

        footer = ctk.CTkFrame(self.upcoming_card, fg_color="transparent")
        footer.grid(row=2, column=0, sticky="ew", padx=16, pady=(8, 14))
        footer.grid_columnconfigure(0, weight=1)
        ctk.CTkFrame(footer, height=1, fg_color=theme.BORDER
                     ).grid(row=0, column=0, columnspan=2, sticky="ew", pady=(0, 8))
        proj_lbl = ctk.CTkLabel(
            footer, text=t("dashboard.projected_net"), anchor="w",
            justify="left", wraplength=150,
            font=theme.font(12), text_color=theme.TEXT_MUTED,
        )
        proj_lbl.grid(row=1, column=0, sticky="w", padx=(0, 8))
        proj_cents = int(upcoming.get("projected_net_cents", 0))
        proj_color = theme.DANGER if proj_cents < 0 else theme.ACCENT_SOFT
        ctk.CTkLabel(
            footer, text=upcoming.get("projected_net_text", format_money(0)), anchor="e",
            font=theme.font(13, "bold"), text_color=proj_color,
        ).grid(row=1, column=1, sticky="e")

    def _refresh_categories(self, year_month: str, data: dict | None = None) -> None:
        """Render the top-6 category spending bars, reusing `data` from `refresh()` when supplied."""
        from view.widgets.mini_bars import MiniBars
        for child in self.category_card.winfo_children():
            child.destroy()
        hdr = ctk.CTkLabel(
            self.category_card, text=t("dashboard.categories_title"), anchor="w",
            justify="left", wraplength=240,
            font=theme.font(15, "bold"), text_color=theme.TEXT,
        )
        hdr.pack(anchor="w", padx=16, pady=(14, 8))
        self._bind_wrap(self.category_card, hdr)
        if data is None:
            data = self.app.stats.get_dashboard(year_month)
        budgets = {r["category_id"]: r for r in self.app.budgets.list_budgets(year_month)}
        items = []
        for row in sorted(data["breakdown"], key=lambda r: r["amount"], reverse=True)[:6]:
            budget = budgets.get(row.get("category_id"))
            items.append({"name": row["category"], "spent": int(round(row["amount"] * 100)),
                          "spent_text": row["amount_text"],
                          "limit": budget["limit"] * 100 if budget else None,
                          "limit_text": budget and format_money(budget["limit"])})
        bars = MiniBars(self.category_card)
        bars.pack(fill="x", padx=16, pady=(0, 14))
        bars.set_items(items)
