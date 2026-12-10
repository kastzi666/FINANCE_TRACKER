"""Headless tests for dialog visibility, Windows dark titlebar attributes, and CTkToplevel contracts."""
from __future__ import annotations

import ctypes
import logging
import sys
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

logging.getLogger("financetracker").addHandler(logging.NullHandler())   # silence logger warnings during tests

from view.widgets.utils import find_open_dialog, keep_visible, set_dark_titlebar    # noqa: E402


class FakeWindow:
    """Minimal CTkToplevel stub recording calls and executing scheduled after() callbacks on demand."""

    def __init__(self, state: str = "normal", exists: bool = True):
        self._state, self._exists = state, exists
        self.timers: list = []
        self.calls: list[str] = []
        self.grabbed = None

    def after(self, ms, fn):
        self.timers.append((ms, fn))

    def run_timers(self) -> None:
        for _, fn in sorted(self.timers, key=lambda t: t[0]):
            fn()

    def winfo_exists(self): return self._exists
    def state(self): return self._state
    def deiconify(self): self.calls.append("deiconify"); self._state = "normal"
    def lift(self): self.calls.append("lift")
    def focus_force(self): self.calls.append("focus_force")
    def grab_current(self): return self.grabbed
    def grab_set(self): self.calls.append("grab_set"); self.grabbed = self


class TestKeepVisible(unittest.TestCase):
    def test_schedules_several_checks(self):
        win = FakeWindow()
        keep_visible(win)
        self.assertGreaterEqual(len(win.timers), 3)

    def test_visible_window_is_left_alone(self):
        win = FakeWindow(state="normal")
        keep_visible(win)
        win.run_timers()
        self.assertEqual(win.calls, [])

    def test_hidden_window_is_shown_again_and_regrabbed(self):
        win = FakeWindow(state="withdrawn")
        keep_visible(win)
        win.run_timers()
        self.assertEqual(win.state(), "normal")
        self.assertEqual(win.calls.count("deiconify"), 1)       # subsequent checks are no-ops once visible
        self.assertIn("grab_set", win.calls)
        self.assertIs(win.grabbed, win)

    def test_existing_grab_is_not_set_twice(self):
        win = FakeWindow(state="withdrawn")
        win.grabbed = win
        keep_visible(win)
        win.run_timers()
        self.assertNotIn("grab_set", win.calls)

    def test_hidden_again_later_is_restored_again(self):
        win = FakeWindow(state="normal")
        keep_visible(win)
        first, *rest = sorted(win.timers, key=lambda t: t[0])
        first[1]()                                              # first check: already visible
        win._state = "withdrawn"                                # CustomTkinter withdraws it again
        for _, fn in rest:
            fn()
        self.assertEqual(win.state(), "normal")

    def test_destroyed_window_is_ignored(self):
        win = FakeWindow(state="withdrawn", exists=False)
        keep_visible(win)
        win.run_timers()
        self.assertEqual(win.calls, [])

    def test_errors_in_the_window_never_propagate(self):
        class Broken(FakeWindow):
            def state(self): raise RuntimeError("boom")
        win = Broken()
        keep_visible(win)
        win.run_timers()                                        # must not raise


class FakeNativeWindow:
    def update_idletasks(self): pass
    def winfo_id(self): return 111


class TestSetDarkTitlebar(unittest.TestCase):
    def run_on_windows(self, get_parent=222, results=(0,)):
        """Invoke set_dark_titlebar on simulated Windows with a mocked ctypes.windll."""
        windll = mock.MagicMock()
        windll.user32.GetParent.return_value = get_parent
        windll.dwmapi.DwmSetWindowAttribute.side_effect = list(results)
        with mock.patch.object(sys, "platform", "win32"), mock.patch.object(ctypes, "windll", windll, create=True):
            set_dark_titlebar(FakeNativeWindow())
        return windll

    def test_does_nothing_outside_windows(self):
        windll = mock.MagicMock()
        with mock.patch.object(sys, "platform", "linux"), mock.patch.object(ctypes, "windll", windll, create=True):
            set_dark_titlebar(FakeNativeWindow())
        windll.dwmapi.DwmSetWindowAttribute.assert_not_called()

    def test_sets_the_dark_mode_attribute_on_the_wrapper_window(self):
        windll = self.run_on_windows()
        call = windll.dwmapi.DwmSetWindowAttribute
        self.assertEqual(call.call_count, 1)
        hwnd, attribute = call.call_args.args[:2]
        self.assertEqual((hwnd, attribute), (222, 20))

    def test_falls_back_to_the_older_attribute_when_the_first_fails(self):
        windll = self.run_on_windows(results=(1, 0))
        attributes = [c.args[1] for c in windll.dwmapi.DwmSetWindowAttribute.call_args_list]
        self.assertEqual(attributes, [20, 19])

    def test_uses_the_window_itself_when_there_is_no_wrapper(self):
        windll = self.run_on_windows(get_parent=0)
        self.assertEqual(windll.dwmapi.DwmSetWindowAttribute.call_args.args[0], 111)

    def test_errors_never_propagate(self):
        windll = mock.MagicMock()
        windll.user32.GetParent.side_effect = OSError("no dwm")
        with mock.patch.object(sys, "platform", "win32"), mock.patch.object(ctypes, "windll", windll, create=True):
            set_dark_titlebar(FakeNativeWindow())                # must not raise


class TestFindOpenDialog(unittest.TestCase):
    class Dialog:
        def __init__(self, exists=True): self._exists = exists
        def winfo_exists(self): return self._exists

    class Other:
        def winfo_exists(self): return True

    class Parent:
        def __init__(self, children): self._children = children
        def winfo_children(self): return self._children

    def test_returns_the_open_dialog(self):
        dialog = self.Dialog()
        self.assertIs(find_open_dialog(self.Parent([self.Other(), dialog]), self.Dialog), dialog)

    def test_returns_none_when_there_is_none_or_it_is_gone(self):
        self.assertIsNone(find_open_dialog(self.Parent([self.Other()]), self.Dialog))
        self.assertIsNone(find_open_dialog(self.Parent([self.Dialog(exists=False)]), self.Dialog))

    def test_errors_are_swallowed(self):
        class Broken:
            def winfo_children(self): raise RuntimeError("boom")
        self.assertIsNone(find_open_dialog(Broken(), self.Dialog))


class TestLibraryContract(unittest.TestCase):
    """Guard private CustomTkinter attributes relied upon to avoid Windows modal titlebar races."""

    def test_customtkinter_still_has_the_flag(self):
        import customtkinter as ctk
        self.assertTrue(hasattr(ctk.CTkToplevel, "_deactivate_windows_window_header_manipulation"),
                        f"Το CustomTkinter {ctk.__version__} δεν έχει πια το flag: ξαναελέγξτε το race των διαλόγων")

    def test_our_dialogs_turn_the_titlebar_manipulation_off(self):
        from view.widgets.datepicker import DatePickerPopup
        from view.widgets.popups import _Dialog
        for cls in (_Dialog, DatePickerPopup):
            with self.subTest(cls=cls.__name__):
                self.assertTrue(cls._deactivate_windows_window_header_manipulation)


if __name__ == "__main__":
    unittest.main(verbosity=2)
