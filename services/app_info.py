"""Single source of truth for application identity and release version.

Kept strictly Tk-free so startup logging, diagnostics, About dialog, and
installer verification tests can import it without initializing a GUI toolkit.
"""
from __future__ import annotations

APP_NAME = "Finance Tracker"
__version__ = "1.1.0"
