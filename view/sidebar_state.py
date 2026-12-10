"""Tk-free logic for the collapsible sidebar (explicit toggle + persistence, no hover overlay)."""
from __future__ import annotations

from typing import Callable


class SidebarState:
    def __init__(self, *, collapsed: bool, save: Callable[[bool], None],
                 on_change: Callable[[], None]):
        self.collapsed = bool(collapsed)
        self._save = save
        self._on_change = on_change

    def toggle(self) -> None:
        self.set_collapsed(not self.collapsed)

    def set_collapsed(self, collapsed: bool) -> None:
        collapsed = bool(collapsed)
        if collapsed == self.collapsed:
            return
        self.collapsed = collapsed
        self._save(collapsed)
        self._on_change()
