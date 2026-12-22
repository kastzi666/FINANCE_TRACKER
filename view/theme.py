"""Centralized UI theme tokens (Dark & Light palettes, border radii, and cached `CTkFont` factory).

All view modules reference color tokens exclusively from this module (`theme.BG`, `theme.CARD`, etc.)
so live theme switching updates every newly built widget consistently.
"""
from functools import lru_cache
import customtkinter as ctk

# ---------- Color tokens (defaults to Dark mode until apply() runs) ----------
BG                 = "#14161b"   # root window background
SIDEBAR            = "#1a1d24"
CARD               = "#20242c"
CARD_ALT           = "#262b35"
BORDER             = "#2e3440"
HOVER              = "#2c323e"
NAV_ACTIVE         = "#26325a"
ACCENT             = "#2f6fe0"
ACCENT_HOVER       = "#2762cc"
ACCENT_SOFT        = "#8db4ff"
ON_ACCENT          = "#ffffff"
SUCCESS            = "#3fb27f"
WARNING            = "#e0a030"
ON_WARNING         = "#14161b"
DANGER             = "#f26b63"   # text/icon danger color on dark surfaces (WCAG AA >= 4.5:1)
DANGER_HOVER       = "#c9443d"
DANGER_SOLID       = "#c9443d"   # solid danger button background with ON_DANGER text
DANGER_SOLID_HOVER = "#b03630"
ON_DANGER          = "#ffffff"
DANGER_BG          = "#3a1f22"
DEBT_BG            = "#7a2d35"
SURPLUS_BG         = "#1f6a4a"
CLEAR_BG           = "#3a414d"
SECONDARY_BG       = "transparent"
TEXT               = "#e6e8ee"
TEXT_MUTED         = "#969fae"   # WCAG AA >= 4.5:1 on CARD_ALT (#262b35)
# Chart categorical palette (8 distinct muted tones readable on both dark and light cards)
CHART_COLORS = ["#4f8cff", "#3fb27f", "#e0a030", "#e5534b",
                "#a78bfa", "#2dd4bf", "#f472b6", "#94a3b8"]

RADIUS = 12                 # standard card corner radius in px

CURRENT_MODE = "dark"

_DARK = {
    "BG": "#14161b", "SIDEBAR": "#1a1d24", "CARD": "#20242c", "CARD_ALT": "#262b35",
    "BORDER": "#2e3440", "HOVER": "#2c323e", "NAV_ACTIVE": "#26325a",
    "ACCENT": "#2f6fe0", "ACCENT_HOVER": "#2762cc", "ACCENT_SOFT": "#8db4ff",
    "ON_ACCENT": "#ffffff",
    "SUCCESS": "#3fb27f", "WARNING": "#e0a030", "ON_WARNING": "#14161b",
    "DANGER": "#f26b63", "DANGER_HOVER": "#c9443d",
    "DANGER_SOLID": "#c9443d", "DANGER_SOLID_HOVER": "#b03630", "ON_DANGER": "#ffffff",
    "DANGER_BG": "#3a1f22", "TEXT": "#e6e8ee", "TEXT_MUTED": "#969fae",
    "DEBT_BG": "#7a2d35", "SURPLUS_BG": "#1f6a4a",
    "CLEAR_BG": "#3a414d", "SECONDARY_BG": "transparent",
}
_LIGHT = {
    "BG": "#f4f6f8", "SIDEBAR": "#e7ebf0", "CARD": "#ffffff", "CARD_ALT": "#edf0f4",
    "BORDER": "#cbd2dc", "HOVER": "#dce3eb", "NAV_ACTIVE": "#d4e2ff",
    "ACCENT": "#2563eb", "ACCENT_HOVER": "#1d4ed8", "ACCENT_SOFT": "#1e40af",
    "ON_ACCENT": "#ffffff",
    "SUCCESS": "#127342", "WARNING": "#9a5400", "ON_WARNING": "#ffffff",
    "DANGER": "#b42318", "DANGER_HOVER": "#912018",
    "DANGER_SOLID": "#b42318", "DANGER_SOLID_HOVER": "#912018", "ON_DANGER": "#ffffff",
    "DANGER_BG": "#fee4e2", "TEXT": "#1f2937", "TEXT_MUTED": "#546074",
    "DEBT_BG": "#9f2f3f", "SURPLUS_BG": "#2f7d5a",
    "CLEAR_BG": "#dde3ea", "SECONDARY_BG": "transparent",
}


def apply(mode: str = "dark") -> None:
    """Activate `'dark'` or `'light'` palette tokens and CustomTkinter appearance before building widgets."""
    if mode not in ("dark", "light"):
        raise ValueError(f"Unknown theme: {mode}")
    global CURRENT_MODE
    CURRENT_MODE = mode
    globals().update(_DARK if mode == "dark" else _LIGHT)
    font.cache_clear()
    ctk.set_appearance_mode("dark" if mode == "dark" else "light")
    ctk.set_default_color_theme("dark-blue")


@lru_cache(maxsize=None)
def font(size: int = 14, weight: str = "normal") -> ctk.CTkFont:
    """Return a cached `CTkFont` (pixel-sized for consistent typography across Windows and Linux;
    must be called only after the root `CTk` window exists)."""
    return ctk.CTkFont(size=size, weight=weight)
