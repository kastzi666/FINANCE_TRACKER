"""Multi-step CSV import controller: file inspection, row parsing, entity resolution, duplicate detection, and atomic commit."""
from __future__ import annotations

import sqlite3
from contextlib import closing

from controller.common import ChangeNotifier, Result, safe
from model.database import Database
from services.csv_importer import (
    NonPositiveImportAmountError,
    parse_import_amount,
    parse_import_date,
    read_csv,
)
from services.i18n import t


def _key(value) -> str:
    return str(value or "").strip().casefold()


def _optional_amount(text: str) -> int:
    """Empty or zero -> 0 cents; otherwise a normal positive import amount."""
    if not text:
        return 0
    try:
        return parse_import_amount(text)
    except NonPositiveImportAmountError:
        return 0


class ImportController:
    """CSV import pipeline: parse_rows -> find_unknowns -> build_plan -> apply_plan.

    Entity refs are ("id", <db id>) or ("new", <casefolded key>).
    Resolutions: {group: {key: "new" | <existing id> | None}} with groups
    wallet/source/category/subcategory. Wallets are never created (None = rows become errors).
    """

    def __init__(self, db: Database, notifier: ChangeNotifier):
        self.db = db
        self.notifier = notifier

    # ---------- helpers ----------
    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db.db_path)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys=ON")
        return conn

    @staticmethod
    def _catalog(conn) -> dict:
        wallets = [dict(r) for r in conn.execute(
            "SELECT id,name,can_receive_income,can_pay_expenses,role FROM wallets")]
        subs = [dict(r) for r in conn.execute(
            "SELECT id,category_id,name,fixed_price_cents,additional_wallet_id FROM subcategories")]
        return {
            "wallets": {_key(w["name"]): w for w in wallets},
            "wallets_by_id": {w["id"]: w for w in wallets},
            "sources": {_key(r["name"]): r["id"] for r in conn.execute("SELECT id,name FROM sources")},
            "categories": {_key(r["name"]): r["id"] for r in conn.execute("SELECT id,name FROM categories")},
            "subs": {_key(s["name"]): s for s in subs},
            "subs_by_id": {s["id"]: s for s in subs},
        }

    def entity_options(self) -> dict:
        """Existing entities per group as [(id, name)] for the mapping step."""
        with closing(self._connect()) as conn:
            q = lambda table: [(r["id"], r["name"]) for r in
                               conn.execute(f"SELECT id,name FROM {table} ORDER BY name")]
            return {"wallet": q("wallets"), "source": q("sources"),
                    "category": q("categories"), "subcategory": q("subcategories")}

    @staticmethod
    def _ref(existing: dict, resolutions: dict, key: str):
        if key in existing:
            return ("id", existing[key])
        choice = resolutions.get(key)
        if choice == "new":
            return ("new", key)
        return ("id", choice) if choice is not None else None

    # ---------- step 1: file ----------
    def inspect_file(self, path) -> dict:
        headers, rows = read_csv(path)
        return {"headers": headers, "rows": rows[:20], "all_rows": rows}

    # ---------- step 2: parse ----------
    def parse_rows(self, kind: str, rows: list[list[str]], indices: dict[str, int]) -> list[dict]:
        if kind not in ("income", "expense"):
            raise ValueError(t("csv.err_choose_kind"))
        parsed = []
        for n, raw in enumerate(rows):
            def cell(name):
                i = indices.get(name)
                return str(raw[i]).strip() if i is not None and i < len(raw) else ""

            item = {"index": n, "line": n + 2, "error": None,
                    "wallet_name": cell("wallet"), "comment": cell("comment") or None}
            try:
                item["date"] = parse_import_date(cell("date"))
                item["amount_c"] = parse_import_amount(cell("amount"))
                if not item["wallet_name"]:
                    raise ValueError(t("csv.err_empty_wallet"))
                if kind == "income":
                    item["source_name"] = cell("source")
                    if not item["source_name"]:
                        raise ValueError(t("csv.err_empty_source"))
                else:
                    item["category_name"] = cell("category")
                    item["subcategory_name"] = cell("subcategory")
                    if not item["category_name"] or not item["subcategory_name"]:
                        raise ValueError(t("csv.err_empty_cat_or_sub"))
                    text = cell("quantity")
                    try:
                        item["quantity"] = int(text) if text else 1
                    except ValueError:
                        raise ValueError(t("csv.err_invalid_qty")) from None
                    if item["quantity"] < 1:
                        raise ValueError(t("csv.err_invalid_qty"))
                    item["additional_c"] = _optional_amount(cell("additional_amount"))
            except ValueError as error:
                item["error"] = str(error)
            parsed.append(item)
        return parsed

    def find_unknowns(self, kind: str, parsed: list[dict]) -> dict[str, dict[str, str]]:
        """Unique unknown values per group: {group: {casefolded_key: first_seen_display_name}}."""
        with closing(self._connect()) as conn:
            cat = self._catalog(conn)
        checks = [("wallet", "wallet_name", "wallets")]
        if kind == "income":
            checks.append(("source", "source_name", "sources"))
        else:
            checks += [("category", "category_name", "categories"),
                       ("subcategory", "subcategory_name", "subs")]
        found = {"wallet": {}, "source": {}, "category": {}, "subcategory": {}}
        for item in parsed:
            if item["error"]:
                continue
            for group, field, store in checks:
                key = _key(item[field])
                if key not in cat[store]:
                    found[group].setdefault(key, item[field])
        return found

    # ---------- step 3: classify ----------
    @staticmethod
    def _existing_keys(conn, kind: str, parsed: list[dict]) -> set:
        dates = [p["date"] for p in parsed if p.get("date")]
        if not dates:
            return set()
        if kind == "income":
            sql = "SELECT date,amount,money_type,source_id FROM income WHERE date BETWEEN ? AND ?"
        else:
            sql = "SELECT date,amount,payment_method,subcategory_id FROM expenses WHERE date BETWEEN ? AND ?"
        return {(r[0], r[1], r[2], ("id", r[3])) for r in conn.execute(sql, (min(dates), max(dates)))}

    def build_plan(self, kind: str, parsed: list[dict], resolutions: dict) -> dict:
        with closing(self._connect()) as conn:
            cat = self._catalog(conn)
            known = self._existing_keys(conn, kind, parsed)
        res = {g: (resolutions.get(g) or {}) for g in ("wallet", "source", "category", "subcategory")}
        new = {"source": {}, "category": {}, "subcategory": {}}
        new_sub_category: dict = {}
        seen: set = set()
        rows = []
        for item in parsed:
            row = dict(item, status="valid", reason="")
            try:
                if item["error"]:
                    raise ValueError(item["error"])
                self._classify(kind, row, cat, res, new, new_sub_category)
                dup_key = (row["date"], row["amount_c"], row["wallet_id"], row["ref"])
                if dup_key in known:
                    row.update(status="duplicate", reason=t("csv.dup_in_db"))
                elif dup_key in seen:
                    row.update(status="duplicate", reason=t("csv.dup_in_file"))
                seen.add(dup_key)
            except ValueError as error:
                row.update(status="error", reason=str(error))
            rows.append(row)
        return {"kind": kind, "rows": rows, "new": new}

    def _classify(self, kind, row, cat, res, new, new_sub_category) -> None:
        wkey = _key(row["wallet_name"])
        wallet_id = cat["wallets"][wkey]["id"] if wkey in cat["wallets"] else res["wallet"].get(wkey)
        wallet = cat["wallets_by_id"].get(wallet_id)
        if wallet is None:
            raise ValueError(t("common.err_unknown_wallet"))
        if kind == "income":
            if not wallet["can_receive_income"] or wallet["role"] == "debt_source":
                raise ValueError(t("csv.err_wallet_no_income"))
            ref = self._ref(cat["sources"], res["source"], _key(row["source_name"]))
            if ref is None:
                raise ValueError(t("csv.err_unknown_source"))
            if ref[0] == "new":
                new["source"].setdefault(ref[1], row["source_name"])
            row["source_ref"] = ref
        else:
            if not wallet["can_pay_expenses"]:
                raise ValueError(t("csv.err_wallet_no_expense"))
            cref = self._ref(cat["categories"], res["category"], _key(row["category_name"]))
            if cref is None:
                raise ValueError(t("db.err_unknown_category"))
            skey = _key(row["subcategory_name"])
            sub = None
            if skey in cat["subs"]:
                sub = cat["subs"][skey]
                if ("id", sub["category_id"]) != cref:
                    raise ValueError(t("csv.err_sub_other_category"))
                ref = ("id", sub["id"])
            else:
                choice = res["subcategory"].get(skey)
                if choice == "new":
                    if new_sub_category.setdefault(skey, cref) != cref:
                        raise ValueError(t("csv.err_sub_used_in_other_cat"))
                    ref = ("new", skey)
                elif choice is not None:
                    sub = cat["subs_by_id"].get(choice)
                    if sub is None:
                        raise ValueError(t("expense.err_unknown_sub"))
                    ref, cref = ("id", sub["id"]), ("id", sub["category_id"])
                else:
                    raise ValueError(t("expense.err_unknown_sub"))
            if cref[0] == "new":
                new["category"].setdefault(cref[1], row["category_name"])
            if ref[0] == "new":
                new["subcategory"].setdefault(ref[1], row["subcategory_name"])
            fixed = sub["fixed_price_cents"] if sub else None
            allocation = sub["additional_wallet_id"] if sub else None
            qty = row["quantity"]
            row.update(category_ref=cref, sub_ref=ref, quantity=None, unit_price=None,
                       additional=0, additional_wallet_id=allocation)
            if fixed is not None:
                row.update(quantity=qty, unit_price=fixed, amount_c=fixed * qty,
                           additional=row["additional_c"] if allocation else 0)
        row["wallet_id"] = wallet_id
        row["ref"] = ref

    @staticmethod
    def summarize(rows: list[dict], include: set[int]) -> dict:
        counts = {"valid": 0, "duplicate": 0, "error": 0}
        for r in rows:
            counts[r["status"]] += 1
        counts["selected"] = sum(1 for r in rows if r["status"] != "error" and r["index"] in include)
        return counts

    # ---------- step 4: atomic apply ----------
    @staticmethod
    def _entity_id(ref, created: dict) -> int:
        return ref[1] if ref[0] == "id" else created[ref[1]]

    @staticmethod
    def _create_entities(conn, new: dict, rows: list[dict], created: dict) -> None:
        for row in rows:                                    # categories + sources first
            ref = row.get("category_ref")
            if ref and ref[0] == "new" and ref[1] not in created["category"]:
                created["category"][ref[1]] = conn.execute(
                    "INSERT INTO categories(name) VALUES (?)", (new["category"][ref[1]],)).lastrowid
            ref = row.get("source_ref")
            if ref and ref[0] == "new" and ref[1] not in created["source"]:
                created["source"][ref[1]] = conn.execute(
                    "INSERT INTO sources(name) VALUES (?)", (new["source"][ref[1]],)).lastrowid
        for row in rows:                                    # then free subcategories
            ref = row.get("sub_ref")
            if ref and ref[0] == "new" and ref[1] not in created["subcategory"]:
                category_id = ImportController._entity_id(row["category_ref"], created["category"])
                created["subcategory"][ref[1]] = conn.execute(
                    "INSERT INTO subcategories(category_id,name) VALUES (?,?)",
                    (category_id, new["subcategory"][ref[1]])).lastrowid

    def _insert_row(self, conn, kind: str, row: dict, created: dict) -> None:
        if kind == "income":
            conn.execute("INSERT INTO income(date,source_id,amount,money_type) VALUES (?,?,?,?)",
                         (row["date"], self._entity_id(row["source_ref"], created["source"]),
                          row["amount_c"], row["wallet_id"]))
        else:
            conn.execute(
                "INSERT INTO expenses(date,category_id,subcategory_id,payment_method,"
                "quantity,unit_price,amount,additional_amount,additional_wallet_id,comment) "
                "VALUES (?,?,?,?,?,?,?,?,?,?)",
                (row["date"], self._entity_id(row["category_ref"], created["category"]),
                 self._entity_id(row["sub_ref"], created["subcategory"]), row["wallet_id"],
                 row["quantity"], row["unit_price"], row["amount_c"],
                 row["additional"], row["additional_wallet_id"], row.get("comment")))

    @safe
    def apply_plan(self, plan: dict, include: set[int]) -> Result:
        kind = plan["kind"]
        if kind not in ("income", "expense"):
            raise ValueError(t("csv.err_choose_kind"))
        rows = [r for r in plan["rows"] if r["index"] in include and r["status"] != "error"]
        if not rows:
            raise ValueError(t("csv.err_no_rows_selected"))
        skipped = sum(1 for r in plan["rows"] if r["status"] == "duplicate" and r["index"] not in include)
        errors = sum(1 for r in plan["rows"] if r["status"] == "error")
        backup = self.db._backup_database("pre-import")
        created = {"source": {}, "category": {}, "subcategory": {}}
        conn = self._connect()
        try:
            conn.execute("BEGIN")
            self._create_entities(conn, plan["new"], rows, created)
            for row in rows:
                self._insert_row(conn, kind, row, created)
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()
        self.notifier.notify()
        message = t("csv.msg_done", imported=len(rows), skipped=skipped, errors=errors)
        return Result.success(message, {
            "imported": len(rows), "skipped_duplicates": skipped, "errors": errors,
            "created": {k: len(v) for k, v in created.items()}, "backup": str(backup)})