"""Settings tab: general preferences, wallet editor, monthly budgets, recurring rules, and CSV import."""
from __future__ import annotations

from decimal import InvalidOperation
from tkinter import TclError, filedialog, ttk

import customtkinter as ctk

from controller.common import format_date_gr, format_eur, parse_date
from controller.recurring_controller import RecurringController
from model import constants as C
from model.database import to_cents
from services.currency import DEFAULT_CURRENCY, currency_labels
from services.i18n import LANGUAGE_NATIVE_NAMES, t, tn
from services.resources import resolve_wallet_icon
from view import theme
from view.base_view import BaseView
from view.widgets.csv_import_dialog import CsvImportDialog
from view.widgets.euro_entry import EuroEntry
from view.widgets.popups import (ask_confirm, ask_text, notify_result, show_message,
                                 show_toast)
from view.widgets.recurring_dialog import RecurringDialog
from view.widgets.tooltip import Tooltip
from view.widgets.utils import btn_width, menu_width

SETTINGS_TREE_STYLE = "Settings.Recurring.Treeview"
PRESET_FLAGS = ("can_receive_income", "can_pay_expenses", "can_repay_debt",
                "tracks_balance", "expense_reduces_balance", "included_in_net")
WALLET_FLAGS = (*PRESET_FLAGS, "debt_source")


def _format_recurring_due_date(raw: str | None) -> str:
    """Format an ISO or legacy DD/MM/YYYY recurring due date as DD/MM/YYYY without double-converting."""
    if not raw:
        return "—"
    try:
        return format_date_gr(parse_date(str(raw)))
    except ValueError:
        return str(raw)


def wallet_list_row_content(name: str, preset: str, balance: str,
                            excluded: bool) -> dict[str, str]:
    return {
        "name": name,
        "details": f"{preset} · {balance}",
        "badge": t("common.excluded_badge") if excluded else "",
    }


def widget_is_inside(widget, container) -> bool:
    """Return True if `widget` is `container` or a descendant of it along the `.master` chain."""
    while widget is not None:
        if widget is container:
            return True
        widget = getattr(widget, "master", None)
    return False


class SettingsView(BaseView):
    """Scrollable settings screen managing preferences, wallets, category/subcategory budgets, and automations."""

    title_key = "nav.settings"

    def build(self) -> None:
        self.body.grid_columnconfigure(0, weight=1)
        self.body.grid_rowconfigure(0, weight=1)
        self.page = ctk.CTkScrollableFrame(self.body, fg_color="transparent")
        self.page.grid(row=0, column=0, sticky="nsew")
        self.page.grid_columnconfigure(0, weight=1)

        self._build_preferences(0)
        self._build_wallet_editor(1)
        self._build_budgets(2)
        self._build_recurring(3)
        self._build_data(4)
        self._load_preferences()
        self._load_wallets()
        self._load_budgets()
        self._load_recurring()

    def _section(self, title: str, row: int) -> ctk.CTkFrame:
        frame = ctk.CTkFrame(self.page, corner_radius=theme.RADIUS, fg_color=theme.CARD)
        frame.grid(row=row, column=0, sticky="ew", pady=(0, 14))
        frame.grid_columnconfigure(0, weight=1)
        ctk.CTkLabel(frame, text=title, anchor="w", font=theme.font(16, "bold"),
                     text_color=theme.TEXT).grid(row=0, column=0, sticky="w",
                                                 padx=18, pady=(16, 10))
        return frame

    def _dirty_label(self, parent, row: int, column: int = 0) -> ctk.CTkLabel:
        label = ctk.CTkLabel(parent, text="", anchor="w", font=theme.font(12),
                             text_color=theme.WARNING)
        label.grid(row=row, column=column, sticky="w", padx=18, pady=(4, 12))
        return label

    def _build_preferences(self, row: int) -> None:
        card = self._section(t("settings.section_general"), row)
        card.grid_columnconfigure(1, weight=1)
        self._language_labels = dict(LANGUAGE_NATIVE_NAMES)
        self._language_keys = {label: code for code, label in self._language_labels.items()}
        self._currency_labels = currency_labels()
        self._currency_keys = {label: code for code, label in self._currency_labels.items()}
        self._theme_labels = C.theme_labels()
        self._theme_keys = {label: key for key, label in self._theme_labels.items()}
        self._tab_labels = C.initial_tab_labels()
        self._tab_keys = {
            label: key for key, label in self._tab_labels.items()
            if key in {"dashboard", "income", "expenses", "transfers", "stats", "debt", "settings"}
        }
        pref_menu_w = max(
            menu_width(self._language_keys, min_w=190),
            menu_width(self._currency_keys, min_w=190),
            menu_width(self._theme_keys, min_w=190),
            menu_width(self._tab_keys, min_w=190),
        )
        self.language_box = ctk.CTkOptionMenu(
            card, values=list(self._language_keys), width=pref_menu_w,
            command=lambda _: self._preferences_changed())
        self.currency_box = ctk.CTkOptionMenu(
            card, values=list(self._currency_keys), width=pref_menu_w,
            command=lambda _: self._preferences_changed())
        self.theme_box = ctk.CTkOptionMenu(
            card, values=list(self._theme_keys), width=pref_menu_w,
            command=lambda _: self._preferences_changed())
        self.initial_tab = ctk.CTkOptionMenu(
            card, values=list(self._tab_keys), width=pref_menu_w,
            command=lambda _: self._preferences_changed())
        self.retention = ctk.CTkEntry(card, width=110)

        # Row 1: Language, Row 2: Currency, Row 3: explanatory note for display-only currency
        ctk.CTkLabel(card, text=t("settings.language_label"), anchor="w",
                     text_color=theme.TEXT_MUTED
                     ).grid(row=1, column=0, sticky="w", padx=(18, 12), pady=5)
        self.language_box.grid(row=1, column=1, sticky="w", padx=(8, 18), pady=5)

        ctk.CTkLabel(card, text=t("settings.currency_label"), anchor="w",
                     text_color=theme.TEXT_MUTED
                     ).grid(row=2, column=0, sticky="w", padx=(18, 12), pady=5)
        self.currency_box.grid(row=2, column=1, sticky="w", padx=(8, 18), pady=5)

        self.currency_note = ctk.CTkLabel(
            card, text=t("settings.currency_note"), anchor="w", justify="left",
            wraplength=560, font=theme.font(12), text_color=theme.TEXT_MUTED,
        )
        self.currency_note.grid(row=3, column=0, columnspan=2, sticky="w", padx=18, pady=(0, 6))

        for index, (label, widget) in enumerate((
                (t("settings.theme"), self.theme_box),
                (t("settings.initial_tab"), self.initial_tab),
                (t("settings.backup_retention"), self.retention)), start=4):
            ctk.CTkLabel(card, text=label, anchor="w", text_color=theme.TEXT_MUTED
                         ).grid(row=index, column=0, sticky="w", padx=(18, 12), pady=5)
            widget.grid(row=index, column=1, sticky="w", padx=(8, 18), pady=5)
        self.auto_backup = ctk.CTkCheckBox(
            card, text=t("settings.auto_backup"),
            command=self._preferences_changed)
        self.warn_negative = ctk.CTkCheckBox(
            card, text=t("settings.warn_negative"),
            command=self._preferences_changed)
        self.auto_backup.grid(row=7, column=0, columnspan=2, sticky="w", padx=18, pady=6)
        self.warn_negative.grid(row=8, column=0, columnspan=2, sticky="w", padx=18, pady=6)
        self.preferences_dirty = self._dirty_label(card, 9)
        save_pref_txt = t("settings.save_preferences")
        self.preferences_save = ctk.CTkButton(
            card, text=save_pref_txt, width=btn_width(save_pref_txt, min_w=150),
            command=self._save_preferences)
        self.preferences_save.grid(row=9, column=1, sticky="e", padx=18, pady=(4, 12))
        Tooltip(self.preferences_save, t("common.save_shortcut"))
        self.retention.bind("<KeyRelease>", lambda _: self._preferences_changed())

    def _preferences_form(self) -> dict[str, str]:
        return {
            "language": self._language_keys.get(self.language_box.get(), "en"),
            "currency": self._currency_keys.get(self.currency_box.get(), DEFAULT_CURRENCY),
            "theme": self._theme_keys.get(self.theme_box.get(), "dark"),
            "initial_tab": self._tab_keys.get(self.initial_tab.get(), "dashboard"),
            "backup_retention": self.retention.get(),
            "auto_backup": "true" if self.auto_backup.get() else "false",
            "warn_negative_balance": "true" if self.warn_negative.get() else "false",
        }

    def _load_preferences(self) -> None:
        values = self.app.settings.get_preferences()
        lang_label = self._language_labels.get(
            values.get("language", "en"), self._language_labels["en"])
        self.language_box.set(lang_label)
        curr_label = self._currency_labels.get(
            values.get("currency", DEFAULT_CURRENCY),
            self._currency_labels[DEFAULT_CURRENCY],
        )
        self.currency_box.set(curr_label)
        self.theme_box.set(self._theme_labels.get(values["theme"], self._theme_labels["dark"]))
        default_tab = self._tab_labels["dashboard"]
        tab_label = self._tab_labels.get(values["initial_tab"], default_tab)
        self.initial_tab.set(tab_label if tab_label in self._tab_keys else default_tab)
        self.retention.delete(0, "end")
        self.retention.insert(0, values["backup_retention"])
        (self.auto_backup.select if values["auto_backup"] == "true"
         else self.auto_backup.deselect)()
        (self.warn_negative.select if values["warn_negative_balance"] == "true"
         else self.warn_negative.deselect)()
        self._preferences_baseline = self._preferences_form()
        self._preferences_changed()

    def _preferences_changed(self) -> None:
        dirty = (hasattr(self, "_preferences_baseline")
                 and self._preferences_form() != self._preferences_baseline)
        self.preferences_dirty.configure(
            text=t("common.unsaved_changes") if dirty else "")
        self.preferences_save.configure(
            fg_color=theme.WARNING if dirty else theme.ACCENT,
            hover_color=theme.WARNING if dirty else theme.ACCENT_HOVER,
            text_color=theme.ON_WARNING if dirty else theme.ON_ACCENT)

    def _save_preferences(self) -> None:
        if notify_result(self, self.app.settings.save_preferences(self._preferences_form())):
            root = self.winfo_toplevel()
            if hasattr(root, "rebuild_ui"):
                root.rebuild_ui()
            elif hasattr(root, "apply_saved_theme"):
                root.apply_saved_theme()
            else:
                self._load_preferences()

    def _build_wallet_editor(self, row: int) -> None:
        card = self._section(t("settings.section_wallets"), row)
        card.grid_columnconfigure(0, minsize=230)
        card.grid_columnconfigure(1, weight=1)
        self.wallet_list = ctk.CTkScrollableFrame(card, width=212, height=300,
                                                 fg_color=theme.CARD_ALT)
        self.wallet_list.grid(row=1, column=0, rowspan=2, sticky="nsew",
                              padx=(18, 8), pady=(0, 12))
        self.wallet_editor = ctk.CTkFrame(card, fg_color="transparent")
        self.wallet_editor.grid(row=1, column=1, sticky="nsew", padx=(8, 18), pady=(0, 8))
        self.wallet_editor.grid_columnconfigure(1, weight=1)
        self.wallet_editor_title = ctk.CTkLabel(
            self.wallet_editor, text=t("settings.new_wallet_title"), anchor="w",
            font=theme.font(14, "bold"), text_color=theme.TEXT)
        self.wallet_editor_title.grid(row=0, column=0, columnspan=2, sticky="w", pady=(0, 6))
        ctk.CTkLabel(self.wallet_editor, text=t("settings.wallet_name"), anchor="w",
                     text_color=theme.TEXT_MUTED).grid(row=1, column=0, sticky="w",
                                                        padx=(0, 12), pady=5)
        self.wallet_name = ctk.CTkEntry(
            self.wallet_editor, placeholder_text=t("settings.wallet_name_placeholder"))
        self.wallet_name.grid(row=1, column=1, sticky="ew", padx=(8, 0), pady=5)
        ctk.CTkLabel(self.wallet_editor, text=t("settings.wallet_type"), anchor="w",
                     text_color=theme.TEXT_MUTED).grid(row=2, column=0, sticky="w",
                                                        padx=(0, 12), pady=5)
        self._preset_labels = C.wallet_preset_labels()
        self._preset_descriptions = C.wallet_preset_descriptions()
        self._preset_codes_by_label = {
            label: code for code, label in self._preset_labels.items()
        }
        base_preset_vals = [self._preset_labels[c] for c in C.WALLET_BASE_PRESETS]
        self.wallet_preset = ctk.CTkOptionMenu(
            self.wallet_editor, values=base_preset_vals,
            width=menu_width(list(self._preset_labels.values()), min_w=240),
            command=self._apply_wallet_preset)
        self.wallet_preset.grid(row=2, column=1, sticky="ew", padx=(8, 0), pady=5)
        self.wallet_preset_desc = ctk.CTkLabel(
            self.wallet_editor,
            text=self._preset_descriptions[C.WALLET_PRESET_STANDARD],
            anchor="w", justify="left", wraplength=340,
            font=theme.font(12), text_color=theme.TEXT_MUTED,
        )
        self.wallet_preset_desc.grid(row=3, column=1, sticky="ew", padx=(8, 0), pady=(0, 4))
        adv_txt = t("settings.advanced_collapsed")
        self.advanced_toggle = ctk.CTkButton(
            self.wallet_editor, text=adv_txt,
            width=btn_width(adv_txt, min_w=240), height=32,
            fg_color=theme.CARD_ALT, hover_color=theme.HOVER, text_color=theme.TEXT,
            command=self._toggle_wallet_advanced)
        self.advanced_toggle.grid(row=4, column=0, columnspan=2, sticky="w", pady=(4, 2))
        self.advanced_frame = ctk.CTkFrame(self.wallet_editor, fg_color=theme.CARD_ALT,
                                           corner_radius=8)
        self.advanced_frame.grid(row=5, column=0, columnspan=2, sticky="ew", pady=4)
        self.advanced_frame.grid_columnconfigure(0, weight=1)
        self.checks: dict[str, ctk.CTkCheckBox] = {}
        options = (
            ("can_receive_income", t("settings.flag_can_receive_income")),
            ("can_pay_expenses", t("settings.flag_can_pay_expenses")),
            ("can_repay_debt", t("settings.flag_can_repay_debt")),
            ("tracks_balance", t("settings.flag_tracks_balance")),
            ("expense_reduces_balance", t("settings.flag_expense_reduces_balance")),
            ("included_in_net", t("settings.flag_included_in_net")),
            ("debt_source", t("settings.flag_debt_source")),
        )
        for index, (key, label) in enumerate(options):
            checkbox = ctk.CTkCheckBox(
                self.advanced_frame, text=label, command=self._on_wallet_flag_toggled)
            checkbox.grid(row=index, column=0, sticky="w", padx=12, pady=3)
            self.checks[key] = checkbox
        self.advanced_frame.grid_remove()
        ctk.CTkLabel(self.wallet_editor, text=t("settings.opening_balance"), anchor="w",
                     text_color=theme.TEXT_MUTED).grid(row=6, column=0, sticky="w",
                                                        padx=(0, 10), pady=5)
        opening_row = ctk.CTkFrame(self.wallet_editor, fg_color="transparent")
        opening_row.grid(row=6, column=1, sticky="w", padx=(6, 0), pady=5)
        self.opening_balance = EuroEntry(opening_row, width=102, allow_negative=True)
        self.opening_balance.grid(row=0, column=0, sticky="w")
        self.opening_balance.entry.bind("<KeyRelease>", lambda _: self._wallet_changed())
        corr_txt = t("settings.correct_balance_btn")
        self.correct_balance_btn = ctk.CTkButton(
            opening_row, text=corr_txt, width=btn_width(corr_txt, min_w=120, pad=22), height=32,
            fg_color=theme.CARD_ALT, hover_color=theme.HOVER, text_color=theme.TEXT,
            command=self._correct_balance)
        self.correct_balance_btn.grid(row=0, column=1, sticky="w", padx=(8, 0))
        controls = ctk.CTkFrame(self.wallet_editor, fg_color="transparent")
        controls.grid(row=7, column=0, columnspan=2, sticky="w", pady=5)
        choose_txt = t("settings.choose_icon_btn")
        self.choose_icon_btn = ctk.CTkButton(
            controls, text=choose_txt, width=btn_width(choose_txt, min_w=130), height=32,
            fg_color=theme.CARD_ALT, hover_color=theme.HOVER, text_color=theme.TEXT,
            command=self._choose_wallet_icon)
        self.choose_icon_btn.pack(side="left", padx=(0, 8))
        rm_txt = t("settings.remove_icon_btn")
        self.remove_icon_btn = ctk.CTkButton(
            controls, text=rm_txt, width=btn_width(rm_txt, min_w=130), height=32,
            fg_color=theme.CARD_ALT, hover_color=theme.HOVER, text_color=theme.TEXT,
            command=self._remove_wallet_icon)
        self.remove_icon_btn.pack(side="left")
        actions = ctk.CTkFrame(self.wallet_editor, fg_color="transparent")
        actions.grid(row=8, column=0, columnspan=2, sticky="w", pady=(6, 4))
        new_txt = t("common.new")
        ctk.CTkButton(
            actions, text=new_txt, width=btn_width(new_txt, min_w=80),
            command=self._new_wallet
        ).pack(side="left", padx=(0, 8))
        save_w_txt = t("settings.save_wallet")
        self.wallet_save = ctk.CTkButton(
            actions, text=save_w_txt, width=btn_width(save_w_txt, min_w=140),
            command=self._save_wallet)
        self.wallet_save.pack(side="left", padx=(0, 8))
        Tooltip(self.wallet_save, t("common.save_shortcut"))
        del_txt = t("common.delete")
        ctk.CTkButton(
            actions, text=del_txt, width=btn_width(del_txt, min_w=90),
            fg_color=theme.DANGER_SOLID, hover_color=theme.DANGER_SOLID_HOVER,
            text_color=theme.ON_DANGER,
            command=self._delete_wallet
        ).pack(side="left")
        note_lbl = ctk.CTkLabel(
            self.wallet_editor,
            text=t("settings.wallets_history_note"),
            anchor="w", justify="left", wraplength=420, text_color=theme.TEXT_MUTED
        )
        note_lbl.grid(row=9, column=0, columnspan=2, sticky="ew", pady=(0, 2))
        self.wallet_editor.bind(
            "<Configure>",
            lambda e, lbl=note_lbl, desc=self.wallet_preset_desc: (
                lbl.configure(wraplength=max(240, e.width - 12)),
                desc.configure(wraplength=max(180, e.width - 160)),
            ),
            add="+",
        )
        self.wallet_dirty = self._dirty_label(self.wallet_editor, 10, 0)
        self.wallet_name.bind("<KeyRelease>", lambda _: self._wallet_changed())
        self._wallet_images: list = []
        self._wallet_buttons: dict[str, ctk.CTkFrame] = {}
        self._wallet_tooltips: list[Tooltip] = []
        self._wallets_by_id: dict[str, dict] = {}
        self._current_wallet_id: str | None = None

    def _toggle_wallet_advanced(self) -> None:
        if self.advanced_frame.winfo_manager():
            self.advanced_frame.grid_remove()
            self.advanced_toggle.configure(text=t("settings.advanced_collapsed"))
        else:
            self.advanced_frame.grid()
            self.advanced_toggle.configure(text=t("settings.advanced_expanded"))

    def _set_wallet_preset_ui(self, preset_code: str) -> None:
        """Update the account-type dropdown items, active selection, and description.

        `Custom` is included in the dropdown only when `preset_code` is `custom` so
        new/standard accounts see the three clean types while legacy custom flag
        combinations remain intact during editing.
        """
        codes = list(C.WALLET_BASE_PRESETS)
        if preset_code == C.WALLET_PRESET_CUSTOM:
            codes.append(C.WALLET_PRESET_CUSTOM)
        self.wallet_preset.configure(values=[self._preset_labels[c] for c in codes])
        self.wallet_preset.set(self._preset_labels.get(preset_code, preset_code))
        self.wallet_preset_desc.configure(
            text=self._preset_descriptions.get(preset_code, ""))

    def _on_wallet_flag_toggled(self) -> None:
        """Recompute the account type from individual flags whenever a flag checkbox changes."""
        preset_code = self.app.settings.detect_wallet_preset(self._wallet_values())
        self._set_wallet_preset_ui(preset_code)
        self._wallet_changed()

    def _apply_wallet_preset(self, name_or_code: str) -> None:
        """Apply the selected account type's capability flags and refresh the description."""
        code = self._preset_codes_by_label.get(name_or_code, name_or_code)
        flags = C.WALLET_PRESETS.get(code)
        if flags is None:
            self._set_wallet_preset_ui(code)
            self._wallet_changed()
            return
        for key, value in zip(PRESET_FLAGS, flags[:6]):
            (self.checks[key].select if value else self.checks[key].deselect)()
        (self.checks["debt_source"].select if flags[6] == C.ROLE_DEBT_SOURCE
         else self.checks["debt_source"].deselect)()
        self._set_wallet_preset_ui(code)
        self._wallet_changed()

    def _wallet_values(self) -> dict:
        return {key: bool(widget.get()) for key, widget in self.checks.items()}

    def _wallet_snapshot(self) -> tuple:
        return (self.wallet_name.get().strip(), self.opening_balance.get(),
                tuple(self._wallet_values()[key] for key in WALLET_FLAGS))

    def _wallet_changed(self) -> None:
        dirty = (hasattr(self, "_wallet_baseline")
                 and self._wallet_snapshot() != self._wallet_baseline)
        self.wallet_dirty.configure(text=t("common.unsaved_changes") if dirty else "")
        self.wallet_save.configure(
            fg_color=theme.WARNING if dirty else theme.ACCENT,
            hover_color=theme.WARNING if dirty else theme.ACCENT_HOVER,
            text_color=theme.ON_WARNING if dirty else theme.ON_ACCENT)

    def _load_wallets(self, select_id: str | None = None) -> None:
        wallets = self.app.settings.get_wallets_with_balances()
        self._wallets_by_id = {wallet["id"]: wallet for wallet in wallets}
        for child in self.wallet_list.winfo_children():
            child.destroy()
        self._wallet_buttons.clear()
        self._wallet_tooltips.clear()
        self._wallet_images.clear()
        for wallet_id, wallet in self._wallets_by_id.items():
            preset_code = self.app.settings.get_wallet_preset(wallet)
            preset_label = self._preset_labels.get(preset_code, preset_code)
            balance_text = format_eur(wallet["balance"])
            excluded = (not wallet["included_in_net"] or wallet["role"] == C.ROLE_DEBT_SOURCE)
            content = wallet_list_row_content(wallet["name"], preset_label, balance_text, excluded)
            image = resolve_wallet_icon(self.app.db_path, wallet_id, wallet["name"])
            if image is not None:
                self._wallet_images.append(image)
            row = ctk.CTkFrame(self.wallet_list, height=72, corner_radius=8,
                               fg_color=theme.CARD_ALT)
            row.pack(fill="x", padx=4, pady=3)
            row.pack_propagate(False)
            row.grid_columnconfigure(1, weight=1)
            click_targets = [row]
            if image is not None:
                icon_label = ctk.CTkLabel(row, text="", image=image)
                icon_label.grid(row=0, column=0, rowspan=2, padx=(8, 6), pady=5, sticky="w")
                click_targets.append(icon_label)
            text_pad = 0 if image is not None else 8
            name_width = 115 if image is not None and content["badge"] else (
                155 if content["badge"] else 195)
            name_label = ctk.CTkLabel(
                row, text=content["name"], anchor="nw", justify="left",
                font=theme.font(12, "bold"), text_color=theme.TEXT, wraplength=name_width)
            name_label.grid(row=0, column=1, sticky="nsew", padx=(text_pad, 4), pady=(5, 0))
            details = ctk.CTkLabel(
                row, text=content["details"], anchor="w", font=theme.font(11),
                text_color=theme.DANGER if wallet["balance"] < 0 else theme.TEXT_MUTED)
            details.grid(row=1, column=1, columnspan=2, sticky="ew",
                         padx=(text_pad, 8), pady=(0, 5))
            if content["badge"]:
                badge = ctk.CTkLabel(
                    row, text=content["badge"], anchor="e", width=98,
                    font=theme.font(9), text_color=theme.TEXT_MUTED)
                badge.grid(row=0, column=2, sticky="ne", padx=(0, 8), pady=(7, 0))
                self._wallet_tooltips.append(Tooltip(badge, t("common.excluded_from_net")))
                click_targets.append(badge)
            self._wallet_tooltips.append(Tooltip(name_label, content["name"]))
            self._wallet_tooltips.append(Tooltip(details, content["details"]))
            select = lambda _event=None, selected=wallet_id: self._select_wallet(selected)
            for widget in (*click_targets, name_label, details):
                widget.bind("<Button-1>", select, add="+")
            name_label.bind("<Configure>", lambda event, label=name_label: (
                label.configure(wraplength=max(70, event.width - 4))
                if label.cget("wraplength") != max(70, event.width - 4) else None), add="+")
            self._wallet_buttons[wallet_id] = row
        selected_id = select_id if select_id in self._wallets_by_id else (
            next(iter(self._wallets_by_id), None))
        if selected_id:
            self._select_wallet(selected_id)
        else:
            self._new_wallet()

    def _select_wallet(self, wallet_id: str) -> None:
        wallet = self._wallets_by_id.get(wallet_id)
        if wallet is None:
            return
        self._current_wallet_id = wallet_id
        self.wallet_editor_title.configure(text=wallet["name"])
        self.wallet_name.delete(0, "end")
        self.wallet_name.insert(0, wallet["name"])
        for key in PRESET_FLAGS:
            (self.checks[key].select if wallet[key] else self.checks[key].deselect)()
        (self.checks["debt_source"].select if wallet["role"] == C.ROLE_DEBT_SOURCE
         else self.checks["debt_source"].deselect)()
        self.opening_balance.set(wallet["opening_balance_cents"] / 100)
        preset_code = self.app.settings.get_wallet_preset(wallet)
        self._set_wallet_preset_ui(preset_code)
        self.advanced_frame.grid_remove()
        self.advanced_toggle.configure(text=t("settings.advanced_collapsed"))
        self.correct_balance_btn.configure(
            state="normal" if wallet["tracks_balance"] else "disabled")
        self.choose_icon_btn.configure(state="normal")
        self.remove_icon_btn.configure(state="normal")
        for current_id, button in self._wallet_buttons.items():
            button.configure(fg_color=theme.NAV_ACTIVE if current_id == wallet_id else theme.CARD_ALT)
        self._wallet_baseline = self._wallet_snapshot()
        self._wallet_changed()

    def _new_wallet(self) -> None:
        self._current_wallet_id = None
        self.wallet_editor_title.configure(text=t("settings.new_wallet_title"))
        self.wallet_name.delete(0, "end")
        self.opening_balance.set(0)
        standard_flags = C.WALLET_PRESETS[C.WALLET_PRESET_STANDARD]
        for key, value in zip(PRESET_FLAGS, standard_flags[:6]):
            (self.checks[key].select if value else self.checks[key].deselect)()
        (self.checks["debt_source"].select if standard_flags[6] == C.ROLE_DEBT_SOURCE
         else self.checks["debt_source"].deselect)()
        self._set_wallet_preset_ui(C.WALLET_PRESET_STANDARD)
        self.advanced_frame.grid_remove()
        self.advanced_toggle.configure(text=t("settings.advanced_collapsed"))
        self.correct_balance_btn.configure(state="disabled")
        self.choose_icon_btn.configure(state="disabled")
        self.remove_icon_btn.configure(state="disabled")
        self._wallet_baseline = self._wallet_snapshot()
        self._wallet_changed()

    def _save_wallet(self) -> None:
        values = self._wallet_values()
        values["opening_balance"] = self.opening_balance.get() or "0"
        result = self.app.settings.save_wallet(
            self._current_wallet_id, self.wallet_name.get(), values)
        if notify_result(self, result):
            self._load_wallets(result.data)

    def _delete_wallet(self) -> None:
        if not self._current_wallet_id:
            show_message(self, t("settings.select_wallet_msg"), t("common.warning"), "warning")
            return
        if ask_confirm(self, t("settings.delete_wallet_confirm"),
                       title=t("settings.delete_wallet_title"),
                       confirm_text=t("common.delete")):
            result = self.app.settings.delete_wallet(self._current_wallet_id)
            if notify_result(self, result):
                self._load_wallets()

    def _correct_balance(self) -> None:
        wallet = self._wallets_by_id.get(self._current_wallet_id)
        if wallet is None:
            show_message(self, t("settings.select_wallet_msg"), t("common.warning"), "warning")
            return
        if not wallet["tracks_balance"]:
            show_message(self, t("settings.correct_untracked_msg"),
                         t("settings.correct_unavailable_title"), "warning")
            return
        actual_text = ask_text(
            self, t("settings.correct_prompt"),
            title=t("settings.correct_title"), confirm_text=t("common.continue"),
            placeholder="0,00", initial=f"{wallet['balance']:.2f}".replace(".", ","))
        if actual_text is None:
            return
        try:
            actual_cents = to_cents(actual_text)
        except (ValueError, InvalidOperation) as error:
            show_message(self, str(error), t("settings.invalid_balance_title"), "error")
            return
        current_cents = round(wallet["balance"] * 100)
        summary = t(
            "settings.correct_summary",
            current=format_eur(current_cents / 100),
            new=format_eur(actual_cents / 100),
            diff=format_eur((actual_cents - current_cents) / 100),
        )
        if ask_confirm(self, summary, title=t("settings.correct_confirm_title"),
                       confirm_text=t("settings.correct_confirm_btn")):
            result = self.app.settings.correct_wallet_balance(self._current_wallet_id, actual_text)
            if notify_result(self, result):
                self._load_wallets(self._current_wallet_id)

    def _choose_wallet_icon(self) -> None:
        if not self._current_wallet_id:
            return
        path = filedialog.askopenfilename(
            parent=self, title=t("settings.choose_icon_title"),
            filetypes=[(t("settings.icon_filetypes"), "*.png *.jpg *.jpeg")])
        if not path:
            return
        result = self.app.settings.save_wallet_icon(self._current_wallet_id, path)
        if notify_result(self, result):
            self._load_wallets(self._current_wallet_id)

    def _remove_wallet_icon(self) -> None:
        if self._current_wallet_id:
            result = self.app.settings.remove_wallet_icon(self._current_wallet_id)
            if notify_result(self, result):
                self._load_wallets(self._current_wallet_id)

    def _build_budgets(self, row: int) -> None:
        card = self._section(t("settings.section_budgets"), row)
        ctk.CTkLabel(card, text=t("settings.budgets_hint"),
                     anchor="w", justify="left", wraplength=620, font=theme.font(12),
                     text_color=theme.TEXT_MUTED
                     ).grid(row=1, column=0, sticky="w", padx=18, pady=(0, 8))
        self.budget_rows = ctk.CTkFrame(card, fg_color="transparent")
        self.budget_rows.grid(row=2, column=0, sticky="ew", padx=18, pady=(0, 12))
        self.budget_rows.grid_columnconfigure(0, weight=1)
        self._budget_entries: dict[int, EuroEntry] = {}
        self._sub_budget_entries: dict[int, EuroEntry] = {}
        self._budget_status: dict[int, dict] = {}
        self._budget_sections: dict[int, dict] = {}
        self._budget_expanded: set[int] = set()

    def _load_budgets(self) -> None:
        for child in self.budget_rows.winfo_children():
            child.destroy()
        self._budget_entries.clear()
        self._sub_budget_entries.clear()
        self._budget_sections.clear()
        status = self.app.budgets.get_budget_status()
        self._budget_status = {item["id"]: item for item in status}
        self._budget_expanded &= set(self._budget_status)
        for index, item in enumerate(status):
            self._build_budget_category(index, item)
        if not status:
            ctk.CTkLabel(self.budget_rows, text=t("settings.no_categories"),
                         text_color=theme.TEXT_MUTED).grid(row=0, column=0, sticky="w")

    def _budget_controls(self, parent, limit_cents, on_save, on_clear) -> EuroEntry:
        """Limit entry + Save/Clear on columns 1-3 of `parent` (column 0 = title)."""
        entry = EuroEntry(parent, width=130)
        entry.grid(row=0, column=1, sticky="e", padx=8, pady=4)
        if limit_cents:
            entry.set(limit_cents / 100)
        entry.entry.bind("<Return>", lambda _e: on_save())
        save_txt = t("common.save")
        clear_txt = t("common.clear")
        ctk.CTkButton(
            parent, text=save_txt, width=btn_width(save_txt, min_w=96), command=on_save
        ).grid(row=0, column=2, padx=4, pady=4)
        ctk.CTkButton(
            parent, text=clear_txt, width=btn_width(clear_txt, min_w=96),
            fg_color=theme.CLEAR_BG, hover_color=theme.HOVER,
            text_color=theme.TEXT, command=on_clear
        ).grid(row=0, column=3, padx=4, pady=4)
        return entry

    def _build_budget_category(self, index: int, item: dict) -> None:
        category_id = item["id"]
        box = ctk.CTkFrame(self.budget_rows, corner_radius=8, fg_color=theme.CARD_ALT)
        box.grid(row=index, column=0, sticky="ew", pady=3)
        box.grid_columnconfigure(0, weight=1)
        header = ctk.CTkFrame(box, fg_color="transparent")
        header.grid(row=0, column=0, sticky="ew", padx=6)
        header.grid_columnconfigure(0, weight=1)
        toggle = ctk.CTkButton(
            header, text="", anchor="w", height=32, fg_color="transparent",
            hover_color=theme.HOVER, text_color=theme.TEXT, font=theme.font(14, "bold"),
            command=lambda: self._toggle_budget_category(category_id))
        toggle.grid(row=0, column=0, sticky="ew", padx=(0, 8), pady=4)
        self._budget_entries[category_id] = self._budget_controls(
            header, item["limit_cents"],
            lambda: self._save_budget(category_id), lambda: self._clear_budget(category_id))
        warning = ctk.CTkLabel(
            box, text=t("settings.budget_sum_warning"),
            anchor="w", justify="left", wraplength=620, font=theme.font(12),
            text_color=theme.WARNING)
        warning.grid(row=1, column=0, sticky="w", padx=14)
        body = ctk.CTkFrame(box, fg_color="transparent")
        body.grid(row=2, column=0, sticky="ew", padx=(28, 6), pady=(0, 6))
        body.grid_columnconfigure(0, weight=1)
        self._budget_sections[category_id] = {
            "toggle": toggle, "warning": warning, "body": body,
            "built": False, "name": item["name"]}
        self._refresh_budget_warning(category_id)
        self._set_budget_expanded(category_id, category_id in self._budget_expanded)

    def _refresh_budget_warning(self, category_id: int) -> None:
        warning = self._budget_sections[category_id]["warning"]
        if self.app.budgets.subcategory_limits_sum_exceeds_category(category_id):
            warning.grid()
        else:
            warning.grid_remove()

    def _toggle_budget_category(self, category_id: int) -> None:
        self._set_budget_expanded(category_id, category_id not in self._budget_expanded)

    def _set_budget_expanded(self, category_id: int, expanded: bool) -> None:
        section = self._budget_sections[category_id]
        section["toggle"].configure(
            text=f"{'▴' if expanded else '▾'}  {section['name']}")
        if expanded:
            if not section["built"]:                      # lazy: subcategory rows on first expand
                self._build_budget_subcategories(category_id)
            section["body"].grid()
            self._budget_expanded.add(category_id)
        else:
            section["body"].grid_remove()
            self._budget_expanded.discard(category_id)

    def _build_budget_subcategories(self, category_id: int) -> None:
        section = self._budget_sections[category_id]
        subs = self._budget_status[category_id]["subcategories"]
        for index, sub in enumerate(subs):
            row = ctk.CTkFrame(section["body"], fg_color="transparent")
            row.grid(row=index, column=0, sticky="ew")
            row.grid_columnconfigure(0, weight=1)
            ctk.CTkLabel(row, text=sub["name"], anchor="w", text_color=theme.TEXT
                         ).grid(row=0, column=0, sticky="ew", padx=(0, 8), pady=4)
            sub_id = sub["id"]
            self._sub_budget_entries[sub_id] = self._budget_controls(
                row, sub["limit_cents"],
                lambda s=sub_id: self._save_sub_budget(s),
                lambda s=sub_id: self._clear_sub_budget(s))
        if not subs:
            ctk.CTkLabel(section["body"], text=t("settings.no_subcategories"),
                         text_color=theme.TEXT_MUTED).grid(row=0, column=0, sticky="w", pady=4)
        section["built"] = True

    def _save_sub_budget(self, subcategory_id: int) -> None:
        result = self.app.budgets.set_subcategory_limit(
            subcategory_id, self._sub_budget_entries[subcategory_id].get())
        if notify_result(self, result):
            self._load_budgets()

    def _clear_sub_budget(self, subcategory_id: int) -> None:
        if notify_result(self, self.app.budgets.clear_subcategory_limit(subcategory_id)):
            self._load_budgets()

    def _save_budget(self, category_id: int) -> None:
        result = self.app.budgets.set_limit(category_id, self._budget_entries[category_id].get())
        if notify_result(self, result):
            self._load_budgets()

    def _clear_budget(self, category_id: int) -> None:
        result = self.app.budgets.clear_limit(category_id)
        if notify_result(self, result):
            self._load_budgets()

    def _build_recurring(self, row: int) -> None:
        card = self._section(t("settings.section_recurring"), row)
        card.grid_columnconfigure(0, weight=1)
        self._style_recurring_tree()
        self.recurring_tree = ttk.Treeview(
            card, columns=("kind", "description", "amount", "frequency", "next", "status"),
            show="headings", height=6, style=SETTINGS_TREE_STYLE)
        for key, label, width, anchor in (
                ("kind", t("settings.rec_col_kind"), 90, "w"),
                ("description", t("settings.rec_col_desc"), 260, "w"),
                ("amount", t("settings.rec_col_amount"), 120, "e"),
                ("frequency", t("settings.rec_col_freq"), 120, "w"),
                ("next", t("settings.rec_col_next"), 120, "w"),
                ("status", t("settings.rec_col_status"), 180, "w")):
            self.recurring_tree.heading(key, text=label, anchor=anchor)
            self.recurring_tree.column(key, width=width, minwidth=80,
                                       anchor=anchor, stretch=key == "description")
        self.recurring_tree.grid(row=1, column=0, sticky="ew", padx=(18, 0), pady=(0, 4))
        self.recurring_scroll = ctk.CTkScrollbar(card, command=self.recurring_tree.yview)
        self.recurring_tree.configure(yscrollcommand=self.recurring_scroll.set)
        self.recurring_scroll.grid(row=1, column=1, sticky="ns", padx=(4, 18), pady=(0, 4))
        actions = ctk.CTkFrame(card, fg_color="transparent")
        actions.grid(row=2, column=0, columnspan=2, sticky="w", padx=18, pady=(8, 14))
        for idx, (txt, cmd, danger) in enumerate((
            (t("common.new_f"), self._new_recurring, False),
            (t("common.edit"), self._edit_recurring, False),
            (t("common.delete"), self._delete_recurring, True),
            (t("settings.rec_toggle"), self._toggle_recurring, False),
            (t("settings.rec_generate_now"), self._generate_recurring, False),
        )):
            kw = ({"fg_color": theme.DANGER_SOLID, "hover_color": theme.DANGER_SOLID_HOVER,
                   "text_color": theme.ON_DANGER}
                  if danger else {})
            ctk.CTkButton(
                actions, text=txt, width=btn_width(txt, min_w=72, pad=24),
                command=cmd, **kw
            ).pack(side="left", padx=(0 if idx == 0 else 4, 4))

    def _style_recurring_tree(self) -> None:
        style = ttk.Style(self)
        style.theme_use("clam")
        style.configure(SETTINGS_TREE_STYLE, background=theme.CARD_ALT,
                        fieldbackground=theme.CARD_ALT, foreground=theme.TEXT,
                        borderwidth=0, relief="flat", rowheight=32)
        style.map(SETTINGS_TREE_STYLE, background=[("selected", theme.NAV_ACTIVE)],
                  foreground=[("selected", theme.TEXT)])
        style.layout(SETTINGS_TREE_STYLE, [("Treeview.treearea", {"sticky": "nswe"})])
        style.configure(f"{SETTINGS_TREE_STYLE}.Heading", background=theme.CARD,
                        foreground=theme.TEXT_MUTED, relief="flat", borderwidth=0,
                        padding=(8, 6))
        style.map(f"{SETTINGS_TREE_STYLE}.Heading", background=[("active", theme.CARD)])

    def _recurring_rule_valid(self, rule: dict, wallets: dict,
                              sources: dict, categories: dict, subcategories: dict) -> bool:
        wallet = wallets.get(rule["wallet_id"])
        if not wallet:
            return False
        if rule["kind"] == "income":
            return bool(wallet["can_receive_income"] and wallet["role"] != C.ROLE_DEBT_SOURCE
                        and rule["source_id"] in sources)
        subcategory = subcategories.get(rule["subcategory_id"])
        return bool(wallet["can_pay_expenses"] and rule["category_id"] in categories
                    and subcategory and subcategory["category_id"] == rule["category_id"])

    def _load_recurring(self) -> None:
        self.recurring_tree.delete(*self.recurring_tree.get_children())
        rules = self.app.recurring.list_rules()
        wallets = {row["id"]: dict(row) for row in self.app.settings.get_wallets()}
        sources = {sid: name for sid, name in self.app.income.get_form_data()["sources"]}
        categories = {cid: name for cid, name in self.app.expenses.get_form_data()["categories"]}
        subcategories = self.app.expenses.get_all_subcategories_by_id()
        for rule in rules:
            subcategory = None
            if rule["kind"] == "income":
                description = sources.get(rule["source_id"], t("settings.rec_unknown_source"))
            else:
                category = categories.get(rule["category_id"], t("settings.rec_unknown_category"))
                subcategory = subcategories.get(rule["subcategory_id"])
                sub_name = subcategory["name"] if subcategory else t("settings.rec_unknown_item")
                description = f"{category} · {sub_name}"
            active = bool(rule["active"])
            valid = self._recurring_rule_valid(rule, wallets, sources, categories, subcategories)
            if not valid:
                status = t("settings.rec_status_invalid")
            else:
                status = (t("settings.rec_status_active") if active
                          else t("settings.rec_status_paused"))
            amount_cents = RecurringController.effective_amount_cents(rule, subcategory)
            amount = format_eur(amount_cents / 100) if amount_cents is not None else "—"
            due = _format_recurring_due_date(rule.get("next_due_date"))
            kind_label = (t("settings.rec_kind_income") if rule["kind"] == "income"
                          else t("settings.rec_kind_expense"))
            freq_label = (t("settings.rec_freq_monthly") if rule["frequency"] == "monthly"
                          else t("settings.rec_freq_weekly"))
            self.recurring_tree.insert(
                "", "end", iid=str(rule["id"]),
                values=(kind_label, description, amount, freq_label, due, status))

    def _selected_recurring(self) -> dict | None:
        selected = self.recurring_tree.selection()
        if not selected:
            show_message(self, t("settings.rec_select_msg"), t("common.warning"), "warning")
            return None
        return next((rule for rule in self.app.recurring.list_rules()
                     if str(rule["id"]) == selected[0]), None)

    def _open_recurring_dialog(self, rule: dict | None = None) -> None:
        dialog = RecurringDialog(self, self.app, rule)
        dialog.present()
        self.wait_window(dialog)
        if dialog.result is not None:
            result = self.app.recurring.save(rule["id"] if rule else None, dialog.result)
            if notify_result(self, result):
                self._load_recurring()

    def _new_recurring(self) -> None:
        self._open_recurring_dialog()

    def _edit_recurring(self) -> None:
        rule = self._selected_recurring()
        if rule:
            self._open_recurring_dialog(dict(rule))

    def _delete_recurring(self) -> None:
        rule = self._selected_recurring()
        if rule and ask_confirm(self, t("settings.rec_delete_confirm"),
                                title=t("settings.rec_delete_title"),
                                confirm_text=t("common.delete")):
            if notify_result(self, self.app.recurring.delete(rule["id"])):
                self._load_recurring()

    def _toggle_recurring(self) -> None:
        rule = self._selected_recurring()
        if rule and notify_result(self, self.app.recurring.set_active(rule["id"], not bool(rule["active"]))):
            self._load_recurring()

    def _generate_recurring(self) -> None:
        result = self.app.recurring.generate_due()
        if not result.ok:
            notify_result(self, result)
        elif result.data:
            show_toast(self, tn("settings.rec_generated_toast", int(result.data)))
            self._load_recurring()
        else:
            show_toast(self, t("settings.rec_none_due_toast"), "info")

    def focus_new_wallet(self) -> None:
        """Prepare the wallet editor for a new account and focus the name entry."""
        self._new_wallet()
        try:
            self.wallet_name.focus_set()
        except TclError:
            pass

    def _build_data(self, row: int) -> None:
        card = self._section(t("settings.section_data"), row)
        btn_row = ctk.CTkFrame(card, fg_color="transparent")
        btn_row.grid(row=1, column=0, sticky="w", padx=18, pady=(0, 16))
        csv_txt = t("settings.import_csv_btn")
        ctk.CTkButton(
            btn_row, text=csv_txt, width=btn_width(csv_txt, min_w=170),
            fg_color=theme.ACCENT, hover_color=theme.ACCENT_HOVER, text_color=theme.ON_ACCENT,
            command=self._open_csv_import,
        ).grid(row=0, column=0, sticky="w", padx=(0, 10))
        wiz_txt = t("settings.run_wizard_btn")
        self.run_wizard_btn = ctk.CTkButton(
            btn_row, text=wiz_txt, width=btn_width(wiz_txt, min_w=170),
            fg_color=theme.CARD_ALT, hover_color=theme.HOVER, text_color=theme.TEXT,
            command=self._open_onboarding_wizard,
        )
        self.run_wizard_btn.grid(row=0, column=1, sticky="w", padx=(0, 10))
        about_txt = t("settings.about_btn")
        self.about_btn = ctk.CTkButton(
            btn_row, text=about_txt, width=btn_width(about_txt, min_w=170),
            fg_color=theme.CARD_ALT, hover_color=theme.HOVER, text_color=theme.TEXT,
            command=self._open_about_dialog,
        )
        self.about_btn.grid(row=0, column=2, sticky="w")
        self._data_btn_row = btn_row

    def _open_about_dialog(self) -> None:
        from view.widgets.about_dialog import AboutDialog
        dialog = AboutDialog(self, self.app)
        dialog.present()
        self.wait_window(dialog)

    def _open_onboarding_wizard(self) -> None:
        top = self.winfo_toplevel()
        if hasattr(top, "open_onboarding_wizard"):
            top.open_onboarding_wizard()
            return
        from view.widgets.onboarding_wizard import OnboardingWizard
        dlg = OnboardingWizard(self, self.app)
        dlg.present()
        self.wait_window(dlg)

    def _open_csv_import(self) -> None:
        dialog = CsvImportDialog(self, self.app)
        dialog.present()
        self.wait_window(dialog)

    def refresh(self) -> None:
        if self._preferences_form() == self._preferences_baseline:
            self._load_preferences()
        if self._wallet_snapshot() == self._wallet_baseline:
            self._load_wallets(self._current_wallet_id)
        self._load_budgets()
        self._load_recurring()

    # ---------- Keyboard shortcut hooks (Ctrl+S / Esc) ----------
    def _focus_widget(self):
        try:
            return self.focus_get()
        except (KeyError, TclError):
            return None

    @staticmethod
    def _budget_dirty(text: str, limit_cents) -> bool:
        try:
            return (to_cents(text) if text.strip() else 0) != (limit_cents or 0)
        except (ValueError, InvalidOperation):
            return True                                   # invalid text -> let controller report validation error

    def _dirty_cards(self) -> dict[str, bool]:
        return {"preferences": self._preferences_form() != self._preferences_baseline,
                "wallet": self._wallet_snapshot() != self._wallet_baseline}

    def _focused_card(self) -> str | None:
        widget = self._focus_widget()
        if widget_is_inside(widget, self.preferences_save.master):
            return "preferences"
        if widget_is_inside(widget, self.wallet_editor.master):
            return "wallet"
        return None

    def shortcut_save(self) -> None:
        """`Ctrl+S`: save whichever dirty budget entry or settings card currently holds focus."""
        widget = self._focus_widget()
        for category_id, entry in self._budget_entries.items():
            if widget_is_inside(widget, entry):
                if self._budget_dirty(entry.get(), self._budget_status[category_id]["limit_cents"]):
                    self._save_budget(category_id)
                return
        for sub_id, entry in self._sub_budget_entries.items():
            if widget_is_inside(widget, entry):
                limit = next((s["limit_cents"] for st in self._budget_status.values()
                              for s in st["subcategories"] if s["id"] == sub_id), None)
                if self._budget_dirty(entry.get(), limit):
                    self._save_sub_budget(sub_id)
                return
        dirty = self._dirty_cards()
        card = self._focused_card()
        if card is None:             # checkboxes/option menus don't take focus -> save the sole dirty card if unambiguous
            pending = [name for name, is_dirty in dirty.items() if is_dirty]
            card = pending[0] if len(pending) == 1 else None
        if card and dirty[card]:
            (self._save_preferences if card == "preferences" else self._save_wallet)()

    def shortcut_cancel(self) -> None:
        """`Esc`: revert unsaved edits in whichever settings card currently holds focus."""
        card = self._focused_card()
        if card == "preferences":
            self._load_preferences()
        elif card == "wallet":
            if self._current_wallet_id:
                self._select_wallet(self._current_wallet_id)
            else:
                self._new_wallet()
