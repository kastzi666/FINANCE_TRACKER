# Finance Tracker — Codebase Report (v1.0.0)

## 1. Project Overview

Finance Tracker is a bilingual (**English / Greek**) offline desktop application for recording income, expenses, account transfers, budgets, recurring transactions, and internal debt/savings repayments. It is built with **Python 3.12**, **CustomTkinter**, **SQLite**, **Matplotlib**, **openpyxl**, and **Pillow**.

At startup, `main.py` initializes rotating file logging, performs a read-only `peek_language()` and `peek_theme()` check so the animated Tkinter splash screen and boot messages render immediately in the user's language and Dark/Light theme, initializes `AppController` and `Database` on a background thread (running additive migrations after a `pre-schema` backup), generates due recurring transactions, preloads Matplotlib, applies the saved language and Dark/Light theme, and launches `MainWindow`.

The codebase follows a clean Model / Controller / View + Services separation:
- **Model (`model/`):** integer-cent SQLite storage, short-lived transactional connections, additive schema v2 migrations, balance/budget/upcoming projections, and backup validation.
- **Controllers (`controller/`):** validation, formatting (`DD/MM/YYYY`, `1.234,56 €`), confirmation workflows (`NegativeBalanceConfirmationNeeded`, `SurplusConfirmationNeeded`), last-used form defaults, and a shared `ChangeNotifier`.
- **Services (`services/`):** Tk-free `i18n` catalog & plural/fallback engine, `services/locale/` bilingual string tables, CSV reader/parser, multi-sheet Excel exporter, asset/icon resolution, logging, and splash animation.
- **Views (`view/` & `view/widgets/`):** lazy-loaded CustomTkinter views, Tk-free `icons.py` (Pillow RGBA icons), `sidebar_state.py`, `shortcuts.py`, responsive widgets, and modal dialogs.

---

## 2. Project Structure

- `main.py`, `FinanceTracker.spec`, `build.bat`, `build.sh`, `requirements.txt`, `requirements-build.txt`, `.gitignore`: startup, packaging, dependencies, and repository hygiene.
- `installer/`:
  - `FinanceTracker.iss`: Inno Setup 6 per-user Windows installer (`v1.0.0`, `PrivilegesRequired=lowest`, never touches `%APPDATA%\FinanceTracker\`).
  - `build_installer.bat`: builds PyInstaller bundle if missing, locates `ISCC.exe`, and compiles `installer\Output\FinanceTracker-Setup.exe`.
- `assets/`: `app.ico`, `app.png`, `splash.png`, and `assets/wallets/README.txt` (optional bundled wallet-icon naming guide).
- `model/`:
  - `constants.py`: stable internal role codes, `WALLET_PRESETS` keyed by stable English identifiers (`standard`, `tracking_only`, `debt_source`, `custom`), `wallet_preset_labels()`, and `DEFAULT_SETTINGS` (including `language`, `sidebar_collapsed`, and `last_*` form defaults).
  - `database.py`: SQLite schema v2, migrations, safe language seeding (`en` for brand-new DBs, `el` preserved for legacy databases and restored legacy backups), CRUD, budgets, recurring generation, 14-day `get_upcoming_recurring` projection, stable-keyed `get_full_history`, and backups.
- `controller/`: `app_controller.py`, `common.py`, `income_controller.py`, `expense_controller.py`, `debt_controller.py`, `transfer_controller.py`, `stats_controller.py`, `settings_controller.py`, `budget_controller.py`, `recurring_controller.py`, `import_controller.py`.
- `services/`:
  - `i18n.py`: Tk-free translation service (`t`, `tn`, `get_language`, `set_language`, `peek_language`, `LANGUAGES=("el", "en")`, `DEFAULT_LANGUAGE="en"`).
  - `locale/`: explicit PyInstaller-friendly bilingual catalog modules (`__init__.py`, `common.py`, `nav.py`, `export.py`, `settings.py`, `dashboard.py`, `transactions.py`, `stats_debt.py`, `model_msgs.py`, `dialogs.py`).
  - `app_logging.py`, `csv_importer.py` (includes `NonPositiveImportAmountError`), `exporter.py`, `resources.py`, `splash.py`.
- `view/`:
  - `base_view.py`, `main_window.py`, `dashboard_view.py`, `income_view.py`, `expense_view.py`, `transfer_view.py`, `stats_view.py`, `debt_view.py`, `settings_view.py`, `history_view.py`, `debt_actions.py`, `theme.py`.
  - `icons.py`: Tk-free Pillow 96×96 RGBA vector-style icon generator for all 7 tabs plus Backups and Excel actions (anti-aliased down to `20×20` / `22×22`).
  - `sidebar_state.py`: simplified Tk-free collapsible sidebar state (`collapsed`, `toggle()`, `set_collapsed()`, persistence callback; hover-overlay timer complexity removed in favor of the permanent clickable icon rail).
  - `shortcuts.py`: Tk-free central shortcut registry (`nav_combo`, `ShortcutRegistry`, Greek keysym aliases including `Greek_nu` for `Ctrl+N`, Windows hardware `keycode` fallback, and dynamic i18n help labels).
- `view/widgets/`: `backup_dialog.py`, `charts.py`, `csv_import_dialog.py`, `datepicker.py`, `debt_strip.py`, `error_dialog.py`, `euro_entry.py`, `expense_amount_fields.py`, `filter_bar.py`, `history_tree.py`, `icon_button.py`, `mini_bars.py`, `multi_select.py`, `pager.py`, `popups.py`, `recurring_dialog.py`, `tooltip.py`, `utils.py` (includes `install_safe_focus()`, `btn_width()`, `menu_width()`), `wallet_picker.py`.
- `dev_tools/`: `check_db.py`, `dialog_stress.py`, `local_profile_migration.py` (standalone developer scripts excluded from runtime and PyInstaller builds).
- `tests/`: 27 test modules (**562** passing unit tests, `0` skipped) covering database, migrations, controllers, i18n & bilingual layout overlap checks (`test_i18n.py`), budgets/CSV/shortcuts/icons/upcoming projections (`test_stage1.py`, `test_stage2.py`, `test_stage3.py`), static installer safety (`test_installer.py`), exporter, charts, widgets, and views.

---

## 3. Data Model & `app_settings`

The SQLite schema is at **version 2** (`SEED_VERSION = 2`), using additive, backward-compatible migrations:

- `sources`, `categories`, `subcategories` (`fixed_price_cents`, `additional_wallet_id`, `comment_hint`; legacy `group_name` retained unused for compatibility).
- `wallets` (capability flags, `role`, `opening_balance_cents`).
- `income`, `expenses`, `debt_repayments`, `transfers`.
- `category_budgets` and `subcategory_budgets` (cascade-cleaned when deleting categories/subcategories).
- `recurring_transactions` (`income` / `expense`, `weekly` / `monthly`, `start_date`, optional `end_date`, `next_due_date`, `active`).
- `app_settings` keys:
  - `language`: `"en"` for brand-new installations; `"el"` automatically seeded when opening or restoring a legacy database that already had `app_settings` rows without `"language"`.
  - `theme`: `"dark"` | `"light"`.
  - `initial_tab`: default `"dashboard"`.
  - `backup_retention`, `auto_backup`, `warn_negative_balance`.
  - `sidebar_collapsed`: `"true"` | `"false"`.
  - `last_expense_wallet`, `last_expense_category`, `last_expense_subcategory`, `last_income_wallet`, `last_income_source`: updated only on new interactive saves (never overwritten when editing an existing record); invalid/deleted IDs fall back gracefully.

**Shared Balance & Projection Helpers:**
- `_net_available_cents(wallets, balances, debt_balance_cents)` in `model/database.py` is the single source of truth for both current `get_balances()` and 14-day projected net available balance in `get_upcoming_recurring()`.
- `next_occurrence(due, start, frequency)` is shared between `generate_due_recurring()` and `get_upcoming_recurring()` (including month-end clamping such as Jan 31 → Feb 28/29).
- `get_full_history()` returns stable English dictionary keys (`date`, `type`, `category`, `subcategory`, `amount`, `wallet`, `comment`) and stable type codes (`income`, `expense`, `repayment`), decoupling data queries from active UI/export language.

---

## 4. UI / UX Architecture

- **Live Language & Theme Rebuild:** Changing language or theme in *Settings* invokes `MainWindow.rebuild_ui()` (scheduled via `after_idle` with `install_safe_focus()` guarding `tk.Misc` and `tk.Canvas` focus callbacks), recreating the sidebar, rail, and active view cleanly without restarting.
- **Sidebar & Clickable Icon Rail (`RAIL_W = 56`):**
  - Expanded sidebar (`220px`) displays `☰`, app title, 7 tab buttons with `20×20` Pillow icons, debt/surplus status badge, and left-aligned *Backups* & *Export to Excel* buttons.
  - Collapsed rail (`56px`) displays `☰`, the 7 clickable `22×22` tab icons (highlighting the active tab), a subtle divider, and the *Backups* & *Export to Excel* icon buttons—each with right-side tooltips showing `<Title> · <Shortcut>` hints.
- **Overview (`DashboardView`):**
  - Top row: Month Income, Month Expenses, Net Available (with included-accounts / minus-debt explanation).
  - Middle row: Account balance tiles with optional watermark icons and excluded-from-net badges.
  - Bottom 3-column grid: **Latest transactions** | **Upcoming (14 days)** (up to 6 due recurring items + `+N more` overflow and projected 14-day net available footer) | **Categories (month)** budget mini-bars.
- **Transaction & Debt Views (`IncomeView`, `ExpenseView`, `TransferView`, `DebtView`):**
  - Responsive forms (`WalletPicker` dynamically reflows columns to avoid radio-button clipping at `1000×720`) and remembered last-used defaults on *Income* and *Expenses*.
  - `Ctrl+N` jumps straight to *Expenses*, resets to a fresh entry with last-used defaults, and focuses the *Amount* (or *Quantity*) input.
  - Shared `HistoryTree` dynamically fits visible columns so the dedicated `_actions` column (`✎` Edit, `✕` Delete, `⧉` Duplicate / `Ctrl+R`) is always visible on all four history tabs—including *Debt* (where Duplicate opens `RepayDebtDialog` prefilled with today's date, amount, account, and comment for a new entry)—and never overlaps right-aligned amounts.
- **Statistics (`StatsView`):**
  - The 5 sub-tab buttons (*Chart*, *Breakdown*, *Trends*, *Comparison*, *Budgets*) sit permanently at `row=0` inside a full-width segmented container (`uniform="stats_tabs"`) directly below the header so they span from edge to edge and never shift vertically when *Period* (`row=1`) and *Summary cards* (`row=2`) hide on period-independent tabs (*Comparison*, *Budgets*).
- **Settings (`SettingsView`):**
  - Scrollable sections for General settings (including *Language* `Ελληνικά` / `English`), Money accounts (with `Adjust balance…` inline beside `Opening balance`), Category & subcategory budget accordions, Recurring transactions, and CSV import.
- **Automated Bilingual Quality Guards (`tests/test_i18n.py`):**
  - AST checks guarantee every `t()` / `tn()` key exists in `CATALOG` with matching placeholders in both languages, and all 56 runtime `.py` modules contain zero untranslated Greek string literals.
  - `BilingualLayoutOverlapTests` renders all 7 main tabs, all 5 *Statistics* sub-tabs, and all 9 dialogs in both `el` and `en` (expanded sidebar & collapsed rail, `1400×900` & `1000×720`) and asserts zero sibling bounding-box overlaps, zero `<6px` label-control collisions, zero clipped labels/buttons/radios/checkboxes, and zero narrow dropdown menus.

---

## 5. Known Limitations

- User wallet PNG icons live in `wallet_icons/` next to `finance.db` and are independent of SQLite `.db` backup files. `assets/wallets/` provides the naming convention for optional bundled fallback icons without shipping brand logos.
- `installer/FinanceTracker.iss` targets Windows (`x64compatible`) via Inno Setup 6; Linux users run from source or package with `./build.sh` (PyInstaller).
- Legacy pre-wallet database migration remains an explicit offline CLI tool (`dev_tools/local_profile_migration.py`) and is never executed automatically at startup.
