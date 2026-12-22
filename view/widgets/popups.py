"""Modal dialogs (`MessageDialog`, `ConfirmDialog`, `InputDialog`, debt repayment, subcategory editors,
shortcut help), in-window `Toast` notifications, and `call_with_confirmation` / `notify_result` helpers."""
from __future__ import annotations

import tkinter as tk
from datetime import date
from typing import Callable, Optional

import customtkinter as ctk

from controller.common import Result
from controller.debt_controller import KIND_DEBT, KIND_SURPLUS
from services.i18n import t
from view import theme
from view.widgets.utils import btn_width, center_window, keep_visible, menu_width, set_dark_titlebar
from view.widgets.datepicker import DateEntry
from view.widgets.euro_entry import EuroEntry

# Message kind -> (accent color, circular badge glyph)
KIND_STYLES = {
    "success": (theme.SUCCESS, "✓"),
    "error":   (theme.DANGER, "✕"),
    "warning": (theme.WARNING, "!"),
    "info":    (theme.ACCENT, "i"),
}


def _kind_style(kind: str) -> tuple[str, str, str, str]:
    """Return `(accent_color, glyph, solid_bg, on_solid_text)` for `kind` using active theme tokens."""
    styles = {
        "success": (theme.SUCCESS, "✓", theme.ACCENT, theme.ON_ACCENT),
        "error":   (theme.DANGER, "✕", theme.DANGER_SOLID, theme.ON_DANGER),
        "warning": (theme.WARNING, "!", theme.WARNING, theme.ON_WARNING),
        "info":    (theme.ACCENT, "i", theme.ACCENT, theme.ON_ACCENT),
    }
    return styles.get(kind, styles["info"])


class _Dialog(ctk.CTkToplevel):
    """Base modal dialog centered over its parent without flicker, with reliable focus & grab on Win/Linux."""

    # Disable CustomTkinter's Windows titlebar withdraw/deiconify cycle, which races with modal presentation
    # and can leave the dialog withdrawn while holding grab_set() (freezing the parent window). We apply dark
    # titlebar styling directly via DWM in set_dark_titlebar().
    _deactivate_windows_window_header_manipulation = True

    def __init__(self, parent, title: str):
        top = parent.winfo_toplevel()
        super().__init__(top)
        self.withdraw()                         # keep hidden until centered and styled
        self.title(title)
        self.resizable(False, False)
        self.configure(fg_color=theme.CARD)
        self.transient(top)
        self._top = top
        set_dark_titlebar(self)                 # apply DWM dark titlebar while still withdrawn
        self.bind("<Escape>", lambda e: self._cancel())
        self.protocol("WM_DELETE_WINDOW", self._cancel)

    def _cancel(self) -> None:
        self.destroy()

    def present(self) -> None:
        self.after(30, self._present)           # brief delay so child widgets compute requested geometry first

    def _present(self) -> None:
        if not self.winfo_exists():
            return
        center_window(self, self._top)
        set_dark_titlebar(self)                 # re-apply right before mapping (idempotent)
        self.deiconify()
        self.lift()
        self.focus_force()
        try:
            self.grab_set()                     # acquire modal grab
        except tk.TclError:
            pass
        keep_visible(self)                      # watchdog: re-deiconifies if CTk withdraws it on Windows

    def _header(self, kind: str, message: str) -> ctk.CTkFrame:
        """Render circular status badge + wrapped message body."""
        _accent, glyph, solid_bg, on_solid = _kind_style(kind)
        body = ctk.CTkFrame(self, fg_color="transparent")
        body.pack(padx=24, pady=(24, 12))
        ctk.CTkLabel(body, text=glyph, width=40, height=40, corner_radius=20,
                     fg_color=solid_bg, text_color=on_solid,
                     font=theme.font(20, "bold")).grid(row=0, column=0, padx=(0, 16), sticky="n")
        ctk.CTkLabel(body, text=message, wraplength=340, justify="left", anchor="w",
                     font=theme.font(14), text_color=theme.TEXT).grid(row=0, column=1, sticky="w")
        return body


class MessageDialog(_Dialog):
    """Single-button OK alert dialog for errors, warnings, and informational messages."""
    def __init__(self, parent, message: str, title: Optional[str] = None, kind: str = "info",
                 on_close: Optional[Callable[[], None]] = None):
        super().__init__(parent, title if title is not None else t("common.info"))
        self._on_close = on_close
        self._header(kind, message)
        _accent, _glyph, solid_bg, on_solid = _kind_style(kind)
        btn = ctk.CTkButton(self, text="OK", width=btn_width("OK", min_w=110), height=34,
                            corner_radius=8, fg_color=solid_bg, hover_color=solid_bg,
                            text_color=on_solid, command=self._cancel)
        btn.pack(pady=(4, 20))
        self.bind("<Return>", lambda e: self._cancel())

    def _cancel(self) -> None:
        cb, self._on_close = self._on_close, None        # invoke on_close callback at most once
        self.destroy()
        if cb:
            cb()


class ConfirmDialog(_Dialog):
    """Modal Yes/Cancel confirmation dialog setting `self.result = True` on confirmation."""
    def __init__(self, parent, message: str, title: str, confirm_text: str, danger: bool):
        super().__init__(parent, title)
        self.result = False
        self._header("warning" if danger else "info", message)
        row = ctk.CTkFrame(self, fg_color="transparent")
        row.pack(pady=(4, 20))
        cancel_txt = t("common.cancel")
        ctk.CTkButton(row, text=cancel_txt, width=btn_width(cancel_txt, min_w=110), height=34,
                      corner_radius=8, fg_color=theme.CARD_ALT, hover_color=theme.HOVER,
                      text_color=theme.TEXT, command=self._cancel).grid(row=0, column=0, padx=6)
        main = theme.DANGER_SOLID if danger else theme.ACCENT
        main_hover = theme.DANGER_SOLID_HOVER if danger else theme.ACCENT_HOVER
        main_text = theme.ON_DANGER if danger else theme.ON_ACCENT
        ctk.CTkButton(row, text=confirm_text, width=btn_width(confirm_text, min_w=110), height=34,
                      corner_radius=8, fg_color=main, hover_color=main_hover,
                      text_color=main_text,
                      command=self._confirm).grid(row=0, column=1, padx=6)

    def _confirm(self) -> None:
        self.result = True
        self.destroy()


class InputDialog(_Dialog):
    """Single-line text prompt dialog setting `self.result` to stripped text or None."""
    def __init__(self, parent, prompt: str, title: str, confirm_text: str, placeholder: str,
                 initial: str = ""):
        super().__init__(parent, title)
        self.result: Optional[str] = None

        body = ctk.CTkFrame(self, fg_color="transparent")
        body.pack(padx=24, pady=(24, 12), fill="x")
        ctk.CTkLabel(body, text=prompt, anchor="w", font=theme.font(14),
                     text_color=theme.TEXT).pack(anchor="w", pady=(0, 8))
        self.entry = ctk.CTkEntry(body, width=320, height=36, corner_radius=8,
                                  placeholder_text=placeholder)
        self.entry.pack(fill="x")
        self._initial = initial
        if initial:
            self.entry.insert(0, initial)
        self.entry.bind("<Return>", lambda e: self._confirm())

        row = ctk.CTkFrame(self, fg_color="transparent")
        row.pack(pady=(8, 20))
        cancel_txt = t("common.cancel")
        ctk.CTkButton(row, text=cancel_txt, width=btn_width(cancel_txt, min_w=110), height=34,
                      corner_radius=8, fg_color=theme.CARD_ALT, hover_color=theme.HOVER,
                      text_color=theme.TEXT, command=self._cancel).grid(row=0, column=0, padx=6)
        ctk.CTkButton(row, text=confirm_text, width=btn_width(confirm_text, min_w=110), height=34,
                      corner_radius=8, fg_color=theme.ACCENT, hover_color=theme.ACCENT_HOVER,
                      text_color=theme.ON_ACCENT,
                      command=self._confirm).grid(row=0, column=1, padx=6)

    def _present(self) -> None:
        super()._present()
        if self.winfo_exists():
            self.entry.focus_set()
            if self._initial:
                self.entry.select_range(0, "end")          # pre-select initial text for quick replacement

    def _confirm(self) -> None:
        self.result = self.entry.get().strip() or None
        self.destroy()


class RepayDebtDialog(_Dialog):
    """Modal dialog for recording or editing a debt repayment / surplus deposit.

    `info` comes from `DebtController.get_repay_form_data()`; `initial` is pre-filled when editing
    or repeating. Sets `self.result` to `{date_text, amount_text, money_type, comment}` or None.
    """

    def __init__(self, parent, info: dict, initial: Optional[dict] = None):
        kind = info["kind"]
        has_prefill = initial is not None
        editing = bool(initial and initial.get("id") is not None)
        if editing:
            title, confirm_text = t("popups.repay_edit_title"), t("common.save")
        elif kind == KIND_DEBT:
            title, confirm_text = t("popups.repay_debt_title"), t("debt.kind_debt_btn")
        else:
            title, confirm_text = t("popups.repay_deposit_title"), t("debt.kind_surplus_btn")
        super().__init__(parent, title)
        self.result: Optional[dict] = None
        money_types = info["money_types"]

        body = ctk.CTkFrame(self, fg_color="transparent")
        body.pack(padx=24, pady=(24, 8), fill="x")

        status_color = (theme.DANGER if kind == KIND_DEBT else
                        theme.SUCCESS if kind == KIND_SURPLUS else theme.TEXT_MUTED)
        ctk.CTkLabel(body, text=info["status_text"], anchor="w", justify="left", wraplength=360,
                     font=theme.font(14, "bold"), text_color=status_color
                     ).pack(anchor="w", pady=(0, 14))

        ctk.CTkLabel(body, text=t("common.date"), anchor="w", font=theme.font(12),
                     text_color=theme.TEXT_MUTED).pack(anchor="w")
        init_date = (
            date.fromisoformat(initial["date"])
            if has_prefill and initial.get("date")
            else None
        )
        self.date = DateEntry(body, initial=init_date, on_popup_close=self._regrab)
        self.date.pack(anchor="w", pady=(2, 14))

        ctk.CTkLabel(body, text=t("common.amount"), anchor="w", font=theme.font(12),
                     text_color=theme.TEXT_MUTED).pack(anchor="w")
        self.amount = EuroEntry(body, width=160)
        self.amount.pack(anchor="w", pady=(2, 14))
        self.amount.entry.bind("<Return>", lambda e: self._confirm())
        if has_prefill and initial.get("amount") is not None:
            self.amount.set(initial["amount"])

        ctk.CTkLabel(body, text=t("debt.col_from"), anchor="w", font=theme.font(12),
                     text_color=theme.TEXT_MUTED).pack(anchor="w")
        radios = ctk.CTkFrame(body, fg_color="transparent")
        radios.pack(anchor="w", pady=(4, 14))
        valid_codes = [code for code, _ in money_types]
        default_code = (
            initial["money_type"]
            if has_prefill and initial.get("money_type") in valid_codes
            else (valid_codes[0] if valid_codes else "")
        )
        self.type_var = ctk.StringVar(value=default_code)
        for i, (code, label) in enumerate(money_types):
            ctk.CTkRadioButton(radios, text=label, variable=self.type_var, value=code,
                               font=theme.font(14)).grid(
                row=i // 3, column=i % 3, sticky="w", padx=(0, 20), pady=2
            )

        ctk.CTkLabel(body, text=t("common.comment"), anchor="w", font=theme.font(12),
                     text_color=theme.TEXT_MUTED).pack(anchor="w")
        self.comment = ctk.CTkEntry(body, width=320, height=36, corner_radius=8,
                                    placeholder_text=t("common.optional"))
        self.comment.pack(fill="x", pady=(2, 4))
        if has_prefill and initial.get("comment"):
            self.comment.insert(0, initial["comment"])
        self.comment.bind("<Return>", lambda e: self._confirm())

        row = ctk.CTkFrame(self, fg_color="transparent")
        row.pack(pady=(8, 20))
        cancel_txt = t("popups.cancel_full")
        ctk.CTkButton(row, text=cancel_txt, width=btn_width(cancel_txt, min_w=110), height=34,
                      corner_radius=8, fg_color=theme.CARD_ALT, hover_color=theme.HOVER,
                      text_color=theme.TEXT, command=self._cancel).grid(row=0, column=0, padx=6)
        danger = kind == KIND_DEBT and not editing
        ctk.CTkButton(row, text=confirm_text, width=btn_width(confirm_text, min_w=130), height=34,
                      corner_radius=8, fg_color=theme.DANGER_SOLID if danger else theme.ACCENT,
                      hover_color=theme.DANGER_SOLID_HOVER if danger else theme.ACCENT_HOVER,
                      text_color=theme.ON_DANGER if danger else theme.ON_ACCENT,
                      command=self._confirm).grid(row=0, column=1, padx=6)

    def _regrab(self) -> None:
        """Re-acquire modal grab after the child `DatePickerPopup` closes and releases its grab."""
        if self.winfo_exists():
            try:
                self.grab_set()
            except tk.TclError:
                pass

    def _present(self) -> None:
        super()._present()
        if self.winfo_exists():
            self.amount.focus()

    def _confirm(self) -> None:
        self.date.commit()                                 # flush typed date before reading
        if not self.amount.get().strip():                 # empty amount: keep dialog open and flash red border
            self.amount.entry.configure(border_color=theme.DANGER)
            self.after(700, lambda: self.winfo_exists() and self.amount.entry.configure(
                border_color=ctk.ThemeManager.theme["CTkEntry"]["border_color"]))
            return
        self.result = {"date_text": self.date.get(), "amount_text": self.amount.get(),
                       "money_type": self.type_var.get(), "comment": self.comment.get()}
        self.destroy()


class EditSubcategoryDialog(_Dialog):
    """Subcategory editor supporting name, optional fixed unit price(s), and behavioral metadata.

    `name=None` omits the rename field; `prices` is `[(subcategory_id, label, current_price)]`.
    Sets `self.result` to `{'name': new_or_none, 'prices': {id: text}, ...}` containing only changed
    fields, or None if cancelled or unchanged.
    """

    def __init__(self, parent, title: str, subtitle: str, name: Optional[str],
                 prices: list[tuple[int, str, float]], *,
                 properties: Optional[dict] = None,
                 wallet_options: Optional[list[tuple[str, str]]] = None):
        super().__init__(parent, title)
        self.result: Optional[dict] = None
        self._old_name = name
        self._old_properties = properties or {}
        self._price_entries: dict[int, tuple[EuroEntry, str]] = {}      # sub_id -> (entry, initial_text)

        body = ctk.CTkFrame(self, fg_color="transparent")
        body.pack(padx=24, pady=(24, 8), fill="x")
        ctk.CTkLabel(body, text=subtitle, anchor="w", font=theme.font(14, "bold"),
                     text_color=theme.TEXT).pack(anchor="w", pady=(0, 14))

        self.name_entry: Optional[ctk.CTkEntry] = None
        if name is not None:
            ctk.CTkLabel(body, text=t("popups.name_label"), anchor="w", font=theme.font(12),
                         text_color=theme.TEXT_MUTED).pack(anchor="w")
            self.name_entry = ctk.CTkEntry(body, width=320, height=36, corner_radius=8)
            self.name_entry.insert(0, name)
            self.name_entry.pack(fill="x", pady=(2, 14))
            self.name_entry.bind("<Return>", lambda e: self._confirm())

        for sub_id, label, price in prices:
            ctk.CTkLabel(body, text=label, anchor="w", font=theme.font(12),
                         text_color=theme.TEXT_MUTED).pack(anchor="w")
            entry = EuroEntry(body, width=120)
            entry.set(price)
            entry.pack(anchor="w", pady=(2, 14))
            entry.entry.bind("<Return>", lambda e: self._confirm())
            self._price_entries[sub_id] = (entry, entry.get())

        if prices:
            ctk.CTkLabel(body, text=t("popups.price_future_note"), justify="left", anchor="w",
                         font=theme.font(12), text_color=theme.TEXT_MUTED).pack(anchor="w")

        self.additional_wallets = {"": None}
        wallet_labels = [""]
        for wallet_id, wallet_name in wallet_options or []:
            self.additional_wallets[wallet_name] = wallet_id
            wallet_labels.append(wallet_name)
        ctk.CTkLabel(body, text=t("popups.additional_wallet_label"), anchor="w",
                     font=theme.font(12), text_color=theme.TEXT_MUTED).pack(anchor="w")
        self.additional_wallet = ctk.CTkOptionMenu(
            body, values=wallet_labels, width=menu_width(wallet_labels, min_w=320))
        initial_wallet = next((label for label, wallet_id in self.additional_wallets.items()
                               if wallet_id == self._old_properties.get("additional_wallet_id")), "")
        self.additional_wallet.set(initial_wallet)
        self.additional_wallet.pack(fill="x", pady=(2, 10))
        ctk.CTkLabel(body, text=t("popups.comment_hint_label"), anchor="w",
                     font=theme.font(12), text_color=theme.TEXT_MUTED).pack(anchor="w")
        self.comment_hint = ctk.CTkEntry(body, width=320, height=36)
        self.comment_hint.insert(0, self._old_properties.get("comment_hint") or "")
        self.comment_hint.pack(fill="x", pady=(2, 10))

        row = ctk.CTkFrame(self, fg_color="transparent")
        row.pack(pady=(12, 20))
        cancel_txt = t("common.cancel")
        save_txt = t("common.save")
        ctk.CTkButton(row, text=cancel_txt, width=btn_width(cancel_txt, min_w=110), height=34,
                      corner_radius=8, fg_color=theme.CARD_ALT, hover_color=theme.HOVER,
                      text_color=theme.TEXT, command=self._cancel).grid(row=0, column=0, padx=6)
        ctk.CTkButton(row, text=save_txt, width=btn_width(save_txt, min_w=130), height=34,
                      corner_radius=8, fg_color=theme.ACCENT, hover_color=theme.ACCENT_HOVER,
                      text_color=theme.ON_ACCENT,
                      command=self._confirm).grid(row=0, column=1, padx=6)

    def _present(self) -> None:
        super()._present()
        if self.winfo_exists():
            if self.name_entry is not None:
                self.name_entry.focus_set()
                self.name_entry.select_range(0, "end")
            elif self._price_entries:
                next(iter(self._price_entries.values()))[0].focus()

    def _flash(self, widget) -> None:
        """Briefly highlight `widget` with a red border when required input is empty."""
        default = widget.cget("border_color")
        widget.configure(border_color=theme.DANGER)
        self.after(700, lambda: self.winfo_exists() and widget.configure(border_color=default))

    def _confirm(self) -> None:
        new_name = None
        if self.name_entry is not None:
            typed = self.name_entry.get().strip()
            if not typed:
                self._flash(self.name_entry)
                return
            new_name = typed if typed != self._old_name else None
        changed: dict[int, str] = {}
        for sub_id, (entry, original) in self._price_entries.items():
            if not entry.get().strip():
                self._flash(entry.entry)
                return
            if entry.get() != original:
                changed[sub_id] = entry.get()
        properties = {
            "additional_wallet_id": self.additional_wallets[self.additional_wallet.get()],
            "comment_hint": self.comment_hint.get().strip() or None,
        }
        property_changed = any(properties[key] != self._old_properties.get(key)
                               for key in properties)
        if new_name is not None or changed or property_changed:
            self.result = {"name": new_name, "prices": changed}
            if property_changed:
                self.result["properties"] = properties
        self.destroy()


class NewSubcategoryDialog(_Dialog):
    """Modal dialog for creating a subcategory with an optional fixed unit price (`result = (name, price_text)`)."""

    def __init__(self, parent, category_name: str):
        super().__init__(parent, t("popups.new_sub_title"))
        self.result: Optional[tuple[str, str]] = None

        body = ctk.CTkFrame(self, fg_color="transparent")
        body.pack(padx=24, pady=(24, 8), fill="x")
        ctk.CTkLabel(body, text=t("popups.category_prefix", name=category_name), anchor="w",
                     font=theme.font(14, "bold"), text_color=theme.TEXT).pack(anchor="w", pady=(0, 14))

        ctk.CTkLabel(body, text=t("popups.sub_name_label"), anchor="w", font=theme.font(12),
                     text_color=theme.TEXT_MUTED).pack(anchor="w")
        self.name = ctk.CTkEntry(body, width=320, height=36, corner_radius=8,
                                 placeholder_text=t("popups.sub_name_placeholder"))
        self.name.pack(fill="x", pady=(2, 14))
        self._border_default = self.name.cget("border_color")
        self.name.bind("<Return>", lambda e: self._confirm())

        ctk.CTkLabel(body, text=t("popups.fixed_price_label"), anchor="w",
                     font=theme.font(12), text_color=theme.TEXT_MUTED).pack(anchor="w")
        self.price = EuroEntry(body, width=120)
        self.price.pack(anchor="w", pady=(2, 6))
        self.price.entry.bind("<Return>", lambda e: self._confirm())
        ctk.CTkLabel(body, text=t("popups.fixed_price_hint"),
                     justify="left", anchor="w", font=theme.font(12),
                     text_color=theme.TEXT_MUTED).pack(anchor="w")

        row = ctk.CTkFrame(self, fg_color="transparent")
        row.pack(pady=(12, 20))
        cancel_txt = t("common.cancel")
        add_txt = t("common.add")
        ctk.CTkButton(row, text=cancel_txt, width=btn_width(cancel_txt, min_w=110), height=34,
                      corner_radius=8, fg_color=theme.CARD_ALT, hover_color=theme.HOVER,
                      text_color=theme.TEXT, command=self._cancel).grid(row=0, column=0, padx=6)
        ctk.CTkButton(row, text=add_txt, width=btn_width(add_txt, min_w=110), height=34,
                      corner_radius=8, fg_color=theme.ACCENT, hover_color=theme.ACCENT_HOVER,
                      text_color=theme.ON_ACCENT,
                      command=self._confirm).grid(row=0, column=1, padx=6)

    def _present(self) -> None:
        super()._present()
        if self.winfo_exists():
            self.name.focus_set()

    def _confirm(self) -> None:
        name = self.name.get().strip()
        if not name:                                       # empty name -> flash red border and keep open
            self.name.configure(border_color=theme.DANGER)
            self.after(700, lambda: self.winfo_exists() and
                       self.name.configure(border_color=self._border_default))
            return
        self.result = (name, self.price.get())
        self.destroy()


class ShortcutHelpDialog(_Dialog):
    """`F1` / `Ctrl+/`: modal keyboard-shortcut cheat sheet driven by `ShortcutRegistry` (`Esc` or `F1` closes)."""

    def __init__(self, parent, rows: list[tuple[str, str]]):
        super().__init__(parent, t("shortcuts.dialog_title"))
        body = ctk.CTkFrame(self, fg_color="transparent")
        body.pack(padx=24, pady=(20, 8))
        for i, (keys, label) in enumerate(rows):
            ctk.CTkLabel(body, text=keys, anchor="w", font=theme.font(13, "bold"),
                         text_color=theme.ACCENT_SOFT).grid(row=i, column=0, sticky="w", padx=(0, 20), pady=3)
            ctk.CTkLabel(body, text=label, anchor="w", font=theme.font(13),
                         text_color=theme.TEXT).grid(row=i, column=1, sticky="w", pady=3)
        close_txt = t("common.close")
        ctk.CTkButton(self, text=close_txt, width=btn_width(close_txt, min_w=110), height=34, corner_radius=8,
                      fg_color=theme.ACCENT, hover_color=theme.ACCENT_HOVER,
                      text_color=theme.ON_ACCENT,
                      command=self._cancel).pack(pady=(4, 20))
        self.bind("<F1>", lambda e: self._cancel())


# =====================================================================
#  Public API
# =====================================================================
def show_message(parent, message: str, title: Optional[str] = None, kind: str = "info",
                 on_close: Optional[Callable[[], None]] = None) -> None:
    """Present a non-blocking single-button alert dialog."""
    MessageDialog(parent, message, title if title is not None else t("common.info"), kind, on_close).present()


def ask_confirm(parent, message: str, title: Optional[str] = None,
                confirm_text: Optional[str] = None, danger: bool = True) -> bool:
    """Block until the user answers a confirmation dialog; return True if confirmed."""
    dlg = ConfirmDialog(
        parent,
        message,
        title if title is not None else t("common.confirm"),
        confirm_text if confirm_text is not None else t("common.delete"),
        danger,
    )
    dlg.present()
    dlg.wait_window()
    return dlg.result


def show_toast(parent, message: str, kind: str = "success", duration_ms: int = 2800,
               action_text: Optional[str] = None,
               action_callback: Optional[Callable[[], None]] = None) -> None:
    """Display a non-modal bottom-right toast banner inside the root window (window-manager independent).

    At most one toast is shown at a time: calling `show_toast` while an older toast is visible
    destroys and replaces the older toast (so any pending Undo action on the replaced toast is lost).
    """
    top = parent.winfo_toplevel()
    old = getattr(top, "_toast", None)
    if old is not None and old.winfo_exists():            # replace any existing active toast
        old.destroy()

    color, glyph, _solid_bg, _on_solid = _kind_style(kind)
    toast = ctk.CTkFrame(top, fg_color=theme.CARD_ALT, corner_radius=theme.RADIUS,
                         border_width=1, border_color=color)
    ctk.CTkLabel(toast, text=glyph, width=28, font=theme.font(16, "bold"),
                 text_color=color).grid(row=0, column=0, padx=(14, 4), pady=12)
    ctk.CTkLabel(toast, text=message, wraplength=360, justify="left",
                 font=theme.font(14), text_color=theme.TEXT).grid(row=0, column=1, padx=(0, 16), pady=12)
    if action_text and action_callback:
        ctk.CTkButton(toast, text=action_text, width=btn_width(action_text, min_w=90),
                      height=30, corner_radius=8, fg_color=theme.ACCENT,
                      hover_color=theme.ACCENT_HOVER, text_color=theme.ON_ACCENT,
                      command=lambda: (action_callback(),
                                       toast.winfo_exists() and toast.destroy())
                      ).grid(row=0, column=2, padx=(0, 12), pady=8)
    toast.place(relx=1.0, rely=1.0, x=-24, y=-24, anchor="se")
    toast.tkraise()
    toast.bind("<Button-1>", lambda e: toast.destroy())   # click to dismiss immediately
    top._toast = toast
    toast.after(duration_ms, lambda: toast.winfo_exists() and toast.destroy())


def notify_result(parent, result: Result, error_title: Optional[str] = None,
                  duration_ms: int = 2800) -> bool:
    """Show a toast on `result.ok` or an error modal on failure; return `result.ok`."""
    if result.ok:
        if result.message:
            show_toast(parent, result.message, "success", duration_ms)
    else:
        show_message(parent, result.message,
                     error_title if error_title is not None else t("common.error"), "error")
    return result.ok


def handle_save_result(parent, result: Result, error_label=None, *,
                       error_title: Optional[str] = None,
                       duration_ms: int = 2800) -> bool:
    """Handle a main-form save `Result`: toast on success, inline `error_label` on validation failure,
    and an error modal on non-validation (e.g. database or file-permission) failures.
    """
    if result.ok:
        if error_label is not None:
            error_label.clear()
        if result.message:
            show_toast(parent, result.message, "success", duration_ms)
        return True
    if getattr(result, "validation", False) and error_label is not None:
        error_label.show(result.message)
        return False
    if error_label is not None:
        error_label.clear()
    show_message(parent, result.message,
                 error_title if error_title is not None else t("common.error"), "error")
    return False


def ask_text(parent, prompt: str, title: Optional[str] = None, confirm_text: str = "OK",
             placeholder: str = "", initial: str = "") -> Optional[str]:
    """Block for a single-line text input; return stripped text or None if cancelled/empty."""
    dlg = InputDialog(
        parent,
        prompt,
        title if title is not None else t("popups.input_title"),
        confirm_text,
        placeholder,
        initial,
    )
    dlg.present()
    dlg.wait_window()
    return dlg.result


def ask_debt_repayment(parent, info: dict, initial: Optional[dict] = None) -> Optional[dict]:
    """Block for debt repayment/deposit fields; return `{date_text, amount_text, money_type, comment}` or None."""
    dlg = RepayDebtDialog(parent, info, initial)
    dlg.present()
    dlg.wait_window()
    return dlg.result


class _ConfirmTitleMap:
    _KEYS = {
        "surplus": "popups.confirm_title_surplus",
        "negative": "popups.confirm_title_negative",
    }

    def __getitem__(self, kind: str) -> str:
        return t(self._KEYS[kind])

    def get(self, kind: str, default: Optional[str] = None) -> Optional[str]:
        return t(self._KEYS[kind]) if kind in self._KEYS else default


CONFIRM_TITLES = _ConfirmTitleMap()


def call_with_confirmation(parent, action: Callable[..., Result],
                           confirm_text: Optional[str] = None) -> Optional[Result]:
    """Execute `action()`, prompting interactively whenever `Result.needs_confirmation` is returned.

    Retries `action(**confirmed)` with `confirm_<kind>=True` (e.g. `confirm_negative=True`,
    `confirm_surplus=True`) after each user approval. An operation requiring both confirmations asks
    each kind at most once. Returns the final `Result`, or None if the user cancels (in which case
    no database write occurred).
    """
    confirmed: dict[str, bool] = {}
    chosen_confirm = confirm_text if confirm_text is not None else t("common.continue")
    while True:
        res = action(**confirmed)
        if not res.confirm or f"confirm_{res.kind}" in confirmed:   # final outcome (or guard against duplicate prompt)
            return res
        title = CONFIRM_TITLES.get(res.kind, t("common.confirm"))
        if not ask_confirm(parent, res.message, title=title, confirm_text=chosen_confirm, danger=False):
            return None
        confirmed[f"confirm_{res.kind}"] = True


def ask_edit_subcategory(parent, title: str, subtitle: str, name: Optional[str],
                         prices: list[tuple[int, str, float]], *,
                         properties: Optional[dict] = None,
                         wallet_options: Optional[list[tuple[str, str]]] = None) -> Optional[dict]:
    """Block for subcategory edits; return changed `{name, prices, properties}` or None if cancelled/unchanged."""
    dlg = EditSubcategoryDialog(parent, title, subtitle, name, prices,
                                properties=properties, wallet_options=wallet_options)
    dlg.present()
    dlg.wait_window()
    return dlg.result


def ask_new_subcategory(parent, category_name: str) -> Optional[tuple[str, str]]:
    """Block for new subcategory creation; return `(name, price_text)` or None if cancelled."""
    dlg = NewSubcategoryDialog(parent, category_name)
    dlg.present()
    dlg.wait_window()
    return dlg.result


def show_shortcuts_help(parent, rows: list[tuple[str, str]]) -> None:
    """Present the non-blocking keyboard-shortcut cheat sheet popup."""
    ShortcutHelpDialog(parent, rows).present()
