"""Tk-free Pillow line icons for sidebar navigation and rail actions.

Draws crisp vector-like strokes on a 96x96 RGBA canvas (downsampled cleanly by CTkImage on HiDPI)
using colors supplied from `view/theme.py` so both Dark and Light mode work without bundled PNGs
or colored emoji (which can crash Tk 8.6 on Linux).
"""
from __future__ import annotations

from functools import lru_cache
from typing import Callable

from PIL import Image, ImageDraw

_CANVAS = 96


def _cap_line(d: ImageDraw.ImageDraw, x1: float, y1: float, x2: float, y2: float,
              color: str, width: int = 8) -> None:
    """Line segment with rounded circular end-caps."""
    d.line((x1, y1, x2, y2), fill=color, width=width)
    r = width / 2.0 - 0.5
    for x, y in ((x1, y1), (x2, y2)):
        d.ellipse((x - r, y - r, x + r, y + r), fill=color)


def _polyline(d: ImageDraw.ImageDraw, pts: list[tuple[float, float]],
              color: str, width: int = 8) -> None:
    for a, b in zip(pts, pts[1:]):
        _cap_line(d, a[0], a[1], b[0], b[1], color, width)


def _draw_dashboard(d: ImageDraw.ImageDraw, color: str) -> None:
    """2x2 rounded grid."""
    for x0, y0 in ((14, 14), (54, 14), (14, 54), (54, 54)):
        d.rounded_rectangle((x0, y0, x0 + 28, y0 + 28), radius=6, outline=color, width=7)


def _draw_income(d: ImageDraw.ImageDraw, color: str) -> None:
    """Circle with inward/downward arrow."""
    d.ellipse((12, 12, 84, 84), outline=color, width=7)
    _cap_line(d, 48, 28, 48, 64, color, 8)
    _polyline(d, [(33, 50), (48, 65), (63, 50)], color, 8)


def _draw_expenses(d: ImageDraw.ImageDraw, color: str) -> None:
    """Circle with outward/upward arrow."""
    d.ellipse((12, 12, 84, 84), outline=color, width=7)
    _cap_line(d, 48, 66, 48, 30, color, 8)
    _polyline(d, [(33, 44), (48, 29), (63, 44)], color, 8)


def _draw_transfers(d: ImageDraw.ImageDraw, color: str) -> None:
    """Opposing horizontal arrows (⇄)."""
    _cap_line(d, 18, 34, 76, 34, color, 8)
    _polyline(d, [(60, 20), (76, 34), (60, 48)], color, 8)
    _cap_line(d, 78, 62, 20, 62, color, 8)
    _polyline(d, [(36, 48), (20, 62), (36, 76)], color, 8)


def _draw_stats(d: ImageDraw.ImageDraw, color: str) -> None:
    """Three vertical bars over a baseline."""
    _cap_line(d, 14, 80, 82, 80, color, 7)
    for x0, top in ((20, 50), (42, 24), (64, 38)):
        d.rounded_rectangle((x0, top, x0 + 12, 74), radius=4, fill=color)


def _draw_debt(d: ImageDraw.ImageDraw, color: str) -> None:
    """Card with magnetic stripe and chip."""
    d.rounded_rectangle((12, 22, 84, 74), radius=9, outline=color, width=7)
    d.rectangle((14, 35, 82, 45), fill=color)
    _cap_line(d, 26, 59, 44, 59, color, 7)


def _draw_settings(d: ImageDraw.ImageDraw, color: str) -> None:
    """Three horizontal slider tracks with knobs."""
    for y, kx in ((24, 36), (48, 62), (72, 42)):
        _cap_line(d, 14, y, kx - 11, y, color, 7)
        _cap_line(d, kx + 11, y, 82, y, color, 7)
        d.ellipse((kx - 9, y - 9, kx + 9, y + 9), outline=color, width=6)


def _draw_backup(d: ImageDraw.ImageDraw, color: str) -> None:
    """Archive box with lid and slot."""
    d.rounded_rectangle((12, 18, 84, 34), radius=5, outline=color, width=7)
    d.rounded_rectangle((18, 34, 78, 78), radius=7, outline=color, width=7)
    _cap_line(d, 38, 52, 58, 52, color, 7)


def _draw_excel(d: ImageDraw.ImageDraw, color: str) -> None:
    """Spreadsheet page with grid lines."""
    d.rounded_rectangle((16, 12, 80, 84), radius=8, outline=color, width=7)
    _cap_line(d, 20, 38, 76, 38, color, 6)
    _cap_line(d, 20, 60, 76, 60, color, 6)
    _cap_line(d, 46, 38, 46, 80, color, 6)


ICON_DRAWERS: dict[str, Callable[[ImageDraw.ImageDraw, str], None]] = {
    "dashboard": _draw_dashboard,
    "income": _draw_income,
    "expenses": _draw_expenses,
    "transfers": _draw_transfers,
    "stats": _draw_stats,
    "debt": _draw_debt,
    "settings": _draw_settings,
    "backup": _draw_backup,
    "excel": _draw_excel,
}


@lru_cache(maxsize=256)
def _render_cached(name: str, color: str, size: int) -> Image.Image:
    drawer = ICON_DRAWERS.get(name)
    if drawer is None:
        raise KeyError(f"Unknown icon: {name!r}")
    img = Image.new("RGBA", (_CANVAS, _CANVAS), (0, 0, 0, 0))
    drawer(ImageDraw.Draw(img), color)
    if size != _CANVAS:
        img = img.resize((size, size), Image.Resampling.LANCZOS)
    return img


def draw(name: str, color: str, size: int = _CANVAS) -> Image.Image:
    """Return an RGBA Pillow image for icon `name` rendered in `color`."""
    return _render_cached(name, color, size).copy()
