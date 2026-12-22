"""Reusable multi-select dropdown for a small, stable set of filter options."""
from __future__ import annotations

from tkinter import BooleanVar

import customtkinter as ctk

from services.i18n import t
from view import theme
from view.widgets.popups import _Dialog
from view.widgets.utils import btn_width


class _MultiSelectDialog(_Dialog):
    def __init__(self, parent, title: str, options: list[tuple[int, str]],
                 selected: set[int], on_apply):
        super().__init__(parent, title)
        self._checks: dict[int, BooleanVar] = {}
        self._on_apply = on_apply

        ctk.CTkLabel(self, text=t("multiselect.prompt"),
                     font=theme.font(14), text_color=theme.TEXT
                     ).pack(anchor="w", padx=20, pady=(18, 8))
        options_frame = ctk.CTkScrollableFrame(self, width=360, height=280,
                                               fg_color="transparent")
        options_frame.pack(fill="both", expand=True, padx=12)
        for item_id, label in options:
            variable = BooleanVar(master=self, value=item_id in selected)
            self._checks[item_id] = variable
            ctk.CTkCheckBox(options_frame, text=label, variable=variable,
                            onvalue=True, offvalue=False).pack(anchor="w", padx=8, pady=4)

        select_row = ctk.CTkFrame(self, fg_color="transparent")
        select_row.pack(fill="x", padx=20, pady=(8, 0))
        all_txt = t("multiselect.all")
        none_txt = t("multiselect.none")
        ctk.CTkButton(select_row, text=all_txt, width=btn_width(all_txt, min_w=90), height=30,
                      command=lambda: self._set_all(True)).pack(side="left")
        ctk.CTkButton(select_row, text=none_txt, width=btn_width(none_txt, min_w=90), height=30,
                      command=lambda: self._set_all(False)).pack(side="left", padx=(8, 0))

        buttons = ctk.CTkFrame(self, fg_color="transparent")
        buttons.pack(pady=(12, 18))
        cancel_txt = t("common.cancel")
        apply_txt = t("common.apply")
        ctk.CTkButton(buttons, text=cancel_txt, width=btn_width(cancel_txt, min_w=100),
                      height=34, corner_radius=8, fg_color=theme.CARD_ALT,
                      hover_color=theme.HOVER, text_color=theme.TEXT,
                      command=self._cancel).grid(row=0, column=0, padx=6)
        ctk.CTkButton(buttons, text=apply_txt, width=btn_width(apply_txt, min_w=100),
                      height=34, corner_radius=8, fg_color=theme.ACCENT,
                      hover_color=theme.ACCENT_HOVER, text_color=theme.ON_ACCENT,
                      command=self._apply).grid(row=0, column=1, padx=6)
        self.bind("<Return>", lambda _: self._apply())

    def _set_all(self, value: bool) -> None:
        for variable in self._checks.values():
            variable.set(value)

    def _apply(self) -> None:
        self._on_apply({item_id for item_id, variable in self._checks.items() if variable.get()})
        self.destroy()


class MultiSelectDropdown(ctk.CTkFrame):
    def __init__(self, master, title: str, on_change, *, width: int = 190):
        super().__init__(master, fg_color="transparent")
        self._title = title
        self._min_width = width
        self._on_change = on_change
        self._choices: list[tuple[int, str]] = []
        self._selected: set[int] | None = None
        self._popup = None
        self.button = ctk.CTkButton(
            self, width=width, height=34, corner_radius=8, anchor="w",
            fg_color=theme.CARD_ALT, hover_color=theme.HOVER, text_color=theme.TEXT,
            command=self._open_popup)
        self.button.pack(fill="x")
        self._refresh_button()

    def set_options(self, options: list[tuple[int, str]]) -> None:
        self._choices = list(options)
        if self._selected is not None:
            available = {item_id for item_id, _ in self._choices}
            self._selected.intersection_update(available)
            if self._selected == available:
                self._selected = None
        self._refresh_button()

    def set_selected_ids(self, selected_ids: set[int] | None, *, notify: bool = True) -> None:
        available = {item_id for item_id, _ in self._choices}
        selected = None if selected_ids is None else set(selected_ids) & available
        if selected == available:
            selected = None
        changed = selected != self._selected
        self._selected = selected
        self._refresh_button()
        if changed and notify:
            self._on_change()

    def selected_ids(self) -> set[int] | None:
        return None if self._selected is None else set(self._selected)

    def clear(self, *, notify: bool = True) -> None:
        self.set_selected_ids(None, notify=notify)

    def _refresh_button(self) -> None:
        if self._selected is None:
            value = t("multiselect.all")
        elif not self._selected:
            value = t("multiselect.none")
        else:
            value = f"{len(self._selected)}/{len(self._choices)}"
        txt = f"{self._title}: {value} ▾"
        self.button.configure(text=txt, width=btn_width(txt, min_w=self._min_width))

    def _open_popup(self) -> None:
        if self._popup is not None and self._popup.winfo_exists():
            self._popup.lift()
            return

        selected = ({item_id for item_id, _ in self._choices}
                    if self._selected is None else set(self._selected))
        self._popup = _MultiSelectDialog(
            self, self._title, self._choices, selected, self.set_selected_ids)
        self._popup.present()
