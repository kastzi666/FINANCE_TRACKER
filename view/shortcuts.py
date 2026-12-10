"""Central keyboard-shortcut registry (Tk-free logic): key combo -> i18n label key -> handler.
Drives BOTH the window bindings and the F1 help popup."""
from __future__ import annotations

import sys
from dataclasses import dataclass, field
from typing import Any, Callable, Optional

from services.i18n import t

# Ctrl+<letter> must also work with the Greek keyboard layout (Tk keysyms)
GREEK_KEYSYMS = {
    "s": ("Greek_sigma", "Greek_SIGMA"), "b": ("Greek_beta", "Greek_BETA"),
    "f": ("Greek_phi", "Greek_PHI"), "r": ("Greek_rho", "Greek_RHO"),
    "e": ("Greek_epsilon", "Greek_EPSILON"), "n": ("Greek_nu", "Greek_NU"),
}
TEXT_INPUT_CLASSES = frozenset({"Entry", "TEntry", "Text", "TCombobox", "Spinbox", "TSpinbox"})
_MODIFIERS = {"Ctrl": "Control", "Shift": "Shift", "Alt": "Alt"}
_NAMED_KEYS = {"Enter": ("Return", "KP_Enter"), "Esc": ("Escape",),
               "Delete": ("Delete",), "/": ("slash",)}


WINDOWS_KEYCODES = {83: "S", 66: "B", 70: "F", 82: "R", 69: "E", 78: "N"}
STATE_SHIFT, STATE_CONTROL, STATE_ALT = 0x1, 0x4, 0x20000      # Tk/Windows modifier bitmask: Alt (and AltGr = Ctrl+Alt) = 0x20000


def keycode_combo(keycode: int, state: int) -> Optional[str]:
    """Translate a Windows virtual keycode + Tk modifier `state` into `'Ctrl+B'` / `'Ctrl+Shift+B'`.

    Returns None when the key is outside `WINDOWS_KEYCODES`, `Ctrl` is absent, or `Alt`/`AltGr` is held.
    Standard editing combos (`Ctrl+C/V/X/A/Z`) are intentionally omitted from `WINDOWS_KEYCODES` so
    native clipboard/undo bindings are never intercepted when typing in a Greek keyboard layout.
    """
    letter = WINDOWS_KEYCODES.get(keycode)
    if letter is None or not state & STATE_CONTROL or state & STATE_ALT:
        return None
    return f"Ctrl+Shift+{letter}" if state & STATE_SHIFT else f"Ctrl+{letter}"


def tk_sequences(combo: str) -> list[str]:
    """'Ctrl+S' -> ['<Control-s>', '<Control-S>', '<Control-Greek_sigma>', '<Control-Greek_SIGMA>']."""
    *mods, key = combo.split("+")
    prefix = "".join(f"{_MODIFIERS[m]}-" for m in mods)
    if len(key) == 1 and key.isalpha():
        low = key.lower()
        keys = [low, low.upper(), *GREEK_KEYSYMS.get(low, ())]      # lower/upper = CapsLock
    elif key.isdigit():
        keys = [f"Key-{key}"]                                       # '<Control-1>' would be a mouse button
    else:
        keys = list(_NAMED_KEYS.get(key, (key,)))
    return [f"<{prefix}{k}>" for k in keys]


@dataclass(frozen=True)
class Shortcut:
    combos: tuple[str, ...]
    label_key: str
    handler: Callable[[], None]
    scope: str = "global"                        # "tree": only when a history tree has focus
    modal_ok: bool = False                       # runs even while a dialog is open (Esc, F1)
    help_display: Optional[str] = None           # None -> combos joined; "" -> hidden in F1 popup
    label_params: dict[str, str] = field(default_factory=dict)

    @property
    def label(self) -> str:
        params = {k: t(v) for k, v in self.label_params.items()}
        return t(self.label_key, **params)

    @property
    def sequences(self) -> list[str]:
        return [s for c in self.combos for s in tk_sequences(c)]

    @property
    def display(self) -> str:
        return self.help_display if self.help_display is not None else " / ".join(self.combos)


def should_run(spec: Shortcut, focus_class: Optional[str], modal_open: bool) -> bool:
    if modal_open and not spec.modal_ok:
        return False
    if spec.scope == "tree":                     # plain Enter/Delete/Ctrl+R: never inside Entry/Text/combobox
        return focus_class == "Treeview"
    return True


class ShortcutRegistry:
    def __init__(self) -> None:
        self.entries: list[Shortcut] = []

    def add(self, combos, label_key: str, handler: Callable[[], None], **kw: Any) -> None:
        combos = (combos,) if isinstance(combos, str) else tuple(combos)
        self.entries.append(Shortcut(combos, label_key, handler, **kw))

    def find(self, combo: str) -> Shortcut:
        return next(e for e in self.entries if combo in e.combos)

    def all_combos(self) -> set[str]:
        return {c for e in self.entries for c in e.combos}

    def all_sequences(self) -> set[str]:
        return {s for e in self.entries for s in e.sequences}

    def help_rows(self) -> list[tuple[str, str]]:
        return [(e.display, e.label) for e in self.entries if e.display]

    def dispatch(self, spec: Shortcut, focus_class: Optional[str], modal_open: bool) -> Optional[str]:
        if not should_run(spec, focus_class, modal_open):
            return None
        spec.handler()
        return "break"

    def get(self, combo: str) -> Optional[Shortcut]:
        return next((e for e in self.entries if combo in e.combos), None)

    def dispatch_keycode(self, keycode: int, state: int, focus_class: Optional[str],
                         modal_open: bool, windows: Optional[bool] = None) -> Optional[str]:
        """Windows Greek-layout fallback: when Tk reports `keysym == '??'`, match by hardware keycode."""
        if not (sys.platform == "win32" if windows is None else windows):
            return None                                   # Linux/macOS hardware keycodes use different tables
        combo = keycode_combo(keycode, state)
        spec = self.get(combo) if combo else None
        return self.dispatch(spec, focus_class, modal_open) if spec else None

    def _on_keycode(self, event, context, windows: Optional[bool] = None) -> Optional[str]:
        keysym = getattr(event, "keysym", "") or ""
        if (len(keysym) == 1 and keysym.isascii() and keysym.isalpha()) or keysym.startswith("Greek_"):
            return None                                   # already handled by explicit keysym bindings (avoid double-fire)
        return self.dispatch_keycode(event.keycode, event.state, *context(), windows=windows)

    def bind(self, widget, context: Callable[[], tuple[Optional[str], bool]]) -> None:
        """Bind all registered shortcut sequences on `widget`; `context()` returns `(focus_class, modal_open)`."""
        for spec in self.entries:
            for seq in spec.sequences:
                widget.bind(seq, lambda e, s=spec: self.dispatch(s, *context()), add="+")
        if sys.platform == "win32":                       # specific keysym bindings win; generic <Control-Key> catches '??'
            widget.bind("<Control-Key>", lambda e: self._on_keycode(e, context), add="+")


def nav_combo(index: int) -> str:
    """1-based shortcut combo for a navigation tab ('Ctrl+1' .. 'Ctrl+7')."""
    return f"Ctrl+{index}"


def build_registry(actions, nav_items) -> ShortcutRegistry:
    """actions: object with show_view(key), toggle_sidebar(), shortcut_save(), shortcut_escape(),
    shortcut_focus_search(), shortcut_tree_action(name), shortcut_export(), shortcut_backup(),
    show_shortcut_help()."""
    r = ShortcutRegistry()
    for i, (key, label_key, _cls) in enumerate(nav_items[:7], start=1):
        first = i == 1
        r.add(nav_combo(i), "shortcuts.nav_tabs" if first else "shortcuts.nav_to",
              lambda k=key: actions.show_view(k),
              help_display=f"{nav_combo(1)} … {nav_combo(min(7, len(nav_items)))}" if first else "",
              label_params={} if first else {"tab": label_key})
    r.add("Ctrl+N", "shortcuts.quick_add", lambda: actions.shortcut_quick_add())
    r.add("Ctrl+B", "shortcuts.toggle_sidebar", lambda: actions.toggle_sidebar())
    r.add(("Ctrl+S", "Ctrl+Enter"), "shortcuts.save_form", lambda: actions.shortcut_save())
    r.add("Esc", "shortcuts.escape", lambda: actions.shortcut_escape(), modal_ok=True)
    r.add("Ctrl+F", "shortcuts.focus_search", lambda: actions.shortcut_focus_search())
    r.add("Enter", "shortcuts.edit_row",
          lambda: actions.shortcut_tree_action("edit"), scope="tree")
    r.add("Delete", "shortcuts.delete_row",
          lambda: actions.shortcut_tree_action("delete"), scope="tree")
    r.add("Ctrl+R", "shortcuts.repeat_row",
          lambda: actions.shortcut_tree_action("repeat"), scope="tree")
    r.add("Ctrl+E", "shortcuts.export_excel", lambda: actions.shortcut_export())
    r.add("Ctrl+Shift+B", "shortcuts.backups", lambda: actions.shortcut_backup())
    r.add(("F1", "Ctrl+/"), "shortcuts.help", lambda: actions.show_shortcut_help(), modal_ok=True)
    return r