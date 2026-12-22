"""High-performance transaction history table backed by a single native `ttk.Treeview`.

Using one `ttk.Treeview` instead of ~10 `CTk` widgets per row keeps scrolling smooth across thousands
of records. Selecting a row positions a floating `tk.Frame` overlay with inline edit (`✎`), delete (`✕`),
and optional repeat (`⧉`) icon buttons inside a reserved right-hand `_actions` column; `Enter`, `Delete`,
and `Ctrl+R` trigger the same callbacks from the keyboard.
"""
from __future__ import annotations

import tkinter as tk
from tkinter import font as tkfont, ttk
from typing import Callable, Optional, Sequence

import customtkinter as ctk

from services.i18n import t
from view import theme
from view.widgets.icon_button import IconButton
from view.widgets.utils import get_scaling

STYLE = "History.Treeview"                   # custom ttk style identifier
ACTION_W = 120                               # reserved action-column width for 3 buttons (+ safety padding)
TWO_ACTION_W = 88                            # reserved action-column width when repeat is disabled
BTN_SIZE = 28                                # square icon button size (fits inside 34px row height)
_style_state = {"mode": None}                # theme mode currently applied to the shared ttk style
_fonts: dict[str, tkfont.Font] = {}          # retained references so Python GC does not collect Tk fonts


def _ensure_style(widget) -> None:
    """Configure `History.Treeview` colors and DPI-scaled fonts whenever the active theme changes.

    Uses the `'clam'` ttk theme because Windows' native `'vista'` theme ignores custom Treeview
    background colors. CustomTkinter widgets do not use `ttk`, so switching the ttk theme is isolated.
    """
    if _fonts and _style_state["mode"] == theme.CURRENT_MODE:
        return
    _style_state["mode"] = theme.CURRENT_MODE
    s = get_scaling(widget)                  # ttk.Treeview ignores CTk scaling -> scale fonts/rowheight manually
    family = theme.font().cget("family")
    _fonts["body"] = tkfont.Font(family=family, size=-round(14 * s))     # negative size = pixels
    _fonts["head"] = tkfont.Font(family=family, size=-round(12 * s), weight="bold")

    style = ttk.Style(widget)
    style.theme_use("clam")
    # Body rows
    style.configure(STYLE, background=theme.CARD_ALT, fieldbackground=theme.CARD_ALT,
                    foreground=theme.TEXT, borderwidth=0, relief="flat",
                    rowheight=round(34 * s), font=_fonts["body"])
    style.map(STYLE, background=[("selected", theme.NAV_ACTIVE)],
              foreground=[("selected", theme.TEXT)])
    style.layout(STYLE, [("Treeview.treearea", {"sticky": "nswe"})])    # strip outer focus border
    # Column headings
    style.configure(f"{STYLE}.Heading", background=theme.CARD, foreground=theme.TEXT_MUTED,
                    font=_fonts["head"], relief="flat", borderwidth=0, padding=(8, 6))
    style.map(f"{STYLE}.Heading", background=[("active", theme.CARD)])


class HistoryTree(ctk.CTkFrame):
    """Themed `ttk.Treeview` wrapper with proportional column fitting and floating row-action buttons.

    `columns`: `[(key, heading, width, anchor, stretch[, minwidth]), ...]`.
    `on_edit`, `on_delete`, `on_repeat`: callbacks receiving the selected integer record ID.
    Columns with `stretch=True` share surplus/deficit width down to `minwidth`.
    """

    def __init__(self, master, columns: Sequence[tuple], on_edit: Callable[[int], None],
                 on_delete: Callable[[int], None],
                 on_repeat: Optional[Callable[[int], None]] = None,
                 on_sort: Optional[Callable[[str, str], None]] = None,
                 sortable_columns: Optional[Sequence[str]] = None):
        super().__init__(master, fg_color="transparent")
        _ensure_style(self)
        s = get_scaling(self)
        self._on_edit, self._on_delete = on_edit, on_delete
        self._on_repeat = on_repeat
        self._on_sort = on_sort
        self._place_pending = False                       # debounce flag for floating button placement
        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(0, weight=1)

        # Dedicated trailing column reserving space so floating action buttons never overlap data cells
        action_width = ACTION_W if on_repeat is not None else TWO_ACTION_W
        columns = [*columns, ("_actions", "", action_width, "w", False, action_width)]
        self._base_headings: dict[str, str] = {c[0]: c[1] for c in columns}
        if on_sort is None:
            self._sortable: set[str] = set()
        elif sortable_columns is None:
            self._sortable = {c[0] for c in columns if c[0] != "_actions"}
        else:
            self._sortable = {k for k in sortable_columns if k != "_actions"}
        self._sort_col: Optional[str] = None
        self._sort_dir: str = "desc"

        self.tree = ttk.Treeview(self, columns=[c[0] for c in columns], show="headings",
                                 selectmode="browse", style=STYLE)
        for key, heading, width, anchor, stretch, *rest in columns:
            minw = rest[0] if rest else 50                      # optional 6th tuple item
            if key in self._sortable:
                self.tree.heading(key, text=heading, anchor=anchor,
                                  command=lambda k=key: self._on_heading_click(k))
            else:
                self.tree.heading(key, text=heading, anchor=anchor)
            self.tree.column(key, width=round(width * s), minwidth=round(minw * s),
                             anchor=anchor, stretch=stretch)
        self._widths = {c[0]: round(c[2] * s) for c in columns}
        self._minwidths = {c[0]: round((c[5] if len(c) > 5 else 50) * s) for c in columns}
        self._anchors = {c[0]: c[3] for c in columns}
        self._stretch = {c[0]: c[4] for c in columns}
        self._visible_keys = [c[0] for c in columns]
        self._last_key = None
        self._comment_state = None
        self.tree.tag_configure("odd", background=theme.CARD, foreground=theme.TEXT)
        self.tree.tag_configure("even", background=theme.CARD_ALT, foreground=theme.TEXT)

        # CustomTkinter scrollbar wired to _on_yscroll so scrolling also repositions floating buttons
        self.scroll = ctk.CTkScrollbar(self, command=self.tree.yview)
        self.tree.configure(yscrollcommand=self._on_yscroll)
        self.tree.grid(row=0, column=0, sticky="nsew")
        self.scroll.grid(row=0, column=1, sticky="ns", padx=(4, 0))

        # Floating action overlay: uses plain tk.Frame (NOT CTkFrame) as a child of self.tree because
        # CTkFrame.place() would double-scale the physical pixel coordinates returned by Treeview.bbox().
        self._actions = tk.Frame(self.tree, bg=theme.NAV_ACTIVE, bd=0, highlightthickness=0)
        IconButton(self._actions, "✎", self._edit_selected, size=BTN_SIZE,
                   tooltip=t("tree.edit_tooltip")).pack(side="left", padx=(2, 3), pady=2)
        IconButton(self._actions, "✕", self._delete_selected, danger=True,
                   size=BTN_SIZE, tooltip=t("tree.delete_tooltip")).pack(side="left", padx=(0, 2), pady=2)
        if self._on_repeat is not None:
            IconButton(self._actions, "⧉", self._repeat_selected,
                       size=BTN_SIZE, tooltip=t("tree.repeat_tooltip")).pack(side="left", padx=(0, 2), pady=2)
        self._actions.update_idletasks()
        action_px = max(self._widths["_actions"], self._actions.winfo_reqwidth() + round(18 * s))
        self._widths["_actions"] = action_px
        self._minwidths["_actions"] = action_px
        self.tree.column("_actions", width=action_px, minwidth=action_px, stretch=False)

        # Empty-state placeholder centered over the Treeview when no rows match
        self._empty = ctk.CTkLabel(self, text="", font=theme.font(14), text_color=theme.TEXT_MUTED)

        self._bind_tree_events()

    def _bind_tree_events(self) -> None:
        """Bind row keyboard shortcuts and selection/resize listeners for floating button placement."""
        self.tree.bind("<Return>", lambda e: self._edit_selected())
        self.tree.bind("<Delete>", lambda e: self._delete_selected())
        if self._on_repeat is not None:
            self.tree.bind("<Control-r>", lambda e: self._repeat_selected())
        self.tree.bind("<Button-3>", self._on_right_click)
        self.tree.bind("<<TreeviewSelect>>", lambda e: self._schedule_place())
        self.tree.bind("<Configure>", self._on_tree_configure)

    # ---------- Public API ----------
    def set_rows(self, rows: Sequence[tuple[int, Sequence[str]]], empty_text: str = "") -> None:
        """Populate `rows` (`[(record_id, (cell_values...)), ...]`), using `str(record_id)` as item `iid`."""
        self.tree.delete(*self.tree.get_children())
        for n, (rid, values) in enumerate(rows):
            self.tree.insert("", "end", iid=str(rid), values=tuple(values),
                             tags=("odd",) if n % 2 else ("even",))
        if rows:
            self._empty.place_forget()
        else:
            self._empty.configure(text=empty_text)
            self._empty.place(relx=0.5, rely=0.35, anchor="center")
        self._schedule_place()                           # clear/reposition overlay if selection changed

    def highlight(self, rid: Optional[int]) -> None:
        """Select and scroll `rid` into view if present on the current page."""
        iid = str(rid) if rid is not None else None
        if iid and self.tree.exists(iid):
            self.tree.selection_set(iid)
            self.tree.see(iid)
        else:
            self.tree.selection_remove(*self.tree.selection())
        self._schedule_place()

    def set_comment_visible(self, visible: bool) -> None:
        """Show or hide the optional `comment` column while keeping remaining columns stretched cleanly."""
        if "comment" not in self.tree["columns"] or self._comment_state == visible:
            return
        self._comment_state = visible
        keys = [k for k in self.tree["columns"] if visible or k != "comment"]
        self.tree.configure(displaycolumns=tuple(keys))
        data_keys = [k for k in keys if k != "_actions"]
        has_stretch = any(self._stretch[k] for k in data_keys)
        # If hiding 'comment' leaves no stretchable column, promote the last left-aligned data column
        if not visible and data_keys and not has_stretch:
            left_keys = [k for k in data_keys if self._anchors.get(k) != "e"]
            self._last_key = left_keys[-1] if left_keys else data_keys[-1]
        else:
            self._last_key = None
        self._visible_keys = keys
        for key in keys:
            self.tree.column(
                key,
                width=self._widths[key],
                stretch=(False if key == "_actions"
                         else (self._stretch[key] or key == self._last_key)),
            )
        self.after_idle(self._fit_columns)

    def _on_tree_configure(self, _event=None) -> None:
        self._fit_columns()
        self._schedule_place()

    def _fit_columns(self) -> None:
        """Distribute available Treeview width across stretchable data columns so `_actions` is never
        pushed past the right edge (preventing floating buttons from overlapping the Amount column)."""
        try:
            if not self.winfo_exists() or not self.tree.winfo_exists():
                return
            tree_w = self.tree.winfo_width()
        except tk.TclError:
            return
        if tree_w <= 1:
            return
        action_w = self._widths["_actions"]
        self.tree.column("_actions", width=action_w, minwidth=action_w, stretch=False)
        data_keys = [k for k in self._visible_keys if k != "_actions"]
        if not data_keys:
            return
        stretch_keys = [k for k in data_keys if self._stretch[k] or k == self._last_key]
        if not stretch_keys:
            left_keys = [k for k in data_keys if self._anchors.get(k) != "e"]
            stretch_keys = [left_keys[-1] if left_keys else data_keys[-1]]

        fixed_keys = [k for k in data_keys if k not in stretch_keys]
        fixed_total = action_w + sum(self._widths[k] for k in fixed_keys)
        for k in fixed_keys:
            self.tree.column(k, width=self._widths[k])

        avail = tree_w - fixed_total
        base_sum = sum(self._widths[k] for k in stretch_keys) or 1
        allocated = 0
        for idx, k in enumerate(stretch_keys):
            min_w = self._minwidths[k]
            if idx == len(stretch_keys) - 1:
                w = max(min_w, avail - allocated)
            else:
                w = max(min_w, round(avail * self._widths[k] / base_sum))
                allocated += w
            self.tree.column(k, width=w)
            
    def set_sort(self, column: Optional[str], direction: str = "desc") -> None:
        """Update heading sort indicators (`▲` asc / `▼` desc) without triggering `on_sort`."""
        self._sort_col = column if column in self._sortable else None
        self._sort_dir = "asc" if str(direction).lower() == "asc" else "desc"
        arrow = " ▲" if self._sort_dir == "asc" else " ▼"
        for key, base_text in self._base_headings.items():
            if key == "_actions":
                continue
            label = f"{base_text}{arrow}" if key == self._sort_col else base_text
            self.tree.heading(key, text=label)

    def _on_heading_click(self, key: str) -> None:
        """Toggle sort direction for `key` (or activate it) and notify the owning view."""
        if key not in self._sortable or self._on_sort is None:
            return
        if self._sort_col == key:
            new_dir = "asc" if self._sort_dir == "desc" else "desc"
        else:
            new_dir = "desc" if key == "date" else "asc"
        self.set_sort(key, new_dir)
        self._on_sort(key, new_dir)

    def scroll_top(self) -> None:
        self.tree.yview_moveto(0)

    def selected_id(self) -> Optional[int]:
        sel = self.tree.selection()
        return int(sel[0]) if sel else None

    # ---------- Floating action overlay (✎ / ✕ / ⧉) ----------
    def _on_yscroll(self, first, last) -> None:
        """Treeview scroll callback: update scrollbar thumb and reposition floating row buttons."""
        self.scroll.set(first, last)
        self._schedule_place()

    def _schedule_place(self) -> None:
        """Debounce floating button placement until `after_idle` when `Treeview.bbox()` is valid."""
        if not self._place_pending:
            self._place_pending = True
            self.after_idle(self._place_actions)

    def _place_actions(self) -> None:
        """Position the floating action frame inside the `_actions` cell of the selected row."""
        self._place_pending = False
        try:
            if not self.winfo_exists() or not self.tree.winfo_exists():
                return
            rid = self.selected_id()
            box = self.tree.bbox(str(rid), "_actions") if rid is not None else ""
            if not box:
                box = self.tree.bbox(str(rid)) if rid is not None else ""
        except tk.TclError:
            return
        if not box:                                      # no selection or selected row scrolled out of view
            self._actions.place_forget()
            return
        bx, y, bw, h = box
        if bw > 0 and bx >= 0 and len(box) == 4 and self.tree.bbox(str(rid), "_actions"):
            self._actions.update_idletasks()
            aw = self._actions.winfo_reqwidth()
            x = max(bx + 4, bx + bw - aw - 6)
            self._actions.place(x=x, y=y + h // 2, anchor="w")
        else:
            self._actions.place(relx=1.0, x=-6, y=y + h // 2, anchor="e")
        self._actions.lift()

    def trigger(self, action: str) -> None:
        """Dispatch `'edit'`, `'delete'`, or `'repeat'` from the global shortcut registry (no-op if unknown)."""
        {"edit": self._edit_selected, "delete": self._delete_selected,
         "repeat": self._repeat_selected}.get(action, lambda: None)()

    # ---------- Row action handlers (buttons & keyboard) ----------
    def _build_context_menu(self) -> tk.Menu:
        """Create a freshly themed `tk.Menu` for the selected row so theme switches apply immediately."""
        menu = tk.Menu(
            self.tree, tearoff=0,
            bg=theme.CARD, fg=theme.TEXT,
            activebackground=theme.NAV_ACTIVE, activeforeground=theme.TEXT,
            bd=0, relief="flat",
        )
        menu.add_command(label=t("common.edit"), accelerator="Enter", command=self._edit_selected)
        if self._on_repeat is not None:
            menu.add_command(label=t("tree.menu_duplicate"), accelerator="Ctrl+R",
                             command=self._repeat_selected)
        menu.add_separator()
        menu.add_command(label=t("common.delete"), accelerator="Delete",
                         command=self._delete_selected)
        return menu

    def _on_right_click(self, event) -> None:
        """Select the row under the cursor and pop up the row-actions context menu."""
        iid = self.tree.identify_row(event.y)
        if not iid:
            return
        self.tree.selection_set(iid)
        self.tree.focus(iid)
        self._schedule_place()
        menu = self._build_context_menu()
        self._context_menu = menu
        try:
            menu.tk_popup(event.x_root, event.y_root)
        finally:
            menu.grab_release()

    def _edit_selected(self) -> None:
        rid = self.selected_id()
        if rid is not None:
            self._on_edit(rid)

    def _delete_selected(self) -> None:
        rid = self.selected_id()
        if rid is not None:
            self._on_delete(rid)

    def _repeat_selected(self) -> None:
        rid = self.selected_id()
        if rid is not None and self._on_repeat is not None:
            self._on_repeat(rid)
