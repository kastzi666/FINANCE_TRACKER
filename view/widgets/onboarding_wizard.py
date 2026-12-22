"""Three-step first-run onboarding wizard (Preferences -> Accounts -> Categories & sources)."""
from __future__ import annotations

from decimal import InvalidOperation
from typing import Callable, Optional

import customtkinter as ctk

from model import constants as C
from model.database import to_cents
from services.currency import DEFAULT_CURRENCY, currency_labels, get_currency
from services.i18n import LANGUAGE_NATIVE_NAMES, get_language, t
from services.starter_packs import (
    PACK_ESSENTIAL,
    PACK_MINIMAL,
    PACK_NONE,
    get_starter_sources,
    get_suggested_accounts,
    pack_counts,
)
from view import theme
from view.widgets.euro_entry import EuroEntry
from view.widgets.form_error import FormError
from view.widgets.popups import _Dialog, show_message
from view.widgets.utils import btn_width, menu_width


class OnboardingWizard(_Dialog):
    """Modal 3-step setup wizard creating initial preferences, accounts, categories, and sources."""

    TOTAL_STEPS = 3

    def __init__(
        self,
        parent,
        app,
        *,
        on_finish: Optional[Callable[[object], None]] = None,
    ):
        super().__init__(parent, t("onboarding.title"))
        self.app = app
        self._on_finish = on_finish
        self._step = 1
        self._finished = False

        prefs = self.app.settings.get_preferences()
        self._selected_lang = prefs.get("language") or get_language()
        self._selected_currency = prefs.get("currency") or get_currency() or DEFAULT_CURRENCY

        # Track default account names so switching language in Step 1 updates unedited rows.
        self._account_defaults_lang = self._selected_lang
        self._account_rows: list[dict] = []
        self._pack_var = ctk.StringVar(value=PACK_ESSENTIAL)
        self._include_sources_var = ctk.BooleanVar(value=True)

        self._build_shell()
        self._build_step1()
        self._build_step2()
        self._build_step3()
        self._show_step(1)

    # ------------------------------------------------------------------
    #  Shell & navigation
    # ------------------------------------------------------------------
    def _build_shell(self) -> None:
        outer = ctk.CTkFrame(self, fg_color="transparent", width=620)
        outer.pack(fill="both", expand=True, padx=24, pady=20)
        outer.grid_columnconfigure(0, weight=1)

        header = ctk.CTkFrame(outer, fg_color="transparent")
        header.grid(row=0, column=0, sticky="ew", pady=(0, 10))
        header.grid_columnconfigure(0, weight=1)

        self.step_title_lbl = ctk.CTkLabel(
            header, text="", anchor="w", justify="left", wraplength=440,
            font=theme.font(18, "bold"), text_color=theme.TEXT,
        )
        self.step_title_lbl.grid(row=0, column=0, sticky="w", padx=(0, 12))

        self.step_indicator_lbl = ctk.CTkLabel(
            header, text="", anchor="e",
            font=theme.font(12, "bold"), text_color=theme.ACCENT_SOFT,
        )
        self.step_indicator_lbl.grid(row=0, column=1, sticky="e")

        self.step_subtitle_lbl = ctk.CTkLabel(
            outer, text="", anchor="w", justify="left", wraplength=570,
            font=theme.font(13), text_color=theme.TEXT_MUTED,
        )
        self.step_subtitle_lbl.grid(row=1, column=0, sticky="ew", pady=(0, 14))

        self._body = ctk.CTkFrame(outer, fg_color="transparent")
        self._body.grid(row=2, column=0, sticky="nsew")
        self._body.grid_columnconfigure(0, weight=1)

        self.form_error = FormError(outer)
        self.form_error.grid(row=3, column=0, sticky="ew", pady=(8, 4))
        self.form_error.clear()

        ctk.CTkFrame(outer, height=1, fg_color=theme.BORDER).grid(
            row=4, column=0, sticky="ew", pady=(8, 12)
        )

        footer = ctk.CTkFrame(outer, fg_color="transparent")
        footer.grid(row=5, column=0, sticky="ew")
        footer.grid_columnconfigure(1, weight=1)

        skip_txt = t("onboarding.btn_skip")
        self.skip_btn = ctk.CTkButton(
            footer, text=skip_txt, width=btn_width(skip_txt, min_w=96), height=36,
            corner_radius=8, fg_color=theme.CARD_ALT, hover_color=theme.HOVER,
            text_color=theme.TEXT, command=self._skip,
        )
        self.skip_btn.grid(row=0, column=0, sticky="w")

        nav_right = ctk.CTkFrame(footer, fg_color="transparent")
        nav_right.grid(row=0, column=2, sticky="e")

        back_txt = t("onboarding.btn_back")
        self.back_btn = ctk.CTkButton(
            nav_right, text=back_txt, width=btn_width(back_txt, min_w=96), height=36,
            corner_radius=8, fg_color=theme.CARD_ALT, hover_color=theme.HOVER,
            text_color=theme.TEXT, command=self._go_back,
        )
        self.back_btn.grid(row=0, column=0, padx=(0, 8))

        next_txt = t("onboarding.btn_next")
        finish_txt = t("onboarding.btn_finish")
        primary_w = max(
            btn_width(next_txt, font=theme.font(14, "bold"), min_w=118),
            btn_width(finish_txt, font=theme.font(14, "bold"), min_w=118),
        )
        self.next_btn = ctk.CTkButton(
            nav_right, text=next_txt, width=primary_w, height=36,
            corner_radius=8, font=theme.font(14, "bold"),
            fg_color=theme.ACCENT, hover_color=theme.ACCENT_HOVER,
            text_color=theme.ON_ACCENT, command=self._go_next,
        )
        self.next_btn.grid(row=0, column=1)

    # ------------------------------------------------------------------
    #  Step 1: Preferences (language & currency)
    # ------------------------------------------------------------------
    def _build_step1(self) -> None:
        frame = ctk.CTkFrame(self._body, fg_color="transparent")
        frame.grid_columnconfigure(1, weight=1)
        self._step1_frame = frame

        self._lang_labels = dict(LANGUAGE_NATIVE_NAMES)
        self._lang_codes = {label: code for code, label in self._lang_labels.items()}
        self._curr_labels = currency_labels()
        self._curr_codes = {label: code for code, label in self._curr_labels.items()}

        pref_w = max(
            menu_width(self._lang_codes, min_w=210),
            menu_width(self._curr_codes, min_w=210),
        )

        ctk.CTkLabel(
            frame, text=t("settings.language_label"), anchor="w",
            text_color=theme.TEXT_MUTED,
        ).grid(row=0, column=0, sticky="w", padx=(0, 14), pady=8)
        self.language_box = ctk.CTkOptionMenu(
            frame, values=list(self._lang_codes), width=pref_w,
            command=self._on_language_selected,
        )
        self.language_box.set(self._lang_labels.get(self._selected_lang, self._lang_labels["en"]))
        self.language_box.grid(row=0, column=1, sticky="w", pady=8)

        ctk.CTkLabel(
            frame, text=t("settings.currency_label"), anchor="w",
            text_color=theme.TEXT_MUTED,
        ).grid(row=1, column=0, sticky="w", padx=(0, 14), pady=8)
        self.currency_box = ctk.CTkOptionMenu(
            frame, values=list(self._curr_codes), width=pref_w,
            command=self._on_currency_selected,
        )
        self.currency_box.set(
            self._curr_labels.get(self._selected_currency, self._curr_labels[DEFAULT_CURRENCY])
        )
        self.currency_box.grid(row=1, column=1, sticky="w", pady=8)

        ctk.CTkLabel(
            frame, text=t("settings.currency_note"), anchor="w", justify="left",
            wraplength=560, font=theme.font(12), text_color=theme.TEXT_MUTED,
        ).grid(row=2, column=0, columnspan=2, sticky="w", pady=(6, 4))

    def _on_language_selected(self, label: str) -> None:
        new_lang = self._lang_codes.get(label, "en")
        if new_lang == self._selected_lang:
            return
        old_defaults = [a["name"] for a in get_suggested_accounts(self._account_defaults_lang)]
        new_defaults = [a["name"] for a in get_suggested_accounts(new_lang)]
        self._selected_lang = new_lang
        self._account_defaults_lang = new_lang
        for idx, row in enumerate(self._account_rows):
            current_txt = row["name_entry"].get().strip()
            if idx < len(old_defaults) and current_txt == old_defaults[idx]:
                row["name_entry"].delete(0, "end")
                row["name_entry"].insert(0, new_defaults[idx])
        self._update_summary()

    def _on_currency_selected(self, label: str) -> None:
        self._selected_currency = self._curr_codes.get(label, DEFAULT_CURRENCY)

    # ------------------------------------------------------------------
    #  Step 2: Suggested accounts
    # ------------------------------------------------------------------
    def _build_step2(self) -> None:
        frame = ctk.CTkFrame(self._body, fg_color="transparent")
        frame.grid_columnconfigure(1, weight=1)
        self._step2_frame = frame

        preset_labels = C.wallet_preset_labels()

        ctk.CTkLabel(
            frame, text=t("onboarding.col_account"), anchor="w",
            font=theme.font(12, "bold"), text_color=theme.TEXT_MUTED,
        ).grid(row=0, column=1, sticky="w", padx=(6, 10), pady=(0, 6))
        ctk.CTkLabel(
            frame, text=t("onboarding.col_type"), anchor="w",
            font=theme.font(12, "bold"), text_color=theme.TEXT_MUTED,
        ).grid(row=0, column=2, sticky="w", padx=(6, 10), pady=(0, 6))
        ctk.CTkLabel(
            frame, text=t("onboarding.col_opening"), anchor="w",
            font=theme.font(12, "bold"), text_color=theme.TEXT_MUTED,
        ).grid(row=0, column=3, sticky="w", padx=(6, 0), pady=(0, 6))

        suggested = get_suggested_accounts(self._selected_lang)
        for row_idx, item in enumerate(suggested, start=1):
            checked_var = ctk.BooleanVar(value=bool(item["checked"]))
            chk = ctk.CTkCheckBox(
                frame, text="", variable=checked_var, width=24,
                command=self._update_summary,
            )
            chk.grid(row=row_idx, column=0, sticky="w", padx=(0, 6), pady=6)

            name_entry = ctk.CTkEntry(frame, width=200, height=34, corner_radius=8)
            name_entry.insert(0, item["name"])
            name_entry.grid(row=row_idx, column=1, sticky="ew", padx=(6, 10), pady=6)

            type_lbl = ctk.CTkLabel(
                frame, text=preset_labels.get(item["preset"], item["preset"]),
                anchor="w", justify="left", wraplength=165,
                font=theme.font(12), text_color=theme.TEXT_MUTED,
            )
            type_lbl.grid(row=row_idx, column=2, sticky="w", padx=(6, 10), pady=6)

            opening = EuroEntry(frame, width=100, allow_negative=True)
            opening.grid(row=row_idx, column=3, sticky="w", padx=(6, 0), pady=6)

            self._account_rows.append({
                "checked": checked_var,
                "checkbox": chk,
                "name_entry": name_entry,
                "preset": item["preset"],
                "opening": opening,
            })

    def _validate_step2(self) -> bool:
        """Validate checked accounts: non-empty names, case-insensitive uniqueness, valid balances."""
        self.form_error.clear()
        seen: set[str] = set()
        for row in self._account_rows:
            if not row["checked"].get():
                continue
            name = row["name_entry"].get().strip()
            if not name:
                self.form_error.show(t("onboarding.err_empty_account"))
                return False
            key = name.casefold()
            if key in seen:
                self.form_error.show(t("onboarding.err_duplicate_account"))
                return False
            seen.add(key)
            raw_open = row["opening"].get().strip()
            if raw_open:
                try:
                    to_cents(raw_open)
                except (ValueError, InvalidOperation):
                    self.form_error.show(t("onboarding.err_invalid_opening", name=name))
                    return False
        return True

    # ------------------------------------------------------------------
    #  Step 3: Categories & income sources
    # ------------------------------------------------------------------
    def _build_step3(self) -> None:
        frame = ctk.CTkFrame(self._body, fg_color="transparent")
        frame.grid_columnconfigure(0, weight=1)
        self._step3_frame = frame

        for idx, (code, label_key) in enumerate((
            (PACK_ESSENTIAL, "onboarding.pack_essential"),
            (PACK_MINIMAL, "onboarding.pack_minimal"),
            (PACK_NONE, "onboarding.pack_none"),
        )):
            rb = ctk.CTkRadioButton(
                frame, text=t(label_key), variable=self._pack_var, value=code,
                command=self._update_summary,
            )
            rb.grid(row=idx, column=0, sticky="w", pady=5)

        self.sources_chk = ctk.CTkCheckBox(
            frame, text=t("onboarding.include_sources"),
            variable=self._include_sources_var, command=self._update_summary,
        )
        self.sources_chk.grid(row=3, column=0, sticky="w", pady=(12, 12))

        summary_card = ctk.CTkFrame(frame, corner_radius=8, fg_color=theme.CARD_ALT)
        summary_card.grid(row=4, column=0, sticky="ew", pady=(2, 4))
        summary_card.grid_columnconfigure(0, weight=1)

        ctk.CTkLabel(
            summary_card, text=t("onboarding.summary_heading"), anchor="w",
            font=theme.font(13, "bold"), text_color=theme.TEXT,
        ).grid(row=0, column=0, sticky="w", padx=14, pady=(10, 4))

        self.summary_lbl = ctk.CTkLabel(
            summary_card, text="", anchor="w", justify="left", wraplength=540,
            font=theme.font(12), text_color=theme.TEXT_MUTED,
        )
        self.summary_lbl.grid(row=1, column=0, sticky="w", padx=14, pady=(0, 10))
        self._update_summary()

    def _update_summary(self) -> None:
        if not hasattr(self, "summary_lbl"):
            return
        wallets_count = sum(1 for r in self._account_rows if r["checked"].get())
        pack = self._pack_var.get()
        cat_count, sub_count = pack_counts(pack, self._selected_lang)
        src_count = len(get_starter_sources(self._selected_lang)) if self._include_sources_var.get() else 0
        if wallets_count + cat_count + sub_count + src_count == 0:
            text = t("onboarding.summary_empty")
        else:
            text = t(
                "onboarding.summary_line",
                wallets=wallets_count,
                categories=cat_count,
                subcategories=sub_count,
                sources=src_count,
            )
        self.summary_lbl.configure(text=text)

    # ------------------------------------------------------------------
    #  Step switching & submission
    # ------------------------------------------------------------------
    def _show_step(self, step: int) -> None:
        self._step = step
        self.form_error.clear()
        for f in (self._step1_frame, self._step2_frame, self._step3_frame):
            f.grid_remove()

        titles = {
            1: (t("onboarding.step1_title"), t("onboarding.step1_subtitle"), self._step1_frame),
            2: (t("onboarding.step2_title"), t("onboarding.step2_subtitle"), self._step2_frame),
            3: (t("onboarding.step3_title"), t("onboarding.step3_subtitle"), self._step3_frame),
        }
        title, subtitle, target = titles[step]
        self.step_title_lbl.configure(text=title)
        self.step_subtitle_lbl.configure(text=subtitle)
        self.step_indicator_lbl.configure(
            text=t("onboarding.step_indicator", step=step, total=self.TOTAL_STEPS)
        )
        target.grid(row=0, column=0, sticky="nsew")

        if step == 1:
            self.back_btn.configure(state="disabled")
        else:
            self.back_btn.configure(state="normal")
        self.next_btn.configure(
            text=t("onboarding.btn_finish") if step == self.TOTAL_STEPS else t("onboarding.btn_next")
        )
        if step == 3:
            self._update_summary()

    def _go_back(self) -> None:
        if self._step > 1:
            self._show_step(self._step - 1)

    def _go_next(self) -> None:
        if self._step == 2 and not self._validate_step2():
            return
        if self._step < self.TOTAL_STEPS:
            self._show_step(self._step + 1)
        else:
            self._finish()

    def build_plan(self) -> dict:
        """Assemble the structured plan dictionary passed to `OnboardingController.apply`."""
        accounts = [
            {
                "name": row["name_entry"].get().strip(),
                "preset": row["preset"],
                "opening_balance": row["opening"].get().strip(),
            }
            for row in self._account_rows
            if row["checked"].get()
        ]
        return {
            "language": self._selected_lang,
            "currency": self._selected_currency,
            "pack_language": self._selected_lang,
            "accounts": accounts,
            "category_pack": self._pack_var.get(),
            "include_sources": bool(self._include_sources_var.get()),
        }

    def _finish(self) -> None:
        self.form_error.clear()
        res = self.app.onboarding.apply(self.build_plan())
        if not res.ok:
            if getattr(res, "validation", False):
                self.form_error.show(res.message)
            else:
                show_message(self, res.message, t("common.error"), "error")
            return
        self._finished = True
        cb, self._on_finish = self._on_finish, None
        self.destroy()
        if cb:
            cb(res)

    def _skip(self) -> None:
        """Mark onboarding done without creating starter items and close the wizard."""
        self.app.onboarding.mark_done()
        self._finished = True
        self.destroy()

    def _cancel(self) -> None:
        if not self._finished:
            self.app.onboarding.mark_done()
        self.destroy()
