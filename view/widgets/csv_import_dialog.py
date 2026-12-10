"""Multi-step CSV import wizard dialog: file selection & column mapping, unknown entity mapping, and row preview."""
import csv
import math

import customtkinter as ctk

from services.i18n import t
from services.locale.dialogs import CSV_HEADER_ALIASES
from view import theme
from view.widgets.popups import _Dialog, show_message
from view.widgets.utils import btn_width, menu_width

PAGE_SIZE = 50
GROUP_TITLE_KEYS = {
    "wallet": "csv_dlg.group_wallet",
    "source": "csv_dlg.group_source",
    "category": "csv_dlg.group_category",
    "subcategory": "csv_dlg.group_subcategory",
}
STATUS_STYLE = {"valid": ("✓", "SUCCESS"), "duplicate": ("⚠", "WARNING"), "error": ("✕", "DANGER")}


def _euro(cents: int | None) -> str:
    return "—" if cents is None else f"{cents / 100:,.2f} €".replace(",", "X").replace(".", ",").replace("X", ".")


class CsvImportDialog(_Dialog):
    """Modal wizard guiding the user through CSV column mapping, entity resolution, duplicate review, and import."""

    def __init__(self, parent, app):
        super().__init__(parent, t("csv_dlg.title"))
        self.app = app
        self._headers: list[str] = []
        self._rows: list[list[str]] = []
        self._mapping: dict[str, ctk.CTkOptionMenu] = {}
        self._kind = "income"
        self._kind_income_lbl = t("nav.income")
        self._kind_expenses_lbl = t("nav.expenses")
        self._parsed: list[dict] = []
        self._unknowns: dict[str, dict[str, str]] = {}
        self._entity_menus: dict = {}
        self._resolutions: dict = {}
        self._plan: dict | None = None
        self._include: dict[int, bool] = {}
        self._page = 0
        self._page_vars: list = []
        self._steps: dict[str, ctk.CTkFrame] = {}
        self._body = ctk.CTkFrame(self, fg_color="transparent")
        self._body.pack(fill="both", expand=True, padx=22, pady=18)
        self._build_file_step()
        self._show("file")

    def _show(self, name: str) -> None:
        for frame in self._steps.values():
            frame.pack_forget()
        self._steps[name].pack(fill="both", expand=True)

    def _fresh_step(self, name: str) -> ctk.CTkFrame:
        old = self._steps.pop(name, None)
        if old is not None:
            old.destroy()
        frame = ctk.CTkFrame(self._body, fg_color="transparent")
        self._steps[name] = frame
        return frame

    def _action_bar(self, frame, back=None, primary=None) -> ctk.CTkButton | None:
        bar = ctk.CTkFrame(frame, fg_color="transparent")
        bar.pack(fill="x", pady=(10, 0))
        cancel_txt = t("common.cancel")
        ctk.CTkButton(bar, text=cancel_txt, width=btn_width(cancel_txt, min_w=110),
                      fg_color=theme.CARD_ALT, hover_color=theme.HOVER,
                      text_color=theme.TEXT, command=self._cancel).pack(side="right", padx=(8, 0))
        button = None
        if primary:
            button = ctk.CTkButton(bar, text=primary[0],
                                   width=btn_width(primary[0], min_w=110), command=primary[1])
            button.pack(side="right")
        if back:
            back_txt = t("csv_dlg.back")
            ctk.CTkButton(bar, text=back_txt, width=btn_width(back_txt, min_w=100),
                          fg_color=theme.CARD_ALT, hover_color=theme.HOVER,
                          text_color=theme.TEXT, command=back).pack(side="left")
        return button

    # ---------- step 1: file + column mapping ----------
    def _build_file_step(self) -> None:
        frame = self._fresh_step("file")
        self._mapping_frame = frame
        frame.grid_columnconfigure(1, weight=1)
        ctk.CTkLabel(frame, text=t("csv_dlg.file_label"), text_color=theme.TEXT_MUTED).grid(
            row=0, column=0, sticky="w", padx=6, pady=5)
        self.file_label = ctk.CTkLabel(frame, text=t("csv_dlg.no_file"), anchor="w",
                                       text_color=theme.TEXT)
        self.file_label.grid(row=0, column=1, sticky="ew", padx=6, pady=5)
        choose_txt = t("csv_dlg.choose_file_btn")
        ctk.CTkButton(frame, text=choose_txt, width=btn_width(choose_txt, min_w=140),
                      command=self._choose_file).grid(row=0, column=2, padx=6, pady=5)
        ctk.CTkLabel(frame, text=t("csv_dlg.import_kind_label"), text_color=theme.TEXT_MUTED).grid(
            row=1, column=0, sticky="w", padx=6, pady=5)
        kind_values = [self._kind_income_lbl, self._kind_expenses_lbl]
        self.kind_box = ctk.CTkOptionMenu(
            frame, values=kind_values, width=menu_width(kind_values, min_w=160),
            command=lambda _: self._build_mapping())
        self.kind_box.grid(row=1, column=1, sticky="w", padx=6, pady=5)
        self.preview = ctk.CTkTextbox(frame, width=660, height=110, wrap="none",
                                      fg_color=theme.CARD_ALT, text_color=theme.TEXT)
        self.preview.grid(row=2, column=0, columnspan=3, sticky="ew", padx=6, pady=8)
        self.fields_frame = ctk.CTkFrame(frame, fg_color=theme.CARD_ALT, corner_radius=8)
        self.fields_frame.grid(row=3, column=0, columnspan=3, sticky="ew", padx=6, pady=6)
        self.fields_frame.grid_columnconfigure(1, weight=1)
        self.status = ctk.CTkLabel(frame, text="", anchor="w", text_color=theme.TEXT_MUTED)
        self.status.grid(row=4, column=0, columnspan=3, sticky="w", padx=6, pady=5)
        bar = ctk.CTkFrame(frame, fg_color="transparent")
        bar.grid(row=5, column=0, columnspan=3, sticky="e", padx=6, pady=(8, 0))
        cancel_txt = t("common.cancel")
        cont_txt = t("common.continue")
        ctk.CTkButton(bar, text=cancel_txt, width=btn_width(cancel_txt, min_w=110),
                      fg_color=theme.CARD_ALT, hover_color=theme.HOVER,
                      text_color=theme.TEXT, command=self._cancel).pack(side="right", padx=(8, 0))
        self.import_button = ctk.CTkButton(bar, text=cont_txt,
                                           width=btn_width(cont_txt, min_w=110),
                                           command=self._continue, state="disabled")
        self.import_button.pack(side="right")

    def _choose_file(self) -> None:
        from tkinter import filedialog

        path = filedialog.askopenfilename(
            parent=self, title=t("csv_dlg.choose_file_title"),
            filetypes=[
                (t("csv_dlg.filetype_csv"), "*.csv"),
                (t("csv_dlg.filetype_all"), "*.*"),
            ])
        if not path:
            return
        try:
            result = self.app.importer.inspect_file(path)
        except (OSError, UnicodeError, csv.Error, ValueError) as error:
            show_message(self, str(error), t("csv_dlg.read_err_title"), "error")
            return
        self._headers = result["headers"]
        self._rows = result["all_rows"]
        self.file_label.configure(text=path.replace("\\", "/").rsplit("/", 1)[-1])
        self.preview.delete("1.0", "end")
        self.preview.insert("1.0", "\t".join(self._headers) + "\n")
        for row in result["rows"]:
            self.preview.insert("end", "\t".join(str(value) for value in row) + "\n")
        self._build_mapping()

    @staticmethod
    def _header_guess(headers: list[str], key: str) -> str:
        for header in headers:
            normalized = header.strip().casefold()
            if any(alias.casefold() in normalized for alias in CSV_HEADER_ALIASES[key]):
                return header
        return "—"

    def _build_mapping(self) -> None:
        for child in self.fields_frame.winfo_children():
            child.destroy()
        self._mapping.clear()
        self.import_button.configure(state="disabled" if not self._rows else "normal")
        if not self._headers:
            self.status.configure(text=t("csv_dlg.select_file_hint"))
            return
        keys = [
            ("date", t("common.date")),
            ("amount", t("common.amount")),
            ("wallet", t("common.wallet")),
        ]
        if self.kind_box.get() == self._kind_income_lbl:
            keys.append(("source", t("csv_dlg.field_source")))
        else:
            keys.extend((
                ("category", t("common.category")),
                ("subcategory", t("common.subcategory")),
                ("quantity", t("common.quantity")),
                ("additional_amount", t("common.additional_amount")),
            ))
        keys.append(("comment", t("csv_dlg.field_comment_opt")))
        values = ["—", *self._headers]
        mw = menu_width(values, min_w=280)
        for row, (key, label) in enumerate(keys):
            ctk.CTkLabel(self.fields_frame, text=label, anchor="w",
                         text_color=theme.TEXT_MUTED).grid(row=row, column=0, sticky="w", padx=10, pady=4)
            menu = ctk.CTkOptionMenu(self.fields_frame, values=values, width=mw)
            menu.set(self._header_guess(self._headers, key))
            menu.grid(row=row, column=1, sticky="w", padx=10, pady=4)
            self._mapping[key] = menu
        self.status.configure(text=t("csv_dlg.rows_status", count=len(self._rows)))

    def _column_indices(self) -> dict[str, int]:
        indices = {key: self._headers.index(menu.get())
                   for key, menu in self._mapping.items() if menu.get() in self._headers}
        required = {"date", "amount", "wallet"}
        if self.kind_box.get() == self._kind_income_lbl:
            required.add("source")
        else:
            required.update(("category", "subcategory"))
        if not required.issubset(indices):
            raise ValueError(t("csv_dlg.err_map_required"))
        return indices

    def _continue(self) -> None:
        try:
            indices = self._column_indices()
        except ValueError as error:
            show_message(self, str(error), t("csv_dlg.incomplete_mapping_title"), "warning")
            return
        self._kind = "income" if self.kind_box.get() == self._kind_income_lbl else "expense"
        self._parsed = self.app.importer.parse_rows(self._kind, self._rows, indices)
        self._unknowns = self.app.importer.find_unknowns(self._kind, self._parsed)
        if any(self._unknowns.values()):
            self._build_entity_step()
        else:
            self._resolutions = {}
            self._build_preview()

    # ---------- step 2: one mapping per unique unknown value ----------
    def _build_entity_step(self) -> None:
        frame = self._fresh_step("entities")
        ctk.CTkLabel(frame, text=t("csv_dlg.unknown_entities_title"),
                     font=theme.font(15, "bold"), text_color=theme.TEXT).pack(anchor="w", pady=(0, 6))
        scroll = ctk.CTkScrollableFrame(frame, width=720, height=380, fg_color=theme.CARD_ALT)
        scroll.pack(fill="both", expand=True)
        scroll.grid_columnconfigure(0, weight=1)
        options = self.app.importer.entity_options()
        self._entity_menus.clear()
        row = 0
        skip_lbl = t("csv_dlg.skip_rows")
        create_lbl = t("csv_dlg.create_new")
        for group in ("wallet", "source", "category", "subcategory"):
            values = self._unknowns.get(group) or {}
            if not values:
                continue
            ctk.CTkLabel(scroll, text=t(GROUP_TITLE_KEYS[group]), font=theme.font(14, "bold"),
                         text_color=theme.ACCENT_SOFT).grid(
                             row=row, column=0, columnspan=2, sticky="w", padx=8, pady=(10, 4))
            row += 1
            existing = {name: id_ for id_, name in options[group]}
            first = skip_lbl if group == "wallet" else create_lbl
            menu_vals = [first, *existing]
            mw = menu_width(menu_vals, min_w=280)
            for key, name in values.items():
                ctk.CTkLabel(scroll, text=name, anchor="w", text_color=theme.TEXT).grid(
                    row=row, column=0, sticky="w", padx=10, pady=3)
                menu = ctk.CTkOptionMenu(scroll, values=menu_vals, width=mw)
                menu.set(first)
                menu.grid(row=row, column=1, sticky="e", padx=10, pady=3)
                self._entity_menus[(group, key)] = (menu, existing, first)
                row += 1
        self._action_bar(frame, back=lambda: self._show("file"),
                         primary=(t("common.continue"), self._resolve_entities))
        self._show("entities")

    def _resolve_entities(self) -> None:
        self._resolutions = {group: {} for group in GROUP_TITLE_KEYS}
        for (group, key), (menu, existing, first) in self._entity_menus.items():
            value = menu.get()
            if value == first:
                self._resolutions[group][key] = None if group == "wallet" else "new"
            else:
                self._resolutions[group][key] = existing[value]
        self._build_preview()

    # ---------- step 3: preview with per-row status ----------
    def _build_preview(self) -> None:
        self._plan = self.app.importer.build_plan(self._kind, self._parsed, self._resolutions)
        self._include = {r["index"]: r["status"] == "valid" for r in self._plan["rows"]}
        self._page = 0
        frame = self._fresh_step("preview")
        self.summary = ctk.CTkLabel(frame, text="", anchor="w", text_color=theme.TEXT)
        self.summary.pack(fill="x", pady=(0, 6))
        self.list_frame = ctk.CTkScrollableFrame(frame, width=820, height=360, fg_color=theme.CARD_ALT)
        self.list_frame.pack(fill="both", expand=True)
        self.list_frame.grid_columnconfigure(3, weight=1)
        pager = ctk.CTkFrame(frame, fg_color="transparent")
        pager.pack(fill="x", pady=(6, 0))
        ctk.CTkButton(pager, text="‹", width=32, command=lambda: self._change_page(-1)).pack(side="left")
        self.page_label = ctk.CTkLabel(pager, text="", text_color=theme.TEXT_MUTED)
        self.page_label.pack(side="left", padx=10)
        ctk.CTkButton(pager, text="›", width=32, command=lambda: self._change_page(1)).pack(side="left")
        back = (lambda: self._show("entities")) if any(self._unknowns.values()) else (lambda: self._show("file"))
        self.final_button = self._action_bar(frame, back=back,
                                             primary=(t("csv_dlg.import_btn"), self._import_rows))
        self._render_page()
        self._refresh_summary()
        self._show("preview")

    @staticmethod
    def _row_text(row: dict) -> str:
        date = row.get("date")
        date_text = f"{date[8:10]}/{date[5:7]}/{date[:4]}" if date else "—"
        name = row.get("source_name") or row.get("subcategory_name") or ""
        return f"{date_text} · {_euro(row.get('amount_c'))} · {row.get('wallet_name', '')} · {name}"

    def _render_page(self) -> None:
        for child in self.list_frame.winfo_children():
            child.destroy()
        self._page_vars = []
        rows = self._plan["rows"]
        pages = max(1, math.ceil(len(rows) / PAGE_SIZE))
        self._page = min(max(self._page, 0), pages - 1)
        self.page_label.configure(
            text=t("csv_dlg.page_summary", page=self._page + 1, pages=pages, rows=len(rows))
        )
        for i, row in enumerate(rows[self._page * PAGE_SIZE:(self._page + 1) * PAGE_SIZE]):
            icon, token = STATUS_STYLE[row["status"]]
            color = getattr(theme, token)
            var = ctk.BooleanVar(value=self._include[row["index"]])
            self._page_vars.append(var)
            box = ctk.CTkCheckBox(self.list_frame, text="", width=26, variable=var,
                                  command=lambda idx=row["index"], v=var: self._toggle(idx, v))
            if row["status"] == "error":
                box.configure(state="disabled")
            box.grid(row=i, column=0, padx=(6, 4), pady=2)
            ctk.CTkLabel(self.list_frame, text=icon, width=20, text_color=color,
                         font=theme.font(14, "bold")).grid(row=i, column=1, padx=(4, 2))
            ctk.CTkLabel(self.list_frame, text=f"#{row['line']}", width=44, anchor="w",
                         text_color=theme.TEXT_MUTED).grid(row=i, column=2, padx=2)
            ctk.CTkLabel(self.list_frame, text=self._row_text(row), anchor="w",
                         text_color=theme.TEXT).grid(row=i, column=3, sticky="w", padx=6)
            ctk.CTkLabel(self.list_frame, text=row["reason"], anchor="w",
                         text_color=color).grid(row=i, column=4, sticky="w", padx=6)

    def _change_page(self, delta: int) -> None:
        self._page += delta
        self._render_page()

    def _toggle(self, index: int, var) -> None:
        self._include[index] = bool(var.get())
        self._refresh_summary()

    def _refresh_summary(self) -> None:
        selected_ids = {i for i, on in self._include.items() if on}
        counts = self.app.importer.summarize(self._plan["rows"], selected_ids)
        self.summary.configure(
            text=t(
                "csv_dlg.counts_summary",
                valid=counts["valid"],
                duplicate=counts["duplicate"],
                error=counts["error"],
                selected=counts["selected"],
            )
        )
        self.final_button.configure(state="normal" if counts["selected"] else "disabled")

    # ---------- step 4: apply ----------
    def _import_rows(self) -> None:
        include = {i for i, on in self._include.items() if on}
        result = self.app.importer.apply_plan(self._plan, include)
        if not result.ok:
            show_message(self, result.message, t("csv_dlg.failed_title"), "error")
            return
        data = result.data
        text = t(
            "csv_dlg.done_body",
            imported=data["imported"],
            skipped=data["skipped_duplicates"],
            errors=data["errors"],
        )
        parent = self._top
        self.destroy()
        show_message(parent, text, t("csv_dlg.done_title"), "info")