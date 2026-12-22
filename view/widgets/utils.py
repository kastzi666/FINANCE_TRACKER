"""Cross-platform window geometry, DPI scaling, icon, focus-safety, and CustomTkinter visibility workarounds."""
from __future__ import annotations

import logging
import sys

from services.resources import asset_path

log = logging.getLogger("financetracker.ui")

_linux_icon = None            # retain PhotoImage reference so Python GC does not free the window icon


def get_scaling(widget) -> float:
    """Return CustomTkinter's active window scaling factor for `widget` (defaults to `1.0`)."""
    try:
        return float(widget._get_window_scaling())
    except Exception:
        return 1.0


def install_safe_focus() -> None:
    """Patch `tk.Misc.focus_set` / `focus_force` / `Canvas.focus` to ignore already-destroyed widgets.

    Prevents `TclError` crashes from delayed internal CustomTkinter `after()` callbacks firing right
    after a theme/language UI rebuild destroys old widgets.
    """
    import tkinter as tk
    if getattr(tk.Misc, "_safe_focus_installed", False):
        return

    def make(original):
        def safe(self, *args, **kwargs):
            try:
                if not self.winfo_exists():
                    return None
                return original(self, *args, **kwargs)
            except tk.TclError:
                return None
        return safe

    for name in ("focus_set", "focus_force"):
        setattr(tk.Misc, name, make(getattr(tk.Misc, name)))
    tk.Misc.focus = tk.Misc.focus_set
    tk.Canvas.focus = make(tk.Canvas.focus)
    tk.Misc._safe_focus_installed = True



def apply_window_icon(win) -> None:
    """Apply the bundled application icon (`assets/app.ico` on Windows, `assets/app.png` elsewhere).

    On Windows, CustomTkinter overrides the window icon ~200 ms after `CTk` creation if none was set
    via its own constructor; re-applying at 250 ms ensures our custom icon wins. Never raises.
    """
    def apply() -> None:
        global _linux_icon
        try:
            if not win.winfo_exists():
                return
            if sys.platform == "win32":
                ico = asset_path("app.ico")
                if ico.is_file():
                    ico_str = str(ico)
                    win.iconbitmap(ico_str)
                    try:
                        win.iconbitmap(default=ico_str)
                    except Exception:
                        pass
            else:
                if _linux_icon is None:
                    from PIL import Image, ImageTk
                    _linux_icon = ImageTk.PhotoImage(Image.open(asset_path("app.png")))
                win.iconphoto(False, _linux_icon)
        except Exception:
            log.debug("Failed to apply window icon", exc_info=True)

    apply()
    try:
        win.after(250, apply)
    except Exception:
        pass


def keep_visible(win, delays_ms: tuple = (20, 60, 150, 400, 1200)) -> None:
    """Watchdog ensuring a presented modal dialog is not left withdrawn by CustomTkinter on Windows.

    On Windows, CustomTkinter withdraws and re-deiconifies `CTkToplevel` windows shortly after
    `resizable()` to refresh titlebar colors. Under startup CPU load, that internal timer can race
    with dialog presentation and leave the dialog `withdrawn` while holding an active `grab_set()`,
    making the main window appear frozen. Polling at `delays_ms` recovers visibility and grab.
    """
    def check() -> None:
        try:
            if win.winfo_exists() and win.state() == "withdrawn":
                log.warning("Dialog %s was unexpectedly hidden (CustomTkinter); restored", type(win).__name__)
                win.deiconify()
                win.lift()
                win.focus_force()
                if win.grab_current() is not win:
                    win.grab_set()
        except Exception:
            log.debug("keep_visible check failed", exc_info=True)

    for ms in delays_ms:
        try:
            win.after(ms, check)
        except Exception:
            break


def set_dark_titlebar(win, dark: bool = True) -> None:
    """Set the Windows 10/11 immersive dark titlebar attribute directly via DWM without withdrawing `win`.

    Our dialogs set `_deactivate_windows_window_header_manipulation = True` to avoid CustomTkinter's
    withdraw/deiconify race, then call this helper while still withdrawn. No-op on non-Windows platforms.
    """
    if not sys.platform.startswith("win"):
        return
    try:
        import ctypes
        win.update_idletasks()                                     # ensure native HWND exists
        child = win.winfo_id()
        hwnd = ctypes.windll.user32.GetParent(child) or child      # outer frame HWND owning the titlebar
        value = ctypes.c_int(1 if dark else 0)
        for attribute in (20, 19):          # DWMWA_USE_IMMERSIVE_DARK_MODE (20 on Win10 20H1+/Win11, 19 on older builds)
            if ctypes.windll.dwmapi.DwmSetWindowAttribute(
                    hwnd, attribute, ctypes.byref(value), ctypes.sizeof(value)) == 0:
                break
    except Exception:
        log.debug("Failed to apply dark titlebar attribute", exc_info=True)


def find_open_dialog(parent, dialog_class):
    """Return an existing live `dialog_class` child of `parent` (or None) to prevent duplicate dialogs."""
    try:
        for child in parent.winfo_children():
            if isinstance(child, dialog_class) and child.winfo_exists():
                return child
    except Exception:
        log.debug("find_open_dialog check failed", exc_info=True)
    return None


def center_window(win, parent=None) -> None:
    """Center `win` over `parent` (or over the screen if `parent` is not viewable) using physical pixel geometry."""
    win.update_idletasks()
    w, h = win.winfo_reqwidth(), win.winfo_reqheight()
    if parent is not None and parent.winfo_viewable():
        px, py = parent.winfo_rootx(), parent.winfo_rooty()
        pw, ph = parent.winfo_width(), parent.winfo_height()
    else:
        px, py, pw, ph = 0, 0, win.winfo_screenwidth(), win.winfo_screenheight()
    x = max(0, px + (pw - w) // 2)
    y = max(0, py + (ph - h) // 2)
    win.geometry(f"+{x}+{y}")


def place_below(win, anchor, gap: int = 4) -> None:
    """Position `win` directly below `anchor` (flipping above `anchor` if it would clip off-screen)."""
    win.update_idletasks()
    w, h = win.winfo_reqwidth(), win.winfo_reqheight()
    sw, sh = win.winfo_screenwidth(), win.winfo_screenheight()
    x = anchor.winfo_rootx()
    y = anchor.winfo_rooty() + anchor.winfo_height() + gap
    if y + h > sh - 40:                       # insufficient space below -> flip above anchor
        y = anchor.winfo_rooty() - h - gap
    x = max(0, min(x, sw - w))
    y = max(0, y)
    win.geometry(f"+{x}+{y}")


def _measure_font_text(text: str, font=None) -> int:
    if not text:
        return 0
    if font is None:
        from view import theme
        font = theme.font(13)
    try:
        return int(font.measure(str(text)))
    except Exception:
        return len(str(text)) * 8


def btn_width(text: str, *, font=None, min_w: int = 84, pad: int = 28) -> int:
    """Compute a comfortable button width for the active language (avoids CTk's rigid 140px default
    on short labels and prevents tight/clipped margins on long Greek or English labels)."""
    return max(min_w, _measure_font_text(text, font) + pad)


def menu_width(values, *, font=None, min_w: int = 170, pad: int = 48) -> int:
    """Compute an OptionMenu/ComboBox width wide enough for its longest item plus dropdown arrow."""
    items = list(values or ())
    longest = max((_measure_font_text(item, font) for item in items), default=0)
    return max(min_w, longest + pad)
