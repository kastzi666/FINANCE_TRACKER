"""Headless unit tests for donut center font sizing, legend layout, and trend chart scaling."""
from __future__ import annotations

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from view.widgets import charts                                   # noqa: E402
from view.widgets.charts import (LEGEND_FONT, LEGEND_MIN_FONT, LEGEND_MIN_SPACING,   # noqa: E402
                                 LEGEND_SPACING, MAX_FONT, MIN_FONT, center_font_size, legend_layout,
                                 monthly_trend_layout)

DPI = 100


class TestCenterFontSize(unittest.TestCase):
    def test_always_within_limits(self):
        for w, h in ((200, 150), (700, 360), (1200, 700), (3000, 2000)):
            for text in ("", "5,00 €", "1.712,18 €", "1.234.567,89 €"):
                with self.subTest(w=w, h=h, text=text):
                    size = center_font_size(w, h, DPI, text)
                    self.assertGreaterEqual(size, MIN_FONT)
                    self.assertLessEqual(size, MAX_FONT)

    def test_longer_text_is_never_larger(self):
        short = center_font_size(700, 360, DPI, "5,00 €")
        long_ = center_font_size(700, 360, DPI, "1.234.567,89 €")
        self.assertLessEqual(long_, short)

    def test_bigger_figure_is_never_smaller(self):
        small = center_font_size(500, 260, DPI, "1.712,18 €")
        big = center_font_size(900, 480, DPI, "1.712,18 €")
        self.assertGreaterEqual(big, small)

    def test_text_fits_inside_the_hole_when_not_clamped(self):
        text = "1.712,18 €"
        for w, h in ((700, 360), (900, 480), (1100, 600)):
            with self.subTest(w=w, h=h):
                size = center_font_size(w, h, DPI, text)
                if MIN_FONT < size < MAX_FONT:                    # unclamped -> exercises formula
                    text_px = size * DPI / 72 * charts.CHAR_WIDTH * len(text)
                    pie = min(w * charts.AXES_RECT[2], h * charts.AXES_RECT[3]) * 2 / charts.PIE_SPAN
                    hole = pie * (1 - charts.RING_WIDTH)
                    self.assertLessEqual(text_px, hole + 1e-6)


class TestLegendLayout(unittest.TestCase):
    ROWS, CHARS = 8, 48                                   # 8 categories; longest label ~48 chars

    def layout(self, w, h, rows=None, chars=None):
        return legend_layout(w, h, DPI, self.ROWS if rows is None else rows,
                             self.CHARS if chars is None else chars)

    def test_roomy_figure_keeps_the_default_look(self):
        self.assertEqual(self.layout(1100, 480), (LEGEND_FONT, LEGEND_SPACING))

    def test_always_within_limits(self):
        for w, h in ((300, 100), (600, 210), (700, 360), (1100, 480), (2000, 900)):
            with self.subTest(w=w, h=h):
                font, spacing = self.layout(w, h)
                self.assertGreaterEqual(font, LEGEND_MIN_FONT)
                self.assertLessEqual(font, LEGEND_FONT)
                self.assertGreaterEqual(spacing, LEGEND_MIN_SPACING)
                self.assertLessEqual(spacing, LEGEND_SPACING)

    def test_small_height_tightens_spacing_before_shrinking_the_font(self):
        font, spacing = self.layout(1100, 230)
        self.assertEqual(font, LEGEND_FONT)
        self.assertLess(spacing, LEGEND_SPACING)

    def test_narrow_figure_shrinks_the_font(self):
        wide, narrow = self.layout(1100, 480)[0], self.layout(600, 480)[0]
        self.assertLess(narrow, wide)

    def test_legend_height_fits_when_not_at_the_limits(self):
        for w, h in ((900, 300), (1000, 350)):
            with self.subTest(w=w, h=h):
                font, spacing = self.layout(w, h)
                if font > LEGEND_MIN_FONT and spacing > LEGEND_MIN_SPACING:
                    rows_px = self.ROWS * font * DPI / 72 * (1.25 + spacing)
                    self.assertLessEqual(rows_px, h * 0.90 + 1e-6)

    def test_empty_legend_does_not_crash(self):
        self.assertEqual(self.layout(700, 360, rows=0, chars=0)[0], LEGEND_FONT)


class TestMonthlyTrendLayout(unittest.TestCase):
    def test_scales_figure_with_available_size(self):
        small_size, small_step = monthly_trend_layout(600, 360, 12)
        large_size, large_step = monthly_trend_layout(1200, 720, 12)
        self.assertEqual(small_size, (6.0, 3.6))
        self.assertEqual(large_size, (12.0, 7.2))
        self.assertEqual((small_step, large_step), (2, 2))

    def test_caps_month_labels_at_about_ten_ticks_and_handles_empty_series(self):
        self.assertEqual(monthly_trend_layout(900, 500, 48)[1], 5)
        self.assertEqual(monthly_trend_layout(200, 150, 0), ((3.6, 2.6), 1))


if __name__ == "__main__":
    unittest.main(verbosity=2)
