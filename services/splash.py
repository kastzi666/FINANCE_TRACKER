"""Animated startup splash screen with a floating logo, fade transitions, and indeterminate bar.

Uses plain `tkinter` + `Pillow` only (no CustomTkinter or `view.theme` imports) so it can appear
immediately before heavy UI modules are imported. Color tokens mirror `view/theme.py`.

Animations are wall-clock driven (`time.monotonic()`) and rendered whenever the main thread calls
`pump()` / `run_until()` while heavy initialization runs on a background thread (see `main.py`).
"""
from __future__ import annotations

import logging
import math
import sys
import time
import tkinter as tk
from tkinter import font as tkfont
from typing import Callable, Optional

from services.i18n import t
from services.resources import asset_path

log = logging.getLogger("financetracker.splash")

# ---------- Palette tokens (mirroring view/theme.py for Dark & Light modes) ----------
BG, BORDER, TRACK = "#14161b", "#2e3440", "#262b35"
ACCENT, TEXT, MUTED, SHADOW = "#4f8cff", "#e6e8ee", "#8b93a3", "#0d0f13"

_DARK = {
    "BG": BG,
    "BORDER": BORDER,
    "TRACK": TRACK,
    "ACCENT": ACCENT,
    "TEXT": TEXT,
    "MUTED": MUTED,
    "SHADOW": SHADOW,
}
_LIGHT = {
    "BG": "#f4f6f8",
    "BORDER": "#cbd2dc",
    "TRACK": "#dce3eb",
    "ACCENT": "#2563eb",
    "TEXT": "#1f2937",
    "MUTED": "#596579",
    "SHADOW": "#d8dfe8",
}
PALETTES = {"dark": _DARK, "light": _LIGHT}


def splash_palette(mode: str = "dark") -> dict[str, str]:
    """Return a copy of the splash color palette for `'dark'` or `'light'` (defaults to `'dark'`)."""
    return dict(PALETTES.get(mode, _DARK))

# ---------- Geometry (logical px, scaled by display DPI factor) ----------
WIDTH, HEIGHT = 420, 380
IMAGE_SIZE = 128
FLOAT_AMPLITUDE = 8            # vertical float excursion in logical px
FLOAT_PERIOD = 2.2             # seconds per full sinusoidal float cycle
BAR_WIDTH, BAR_HEIGHT = 200, 4
BAR_SEGMENT = 0.32             # moving indicator width as a fraction of track width
BAR_SPEED = 0.8                # indicator sweeps per second

# ---------- Timing ----------
MIN_SECONDS = 1.5              # minimum display time to prevent brief startup flash on fast PCs
FADE_IN_S, FADE_OUT_S = 0.35, 0.25
FRAME_S = 0.016                # ~60 FPS frame interval


# =====================================================================
#  Pure animation math helpers (window-free, directly unit-testable)
# =====================================================================
def fade_alpha(elapsed: float, duration: float) -> float:
    """Linearly ramp opacity from 0.0 to 1.0 over `duration` seconds."""
    if duration <= 0:
        return 1.0
    return max(0.0, min(1.0, elapsed / duration))


def float_phase(elapsed: float, period: float = FLOAT_PERIOD) -> float:
    """Return sinusoidal vertical oscillation phase in `[-1.0, 1.0]`."""
    return math.sin(2 * math.pi * elapsed / period)


def progress_segment(elapsed: float, track_w: float, seg_w: float,
                     speed: float = BAR_SPEED) -> tuple[float, float]:
    """Return `(left, right)` of the moving progress segment clamped to `[0, track_w]`."""
    cycle = (elapsed * speed) % 1.0
    left = -seg_w + (track_w + seg_w) * cycle
    return max(0.0, left), min(track_w, left + seg_w)


# =====================================================================
#  Splash window
# =====================================================================
class SplashScreen:
    """Borderless, DPI-scaled plain-Tk splash window animated on the main thread."""

    def __init__(self, title: Optional[str] = None, subtitle: Optional[str] = None,
                 min_seconds: float = MIN_SECONDS, mode: str = "dark"):
        title = t("common.app_title") if title is None else title
        subtitle = t("splash.subtitle") if subtitle is None else subtitle
        self._palette = p = splash_palette(mode)
        self._min_seconds = min_seconds
        self._status = ""                    # written from worker thread, rendered on main thread
        self._shown_status: Optional[str] = None
        self._alpha: Optional[float] = None
        self._closing_at: Optional[float] = None
        self._dead = False
        self._photo = None
        self._img_id = None

        self.root: Optional[tk.Tk] = tk.Tk()
        root = self.root
        root.withdraw()                      # keep hidden during layout setup to prevent flicker
        root.title(title)
        s = self._scale = max(1.0, root.winfo_fpixels("1i") / 96.0)
        w, h = round(WIDTH * s), round(HEIGHT * s)
        x = max(0, (root.winfo_screenwidth() - w) // 2)
        y = max(0, (root.winfo_screenheight() - h) // 2 - round(20 * s))
        root.overrideredirect(True)          # frameless window
        if sys.platform == "win32":
            try:
                root.attributes("-toolwindow", True)   # never create a taskbar button on Windows
            except tk.TclError:
                pass
        root.geometry(f"{w}x{h}+{x}+{y}")
        root.configure(bg=p["BG"])
        try:
            root.attributes("-topmost", True)
        except tk.TclError:
            pass
        self._set_alpha(0.0)

        canvas = self._canvas = tk.Canvas(root, width=w, height=h, bg=p["BG"], bd=0,
                                          highlightthickness=1, highlightbackground=p["BORDER"])
        canvas.pack(fill="both", expand=True)
        self._build(canvas, w, title, subtitle)

        self._t0 = time.monotonic()
        self._draw_frame(0.0)
        root.deiconify()
        root.lift()
        self.pump()

    # ---------- Canvas construction ----------
    def _build(self, canvas: tk.Canvas, w: int, title: str, subtitle: str) -> None:
        p = self._palette
        s = self._scale
        family = tkfont.nametofont("TkDefaultFont").actual("family")
        self._cx = w / 2
        self._img_y = 140 * s
        self._shadow_y = 222 * s
        self._bar_x0 = self._cx - BAR_WIDTH * s / 2
        self._bar_w = BAR_WIDTH * s
        self._bar_y0 = 326 * s
        self._bar_y1 = self._bar_y0 + BAR_HEIGHT * s

        self._shadow = canvas.create_oval(0, 0, 0, 0, fill=p["SHADOW"], outline="")
        self._photo = self._load_image(round(IMAGE_SIZE * s))
        if self._photo is not None:
            self._img_id = canvas.create_image(self._cx, self._img_y, image=self._photo)
        canvas.create_text(self._cx, 262 * s, text=title, fill=p["TEXT"],
                           font=(family, -round(26 * s), "bold"))
        canvas.create_text(self._cx, 291 * s, text=subtitle, fill=p["MUTED"],
                           font=(family, -round(13 * s)))
        canvas.create_rectangle(self._bar_x0, self._bar_y0, self._bar_x0 + self._bar_w,
                                self._bar_y1, fill=p["TRACK"], outline="")
        self._bar = canvas.create_rectangle(self._bar_x0, self._bar_y0, self._bar_x0,
                                            self._bar_y1, fill=p["ACCENT"], outline="")
        self._status_id = canvas.create_text(self._cx, 352 * s, text="", fill=p["MUTED"],
                                             font=(family, -round(12 * s)))

    @staticmethod
    def _load_image(px: int):
        """Load and resize `assets/splash.png`; return None if missing so the splash degrades gracefully."""
        try:
            from PIL import Image, ImageTk
            img = Image.open(asset_path("splash.png")).convert("RGBA")
            img = img.resize((px, px), Image.Resampling.LANCZOS)
            return ImageTk.PhotoImage(img)
        except Exception:
            log.warning("Δεν φορτώθηκε το λογότυπο του splash", exc_info=True)
            return None

    # ---------- Public API ----------
    def set_status(self, text: str) -> None:
        """Set the status caption below the progress bar (safe to call from a background thread)."""
        self._status = text

    def pump(self) -> None:
        """Render one animation frame and process pending Tk events (must be called on the main thread)."""
        if self._dead or self.root is None:
            return
        now = time.monotonic()
        try:
            if self._closing_at is not None:
                alpha = 1.0 - fade_alpha(now - self._closing_at, FADE_OUT_S)
            else:
                alpha = fade_alpha(now - self._t0, FADE_IN_S)
            if self._alpha is None or abs(alpha - self._alpha) > 0.004:
                self._set_alpha(alpha)
            self._draw_frame(now - self._t0)
            self.root.update()
        except tk.TclError:                  # window closed externally by the user (e.g. Alt+F4)
            self._dead = True

    def run_until(self, done: Callable[[], bool]) -> None:
        """Animate the splash until `done()` is True AND `min_seconds` have elapsed."""
        while not (done() and time.monotonic() - self._t0 >= self._min_seconds):
            self.pump()
            time.sleep(FRAME_S)

    def close(self) -> None:
        """Play the fade-out transition and destroy the underlying Tk root."""
        self._closing_at = time.monotonic()
        while not self._dead and time.monotonic() - self._closing_at < FADE_OUT_S:
            self.pump()
            time.sleep(FRAME_S)
        self.destroy()

    def destroy(self) -> None:
        """Destroy the Tk root immediately without fading out."""
        root = self.root
        if root is not None:
            try:
                root.withdraw()
            except tk.TclError:
                pass
            try:
                root.destroy()
            except tk.TclError:
                pass
            if getattr(tk, "_default_root", None) is root:
                tk._default_root = None
        self.root, self._dead = None, True
        self._photo = None

    # ---------- Internals ----------
    def _set_alpha(self, alpha: float) -> None:
        self._alpha = alpha
        try:
            self.root.attributes("-alpha", alpha)
        except tk.TclError:                  # e.g. Linux X11 without a compositor: renders opaque without fade
            pass

    def _draw_frame(self, t: float) -> None:
        s, c = self._scale, self._canvas
        phase = float_phase(t)               # -1.0 (highest point) .. +1.0 (lowest point)
        if self._img_id is not None:
            c.coords(self._img_id, self._cx, self._img_y + phase * FLOAT_AMPLITUDE * s)
        half_w = 44 * s * (1 + 0.12 * phase)     # ground shadow widens as the floating logo descends
        half_h = 6 * s * (1 + 0.12 * phase)
        c.coords(self._shadow, self._cx - half_w, self._shadow_y - half_h,
                 self._cx + half_w, self._shadow_y + half_h)
        left, right = progress_segment(t, self._bar_w, self._bar_w * BAR_SEGMENT)
        c.coords(self._bar, self._bar_x0 + left, self._bar_y0, self._bar_x0 + right, self._bar_y1)
        if self._status != self._shown_status:
            self._shown_status = self._status
            c.itemconfigure(self._status_id, text=self._status)
