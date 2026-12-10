"""Base frame for top-level navigation views: page heading, content body, and lazy invalidation."""
from __future__ import annotations

import customtkinter as ctk

from services.i18n import t
from view import theme


class BaseView(ctk.CTkFrame):
    """Abstract tab view implementing lazy refresh (`_stale` flag cleared only when activated)."""

    title = ""                                # static fallback heading (prefer localized title_key)
    title_key = ""

    def __init__(self, master, app):
        super().__init__(master, fg_color="transparent")
        self.app = app                        # AppController composition root
        self._stale = True                    # True = reload controller data on next activate()
        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(1, weight=1)

        # Page heading (row 0)
        heading = t(self.title_key) if self.title_key else self.title
        ctk.CTkLabel(self, text=heading, anchor="w", font=theme.font(26, "bold"),
                     text_color=theme.TEXT).grid(row=0, column=0, sticky="ew", padx=32, pady=(20, 8))
        # Main content container populated by subclasses (row 1)
        self.body = ctk.CTkFrame(self, fg_color="transparent")
        self.body.grid(row=1, column=0, sticky="nsew", padx=32, pady=(0, 16))
        self.build()

    # --- Subclass lifecycle hooks ---
    def build(self) -> None:
        """Construct child widgets once during view initialization."""

    def refresh(self) -> None:
        """Reload data from the controller into existing widgets."""

    # --- Lazy refresh state machine ---
    def invalidate(self) -> None:
        """Mark view data stale so the next `activate()` triggers `refresh_now()`."""
        self._stale = True

    def refresh_now(self) -> None:
        self.refresh()
        self._stale = False

    def activate(self) -> None:
        """Called every time this view becomes the active tab."""
        if self._stale:
            self.refresh_now()
