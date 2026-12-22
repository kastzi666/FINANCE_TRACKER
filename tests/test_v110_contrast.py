"""WCAG AA contrast ratio verification for Dark and Light theme palettes (M7.8)."""
from __future__ import annotations

import unittest

from view import theme

AA_NORMAL_TEXT = 4.5
AA_GRAPHICAL = 3.0


def _relative_luminance(hex_color: str) -> float:
    """Compute WCAG 2.1 relative luminance for a `#rrggbb` color string."""
    h = hex_color.lstrip("#")
    if len(h) != 6:
        raise ValueError(f"Expected #rrggbb hex color, got {hex_color!r}")
    channels = [int(h[i:i + 2], 16) / 255.0 for i in (0, 2, 4)]
    linear = [
        c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4
        for c in channels
    ]
    return 0.2126 * linear[0] + 0.7152 * linear[1] + 0.0722 * linear[2]


def contrast_ratio(fg: str, bg: str) -> float:
    """Return the WCAG 2.1 contrast ratio (>= 1.0) between two `#rrggbb` colors."""
    l1 = _relative_luminance(fg)
    l2 = _relative_luminance(bg)
    lighter, darker = max(l1, l2), min(l1, l2)
    return (lighter + 0.05) / (darker + 0.05)


class ThemeContrastTests(unittest.TestCase):
    """Verify every required foreground/background token pair meets WCAG AA in Dark and Light modes."""

    SURFACES = ("BG", "SIDEBAR", "CARD", "CARD_ALT")
    TEXT_TOKENS = ("TEXT", "TEXT_MUTED", "DANGER", "SUCCESS", "WARNING")
    SOLID_PAIRS = (
        ("ON_ACCENT", "ACCENT"),
        ("ON_DANGER", "DANGER_SOLID"),
        ("ON_WARNING", "WARNING"),
    )

    def _assert_palette(self, mode: str, palette: dict[str, str]) -> None:
        for surface in self.SURFACES:
            bg = palette[surface]
            for fg_name in self.TEXT_TOKENS:
                fg = palette[fg_name]
                ratio = contrast_ratio(fg, bg)
                with self.subTest(mode=mode, fg=fg_name, bg=surface):
                    self.assertGreaterEqual(
                        ratio, AA_NORMAL_TEXT,
                        f"[{mode}] {fg_name} ({fg}) on {surface} ({bg}) = {ratio:.2f}:1 < {AA_NORMAL_TEXT}",
                    )
        for fg_name, bg_name in self.SOLID_PAIRS:
            fg, bg = palette[fg_name], palette[bg_name]
            ratio = contrast_ratio(fg, bg)
            with self.subTest(mode=mode, fg=fg_name, bg=bg_name):
                self.assertGreaterEqual(
                    ratio, AA_NORMAL_TEXT,
                    f"[{mode}] {fg_name} ({fg}) on {bg_name} ({bg}) = {ratio:.2f}:1 < {AA_NORMAL_TEXT}",
                )

    def test_dark_palette_meets_wcag_aa(self):
        self._assert_palette("dark", theme._DARK)

    def test_light_palette_meets_wcag_aa(self):
        self._assert_palette("light", theme._LIGHT)

    def test_required_tokens_exported_on_module(self):
        for token in ("ON_ACCENT", "ON_DANGER", "ON_WARNING", "DANGER_SOLID", "DANGER_SOLID_HOVER"):
            self.assertTrue(hasattr(theme, token), f"Missing token {token} on view.theme")
            self.assertIn(token, theme._DARK)
            self.assertIn(token, theme._LIGHT)


if __name__ == "__main__":
    unittest.main()
