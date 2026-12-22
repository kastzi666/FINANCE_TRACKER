"""Developer utility: generate all 6 documentation PNG screenshots from a synthetic demo database.

Safety guarantees:
- Never touches `%APPDATA%\\FinanceTracker\\` or runs `main.py`.
- Uses `tempfile.TemporaryDirectory()` for both the seeded demo database and the fresh
  onboarding database, cleaning everything up automatically on exit.
- Captures exact window bounds on Windows via `DwmGetWindowAttribute`
  (`DWMWA_EXTENDED_FRAME_BOUNDS`) with `PIL.ImageGrab.grab`, falling back to Tk
  `winfo_rootx/y/width/height`.

Usage:
    .\\.venv\\Scripts\\python.exe dev_tools\\capture_screenshots.py
"""
from __future__ import annotations

import ctypes
import sys
import tempfile
import time
from ctypes import wintypes
from datetime import date, timedelta
from pathlib import Path
from typing import Optional

# Ensure project root is importable when invoked as `python dev_tools/capture_screenshots.py`
PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from PIL import Image, ImageGrab

from controller.app_controller import AppController
from model import constants as C
from services import currency, i18n
from view import theme
from view.main_window import MainWindow
from view.widgets.onboarding_wizard import OnboardingWizard
from view.widgets.utils import find_open_dialog, get_scaling

OUTPUT_DIR = PROJECT_ROOT / "docs" / "screenshots"
WIN_W, WIN_H = 1280, 800
DWMWA_EXTENDED_FRAME_BOUNDS = 9


# ---------------------------------------------------------------------------
#  Windows DPI & crisp window capture helpers
# ---------------------------------------------------------------------------
def _enable_dpi_awareness() -> None:
    """Enable per-monitor DPI awareness on Windows so DWM bounds match ImageGrab coordinates."""
    if sys.platform != "win32":
        return
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(2)  # PROCESS_PER_MONITOR_DPI_AWARE
    except Exception:
        try:
            ctypes.windll.user32.SetProcessDPIAware()
        except Exception:
            pass


def _window_bbox(win) -> tuple[int, int, int, int]:
    """Return physical screen bounding box `(left, top, right, bottom)` for `win`.

    Prefers `DwmGetWindowAttribute(DWMWA_EXTENDED_FRAME_BOUNDS)` on Windows to exclude
    invisible DWM shadow margins and avoid DPI clipping; falls back to Tk geometry.
    """
    if sys.platform == "win32":
        try:
            hwnd = int(win.winfo_id())
            top_hwnd = ctypes.windll.user32.GetParent(hwnd) or hwnd
            rect = wintypes.RECT()
            hr = ctypes.windll.dwmapi.DwmGetWindowAttribute(
                wintypes.HWND(top_hwnd),
                wintypes.DWORD(DWMWA_EXTENDED_FRAME_BOUNDS),
                ctypes.byref(rect),
                ctypes.sizeof(rect),
            )
            if hr == 0 and rect.right > rect.left and rect.bottom > rect.top:
                return (int(rect.left), int(rect.top), int(rect.right), int(rect.bottom))
        except Exception:
            pass

    x = int(win.winfo_rootx())
    y = int(win.winfo_rooty())
    w = int(win.winfo_width())
    h = int(win.winfo_height())
    return (x, y, x + w, y + h)


def _position_window(win, width: int = WIN_W, height: int = WIN_H) -> None:
    """Resize `win` to `width x height` and center it cleanly within screen bounds."""
    scale = get_scaling(win)
    screen_w = win.winfo_screenwidth()
    screen_h = win.winfo_screenheight()
    phys_w = int(width * scale)
    phys_h = int(height * scale)
    x = max(16, (screen_w - phys_w) // 2)
    y = max(16, (screen_h - phys_h) // 2 - 16)
    win.geometry(f"{width}x{height}+{x}+{y}")


def _settle(win, seconds: float = 0.45) -> None:
    """Pump Tk events and wait briefly so CustomTkinter + Matplotlib canvases finish painting."""
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        win.update_idletasks()
        win.update()
        time.sleep(0.03)
    win.update_idletasks()
    win.update()


def _capture_window(win, out_path: Path, *, modal=None, settle_s: float = 0.5) -> tuple[int, int]:
    """Bring `win` (and optional `modal`) to the front, settle rendering, and save PNG."""
    win.lift()
    win.attributes("-topmost", True)
    win.focus_force()
    if modal is not None and modal.winfo_exists():
        modal.lift()
        modal.attributes("-topmost", True)
        modal.focus_force()

    _settle(win, seconds=settle_s)
    bbox = _window_bbox(win)
    img = ImageGrab.grab(bbox=bbox, all_screens=True)

    if modal is not None and modal.winfo_exists():
        modal.attributes("-topmost", False)
    win.attributes("-topmost", False)

    out_path.parent.mkdir(parents=True, exist_ok=True)
    img.save(out_path, format="PNG")
    return img.size


# ---------------------------------------------------------------------------
#  Synthetic English demo data seeding
# ---------------------------------------------------------------------------
def _shift_month(ref: date, months_back: int) -> tuple[int, int]:
    """Return `(year, month)` shifted `months_back` calendar months earlier than `ref`."""
    total = (ref.year * 12 + (ref.month - 1)) - months_back
    return total // 12, (total % 12) + 1


def _safe_date(year: int, month: int, day: int, max_date: Optional[date] = None) -> str:
    """Build an ISO `YYYY-MM-DD` date clamped to `1..28` and optionally `<= max_date`."""
    d = date(year, month, max(1, min(day, 28)))
    if max_date is not None and d > max_date:
        d = max_date
    return d.isoformat()


def _wallet_flags_from_preset(preset_code: str, opening_balance: str) -> dict:
    """Convert a `C.WALLET_PRESETS` tuple into the dict expected by `SettingsController.save_wallet`."""
    flags = C.WALLET_PRESETS[preset_code]
    return {
        "can_receive_income": bool(flags[0]),
        "can_pay_expenses": bool(flags[1]),
        "can_repay_debt": bool(flags[2]),
        "tracks_balance": bool(flags[3]),
        "expense_reduces_balance": bool(flags[4]),
        "included_in_net": bool(flags[5]),
        "debt_source": flags[6] == C.ROLE_DEBT_SOURCE,
        "opening_balance": opening_balance,
    }


def _must_ok(res, context: str):
    """Assert a controller `Result` succeeded and return its payload."""
    if not res.ok:
        raise RuntimeError(f"Demo seeding failed ({context}): {res.message}")
    return res.data


def seed_demo_database(app: AppController) -> dict[str, str]:
    """Populate `app` with realistic, neutral English demo data across the last 3 months.

    Returns a dict mapping logical wallet keys (`checking`, `cash`, `savings`, `credit`)
    to their created wallet IDs.
    """
    today = date.today()

    # 1. Preferences: English, EUR, Dark mode (auto_backup off for ephemeral temp DB)
    _must_ok(
        app.settings.save_preferences({
            "language": "en",
            "currency": "EUR",
            "theme": "dark",
            "initial_tab": "dashboard",
            "auto_backup": "false",
            "backup_retention": "7",
            "warn_negative_balance": "true",
        }),
        "preferences",
    )

    # 2. Accounts across all 3 account types (Regular, Tracking only, Credit / debt source)
    wallets = {
        "checking": _must_ok(
            app.settings.save_wallet(
                None, "Checking Account",
                _wallet_flags_from_preset(C.WALLET_PRESET_STANDARD, "2450.00"),
            ),
            "wallet checking",
        ),
        "cash": _must_ok(
            app.settings.save_wallet(
                None, "Cash",
                _wallet_flags_from_preset(C.WALLET_PRESET_STANDARD, "320.00"),
            ),
            "wallet cash",
        ),
        "savings": _must_ok(
            app.settings.save_wallet(
                None, "Savings Reserve",
                _wallet_flags_from_preset(C.WALLET_PRESET_TRACKING, "5200.00"),
            ),
            "wallet savings",
        ),
        "credit": _must_ok(
            app.settings.save_wallet(
                None, "Credit Card",
                _wallet_flags_from_preset(C.WALLET_PRESET_DEBT, "0.00"),
            ),
            "wallet credit",
        ),
    }

    # 3. Income sources
    src_salary = _must_ok(app.income.add_source("Salary"), "source Salary")
    src_freelance = _must_ok(app.income.add_source("Freelance"), "source Freelance")
    src_dividends = _must_ok(app.income.add_source("Dividends"), "source Dividends")

    # 4. Expense categories & subcategories (including a fixed-price Coffee subcategory)
    cat_housing = _must_ok(app.expenses.add_category("Housing"), "cat Housing")
    sub_rent = _must_ok(app.expenses.add_subcategory(cat_housing, "Rent"), "sub Rent")
    sub_electric = _must_ok(app.expenses.add_subcategory(cat_housing, "Electricity"), "sub Electricity")
    sub_internet = _must_ok(app.expenses.add_subcategory(cat_housing, "Internet"), "sub Internet")

    cat_food = _must_ok(app.expenses.add_category("Food & Dining"), "cat Food")
    sub_groceries = _must_ok(app.expenses.add_subcategory(cat_food, "Groceries"), "sub Groceries")
    sub_coffee = _must_ok(app.expenses.add_subcategory(cat_food, "Coffee", "3.50"), "sub Coffee")
    sub_dining = _must_ok(app.expenses.add_subcategory(cat_food, "Restaurants"), "sub Restaurants")

    cat_transport = _must_ok(app.expenses.add_category("Transport"), "cat Transport")
    sub_fuel = _must_ok(app.expenses.add_subcategory(cat_transport, "Fuel"), "sub Fuel")
    sub_transit = _must_ok(app.expenses.add_subcategory(cat_transport, "Transit Pass"), "sub Transit")

    cat_health = _must_ok(app.expenses.add_category("Health & Fitness"), "cat Health")
    sub_gym = _must_ok(app.expenses.add_subcategory(cat_health, "Gym Membership"), "sub Gym")
    sub_pharmacy = _must_ok(app.expenses.add_subcategory(cat_health, "Pharmacy"), "sub Pharmacy")

    cat_subs = _must_ok(app.expenses.add_category("Subscriptions"), "cat Subscriptions")
    sub_streaming = _must_ok(app.expenses.add_subcategory(cat_subs, "Streaming"), "sub Streaming")
    sub_cloud = _must_ok(app.expenses.add_subcategory(cat_subs, "Cloud Storage"), "sub Cloud")

    cat_shopping = _must_ok(app.expenses.add_category("Shopping"), "cat Shopping")
    sub_electronics = _must_ok(app.expenses.add_subcategory(cat_shopping, "Electronics"), "sub Electronics")
    sub_clothing = _must_ok(app.expenses.add_subcategory(cat_shopping, "Clothing"), "sub Clothing")

    # 5. Monthly budgets (normal <80%, warning 80-100%, overspend >100% in current month)
    _must_ok(app.budgets.set_limit(cat_housing, "1050.00"), "budget Housing")      # ~85% warning
    _must_ok(app.budgets.set_limit(cat_food, "420.00"), "budget Food")             # >100% overspend
    _must_ok(app.budgets.set_limit(cat_transport, "200.00"), "budget Transport")   # ~62% normal
    _must_ok(app.budgets.set_limit(cat_health, "120.00"), "budget Health")         # ~60% normal
    _must_ok(app.budgets.set_limit(cat_shopping, "150.00"), "budget Shopping")     # ~90% warning

    # 6. Historical + current-month transactions (3 months total)
    # Month offsets: 2 (two months ago), 1 (last month), 0 (current month)
    monthly_profiles = [
        # Two months ago
        (2, "2650.00", "350.00", None, [
            (2,  cat_housing,   sub_rent,        "checking", "760.00", "",  "Monthly apartment rent"),
            (5,  cat_housing,   sub_electric,    "checking", "84.50",  "",  "Utility bill"),
            (6,  cat_food,      sub_groceries,   "checking", "118.40", "",  "Weekly supermarket"),
            (8,  cat_transport, sub_transit,     "checking", "30.00",  "",  "Monthly metro card"),
            (10, cat_food,      sub_coffee,      "cash",     "",       "4", "Morning espresso"),
            (12, cat_health,    sub_gym,         "checking", "45.00",  "",  "Monthly gym pass"),
            (14, cat_food,      sub_groceries,   "checking", "104.20", "",  "Fresh produce & pantry"),
            (16, cat_subs,      sub_streaming,   "credit",   "13.99",  "",  "Music & video bundle"),
            (18, cat_transport, sub_fuel,        "credit",   "68.00",  "",  "Highway refill"),
            (20, cat_food,      sub_dining,      "cash",     "54.00",  "",  "Dinner with friends"),
            (23, cat_shopping,  sub_clothing,    "credit",   "79.00",  "",  "Running shoes"),
            (26, cat_food,      sub_groceries,   "checking", "92.80",  "",  "Supermarket restock"),
        ]),
        # Last month
        (1, "2650.00", "480.00", "95.00", [
            (2,  cat_housing,   sub_rent,        "checking", "760.00", "",  "Monthly apartment rent"),
            (5,  cat_housing,   sub_electric,    "checking", "91.20",  "",  "Utility bill"),
            (7,  cat_housing,   sub_internet,    "checking", "34.90",  "",  "Fiber broadband"),
            (8,  cat_food,      sub_groceries,   "checking", "126.50", "",  "Weekly supermarket"),
            (11, cat_food,      sub_coffee,      "cash",     "",       "5", "Espresso & iced latte"),
            (12, cat_health,    sub_gym,         "checking", "45.00",  "",  "Monthly gym pass"),
            (14, cat_transport, sub_fuel,        "credit",   "74.50",  "",  "Full tank"),
            (17, cat_food,      sub_dining,      "checking", "68.50",  "",  "Weekend bistro"),
            (19, cat_subs,      sub_cloud,       "credit",   "9.99",   "",  "Cloud backup plan"),
            (21, cat_health,    sub_pharmacy,    "cash",     "28.40",  "",  "Vitamins & pharmacy"),
            (24, cat_shopping,  sub_electronics, "credit",   "119.00", "",  "USB-C docking hub"),
            (26, cat_food,      sub_groceries,   "checking", "112.00", "",  "Supermarket"),
        ]),
        # Current month (dates clamped to <= today)
        (0, "2650.00", "420.00", None, [
            (1,  cat_housing,   sub_rent,        "checking", "760.00", "",  "Monthly apartment rent"),
            (3,  cat_housing,   sub_electric,    "checking", "98.40",  "",  "Utility bill"),
            (4,  cat_housing,   sub_internet,    "checking", "34.90",  "",  "Fiber broadband"),
            (5,  cat_food,      sub_groceries,   "checking", "142.60", "",  "Weekly supermarket"),
            (7,  cat_transport, sub_transit,     "checking", "30.00",  "",  "Monthly metro card"),
            (9,  cat_food,      sub_coffee,      "cash",     "",       "4", "Bakery & espresso"),
            (10, cat_food,      sub_dining,      "credit",   "86.00",  "",  "Team lunch & dinner"),
            (12, cat_health,    sub_gym,         "checking", "45.00",  "",  "Monthly gym pass"),
            (13, cat_transport, sub_fuel,        "checking", "95.00",  "",  "Road trip fuel"),
            (15, cat_food,      sub_groceries,   "checking", "134.80", "",  "Organic market & pantry"),
            (16, cat_subs,      sub_streaming,   "credit",   "13.99",  "",  "Streaming bundle"),
            (17, cat_subs,      sub_cloud,       "credit",   "9.99",   "",  "Cloud storage"),
            (18, cat_health,    sub_pharmacy,    "cash",     "27.50",  "",  "Pharmacy essentials"),
            (19, cat_shopping,  sub_electronics, "credit",   "135.00", "",  "Mechanical keyboard"),
            (21, cat_food,      sub_groceries,   "checking", "88.90",  "",  "Weekend groceries"),
        ]),
    ]

    for offset, salary_amt, freelance_amt, div_amt, exp_rows in monthly_profiles:
        yr, mo = _shift_month(today, offset)
        cap = today if offset == 0 else None

        _must_ok(
            app.income.save(_safe_date(yr, mo, 1, cap), src_salary, salary_amt, wallets["checking"]),
            f"salary m-{offset}",
        )
        if freelance_amt:
            _must_ok(
                app.income.save(_safe_date(yr, mo, 12, cap), src_freelance, freelance_amt, wallets["checking"]),
                f"freelance m-{offset}",
            )
        if div_amt:
            _must_ok(
                app.income.save(_safe_date(yr, mo, 18, cap), src_dividends, div_amt, wallets["savings"]),
                f"dividends m-{offset}",
            )

        for day, cat_id, sub_id, w_key, amt, qty, comment in exp_rows:
            _must_ok(
                app.expenses.save_expense(
                    _safe_date(yr, mo, day, cap),
                    cat_id,
                    sub_id,
                    wallets[w_key],
                    amount_text=amt,
                    quantity_text=qty,
                    comment=comment,
                    confirm_negative=True,
                    confirm_surplus=True,
                ),
                f"expense {comment} m-{offset}",
            )

        # Transfers each month: savings allocation + ATM cash withdrawal
        _must_ok(
            app.transfers.save(
                _safe_date(yr, mo, 4, cap),
                wallets["checking"],
                wallets["savings"],
                "350.00",
                "Monthly savings transfer",
                confirm_negative=True,
            ),
            f"transfer savings m-{offset}",
        )
        _must_ok(
            app.transfers.save(
                _safe_date(yr, mo, 8, cap),
                wallets["checking"],
                wallets["cash"],
                "120.00",
                "ATM withdrawal",
                confirm_negative=True,
            ),
            f"transfer cash m-{offset}",
        )

    # 7. Partial debt repayments (leaving a realistic remaining Credit Card balance)
    prev_yr, prev_mo = _shift_month(today, 1)
    _must_ok(
        app.debt.repay(
            _safe_date(prev_yr, prev_mo, 25),
            "260.00",
            wallets["checking"],
            "Previous statement payment",
            confirm_negative=True,
        ),
        "debt repay prev",
    )
    _must_ok(
        app.debt.repay(
            _safe_date(today.year, today.month, min(today.day, 15), today),
            "150.00",
            wallets["checking"],
            "Partial credit card payment",
            confirm_negative=True,
        ),
        "debt repay current",
    )

    # 8. Active recurring rules due within the next 14 days (populates Overview Upcoming card)
    due_internet = (today + timedelta(days=3)).isoformat()
    due_gym = (today + timedelta(days=6)).isoformat()
    due_salary = (today + timedelta(days=11)).isoformat()

    _must_ok(
        app.recurring.save(None, {
            "kind": "expense",
            "frequency": "monthly",
            "start_date": due_internet,
            "next_due_date": due_internet,
            "active": 1,
            "wallet_id": wallets["checking"],
            "category_id": cat_housing,
            "subcategory_id": sub_internet,
            "amount": "34.90",
            "comment": "Fiber broadband",
        }),
        "recurring internet",
    )
    _must_ok(
        app.recurring.save(None, {
            "kind": "expense",
            "frequency": "monthly",
            "start_date": due_gym,
            "next_due_date": due_gym,
            "active": 1,
            "wallet_id": wallets["checking"],
            "category_id": cat_health,
            "subcategory_id": sub_gym,
            "amount": "45.00",
            "comment": "Monthly gym pass",
        }),
        "recurring gym",
    )
    _must_ok(
        app.recurring.save(None, {
            "kind": "income",
            "frequency": "monthly",
            "start_date": due_salary,
            "next_due_date": due_salary,
            "active": 1,
            "wallet_id": wallets["checking"],
            "source_id": src_salary,
            "amount": "2650.00",
            "comment": "Monthly salary",
        }),
        "recurring salary",
    )

    return wallets


# ---------------------------------------------------------------------------
#  Main capture orchestration
# ---------------------------------------------------------------------------
def _apply_runtime_prefs(app: AppController) -> None:
    """Sync in-process i18n, currency, and theme tokens to `app`'s persisted preferences."""
    prefs = app.settings.get_preferences()
    i18n.set_language(prefs.get("language", "en"))
    currency.set_currency(prefs.get("currency", "EUR"))
    theme.apply(prefs.get("theme", "dark"))


def capture_all(output_dir: Path = OUTPUT_DIR) -> dict[str, tuple[int, int]]:
    """Generate all 6 documentation screenshots into `output_dir` and return `{filename: (w, h)}`."""
    _enable_dpi_awareness()
    results: dict[str, tuple[int, int]] = {}

    with tempfile.TemporaryDirectory(prefix="ft_screenshots_") as tmp_dir:
        tmp_path = Path(tmp_dir)

        # ---- Part A: Seeded demo database (5 screenshots) ----
        demo_app = AppController(tmp_path / "demo.db")
        wallets = seed_demo_database(demo_app)
        _apply_runtime_prefs(demo_app)

        win = MainWindow(demo_app)
        try:
            _position_window(win, WIN_W, WIN_H)

            # 1. Overview (Dark)
            win.show_view("dashboard")
            results["overview-dark.png"] = _capture_window(
                win, output_dir / "overview-dark.png", settle_s=0.6
            )

            # 2. Overview (Light)
            prefs = dict(demo_app.settings.get_preferences())
            prefs["theme"] = "light"
            _must_ok(demo_app.settings.save_preferences(prefs), "switch to light")
            win._rebuild_ui_now()
            _position_window(win, WIN_W, WIN_H)
            win.show_view("dashboard")
            results["overview-light.png"] = _capture_window(
                win, output_dir / "overview-light.png", settle_s=0.6
            )

            # Switch back to Dark for the remaining feature views
            prefs["theme"] = "dark"
            _must_ok(demo_app.settings.save_preferences(prefs), "switch back to dark")
            win._rebuild_ui_now()
            _position_window(win, WIN_W, WIN_H)

            # 3. Expenses tab
            win.show_view("expenses")
            results["expenses.png"] = _capture_window(
                win, output_dir / "expenses.png", settle_s=0.55
            )

            # 4. Statistics tab (Chart donut + KPI cards)
            win.show_view("stats")
            stats_view = win._views.get("stats")
            if stats_view is not None and hasattr(stats_view, "_set_active_stats_tab"):
                stats_view._set_active_stats_tab("chart")
            results["statistics.png"] = _capture_window(
                win, output_dir / "statistics.png", settle_s=0.75
            )

            # 5. Settings -> Money accounts editor
            win.show_view("settings")
            settings_view = win._views.get("settings")
            if settings_view is not None:
                if hasattr(settings_view, "_select_wallet"):
                    settings_view._select_wallet(wallets["credit"])
                _settle(win, seconds=0.25)
                # Scroll past General Preferences so the Money Accounts section is framed cleanly
                canvas = getattr(settings_view.page, "_parent_canvas", None)
                if canvas is not None:
                    canvas.yview_moveto(0.16)
            results["settings-accounts.png"] = _capture_window(
                win, output_dir / "settings-accounts.png", settle_s=0.55
            )
        finally:
            try:
                win.destroy()
            except Exception:
                pass

        # ---- Part B: Fresh empty database for Onboarding Wizard (1 screenshot) ----
        fresh_app = AppController(tmp_path / "fresh.db")
        _must_ok(
            fresh_app.settings.save_preferences({
                "language": "en",
                "currency": "EUR",
                "theme": "dark",
                "initial_tab": "dashboard",
                "auto_backup": "false",
                "backup_retention": "7",
                "warn_negative_balance": "true",
            }),
            "fresh preferences",
        )
        _apply_runtime_prefs(fresh_app)

        fresh_win = MainWindow(fresh_app)
        try:
            _position_window(fresh_win, WIN_W, WIN_H)
            _settle(fresh_win, seconds=0.45)

            wizard = find_open_dialog(fresh_win, OnboardingWizard)
            if wizard is None:
                fresh_win.open_onboarding_wizard()
                _settle(fresh_win, seconds=0.35)
                wizard = find_open_dialog(fresh_win, OnboardingWizard)

            results["onboarding.png"] = _capture_window(
                fresh_win, output_dir / "onboarding.png", modal=wizard, settle_s=0.55
            )
        finally:
            try:
                fresh_win.destroy()
            except Exception:
                pass

    return results


def main() -> int:
    captured = capture_all(OUTPUT_DIR)
    print(f"Generated {len(captured)} screenshots in {OUTPUT_DIR}:")
    for filename, (w, h) in captured.items():
        path = OUTPUT_DIR / filename
        if not path.is_file() or path.stat().st_size == 0:
            raise RuntimeError(f"Missing or empty screenshot: {path}")
        with Image.open(path) as im:
            im_w, im_h = im.size
        print(f"  {filename:24s} {im_w}x{im_h} px ({path.stat().st_size:,} bytes)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
