"""Compact square icon button (`✎` edit/rename, `✕` delete, `⧉` duplicate/repeat).

Icons are rasterized with Pillow rather than relying on Unicode glyphs or colored emoji so rendering
is crisp across HiDPI scales and avoids Tk 8.6 Xft color-emoji crashes on Linux.
"""
from __future__ import annotations

import customtkinter as ctk
from PIL import Image, ImageDraw

from view import theme

_S = 96          # oversampled Pillow canvas size (downsampled to 20x20 by CTkImage for crisp HiDPI edges)


def _pencil(color: str) -> Image.Image:
    """Draw a 45°-rotated pencil icon (body + tip + eraser)."""
    img = Image.new("RGBA", (_S, _S), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    d.rectangle((25, 40, 75, 56), fill=color)                 # shaft
    d.polygon([(21, 40), (21, 56), (5, 48)], fill=color)      # nib
    d.rectangle((79, 40, 87, 56), fill=color)                 # eraser (separated by gap)
    return img.rotate(45, resample=Image.BICUBIC)             # diagonal orientation: nib bottom-left


def _cross(color: str) -> Image.Image:
    """Draw an `✕` cross with rounded circular end-caps."""
    img = Image.new("RGBA", (_S, _S), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    d.line((28, 28, 68, 68), fill=color, width=11)
    d.line((68, 28, 28, 68), fill=color, width=11)
    for x, y in ((28, 28), (68, 68), (68, 28), (28, 68)):     # rounded caps
        d.ellipse((x - 5.5, y - 5.5, x + 5.5, y + 5.5), fill=color)
    return img


def _copy(color: str) -> Image.Image:
    """Draw two overlapping sheets representing duplicate/repeat."""
    img = Image.new("RGBA", (_S, _S), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    d.rectangle((17, 10, 61, 58), outline=color, width=8)
    d.rectangle((35, 30, 79, 82), outline=color, width=8)
    return img


_ICONS = {"✎": _pencil, "✕": _cross, "⧉": _copy}      # maps caller glyph shorthand to Pillow renderer


class IconButton(ctk.CTkButton):
    """Square `CTkButton` displaying a Pillow-drawn action icon (or plain text fallback) with optional tooltip."""

    def __init__(self, master, glyph: str, command, *, danger: bool = False, size: int = 36,
                 tooltip: str | None = None):
        color = theme.DANGER if danger else theme.TEXT
        draw = _ICONS.get(glyph)
        if draw:
            img = draw(color)
            look = dict(text="", image=ctk.CTkImage(light_image=img, dark_image=img, size=(20, 20)))
        else:                                                  # unknown glyph -> render literal text
            look = dict(text=glyph, font=theme.font(15, "bold"), text_color=color)
        super().__init__(master, width=size, height=size, corner_radius=8,
                         fg_color=theme.CARD_ALT,
                         hover_color=theme.DANGER_BG if danger else theme.HOVER,
                         command=command, **look)
        if tooltip:
            from view.widgets.tooltip import Tooltip
            Tooltip(self, tooltip)
