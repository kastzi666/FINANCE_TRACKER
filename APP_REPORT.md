# Finance Tracker — Codebase Report (v1.1.0)

## 1. Project Overview

Finance Tracker is a bilingual (**English / Greek**) offline desktop application for recording income, expenses, account transfers, budgets, recurring transactions, and internal debt/savings repayments. It is built with **Python 3.12**, **CustomTkinter**, **SQLite**, **Matplotlib**, **openpyxl**, and **Pillow**.

### Startup Sequence (`main.py`)
1. **Logging & Windows Process Setup:** Initializes rotating file logging (`services/app_logging.py`, logging `APP_NAME` and `__version__`) and configures Windows DPI awareness and `APP_USER_MODEL_ID`.
2. **Single-Instance Lock:** Acquires an OS-level exclusive lock on `<data_dir>/app.lock` (`services/single_instance.py`; disabled with `FT_ALLOW_MULTI=1`). If already running, shows a localized plain-Tk notice and exits cleanly with code `0`.
3. **First-Run Language & Splash Screen:** Checks `first_run = not finance.db.exists()`. On first run, detects the OS locale (`services.i18n.detect_os_language()`); otherwise performs read-only `peek_language()` and `peek_theme()` checks so the animated plain-Tk splash screen renders immediately in the right language and theme.
4. **Integrity Check & Recovery:** On the background boot thread, runs read-only `PRAGMA quick_check` (`services/startup_check.py`) before opening `AppController`. If corruption is detected, closes the splash and presents a plain-Tk recovery dialog (up to 3 attempts) to restore a verified backup, pick a `.db` file, or start fresh while quarantining the corrupt file (`finance.corrupt-YYYYmmdd-HHMMSS.db`).
5. **Database Boot, Startup Backup & Recurring Rules:** Opens `AppController` (schema v2, `timeout=15` s), persists first-run OS language if new, runs `auto_backup_on_start()` (when enabled, data exists, and latest auto-backup is >24 h old), generates due recurring transactions, sets active language/currency/theme, and preloads Matplotlib.
6. **Main Window Launch:** Destroys the splash Tk root, launches `MainWindow(app, generated_recurring=...)`, displays a one-time info toast if recurring entries were generated, and schedules the 3-step `OnboardingWizard` once if `should_show_onboarding(app)` is true.

The codebase enforces strict **View → Controller → Model / Services** layering:
- **Model (`model/`):** integer-cent SQLite storage, short-lived transactional connections (`timeout=15` s), frozen schema v2 (`PRAGMA user_version = 2`), SQL latest-transactions query, whitelisted column sorting, recurring/budget guards, and backup management.
- **Controllers (`controller/`):** validation (`Result.validation` flag), formatting, confirmation workflows, onboarding plan application, diagnostics metadata collection, and a shared `ChangeNotifier`.
- **Services (`services/`):** Tk-free `app_info`, `currency`, `i18n`, `locale/*`, `startup_check`, `single_instance`, `starter_packs`, `diagnostics`, `csv_importer`, `exporter`, `resources`, `app_logging`, and `splash`.
- **Views (`view/` & `view/widgets/`):** lazy-loaded CustomTkinter views (zero direct `app.db` access, enforced by AST test), Tk-free Pillow `icons.py`, WCAG AA contrast tokens in `theme.py`, responsive widgets, and modal dialogs.

---

## 2. Project Structure

- `main.py`, `FinanceTracker.spec`, `build.bat`, `build.sh`, `requirements.txt`, `requirements-build.txt`, `.gitignore`, `README.md`, `CHANGELOG.md`, `CONTRIBUTING.md`, `docs/screenshots/README.md`.
- `installer/`:
  - `FinanceTracker.iss`: Inno Setup 6 per-user Windows installer (`v1.1.0`, `PrivilegesRequired=lowest`, `CloseApplications=yes`, never touches `%APPDATA%\FinanceTracker\`).
  - `build_installer.bat`: builds PyInstaller bundle if missing, locates `ISCC.exe`, and compiles `installer\Output\FinanceTracker-Setup.exe`.
- `assets/`: `app.ico`, `app.png`, `splash.png`, and `assets/wallets/README.txt`.
- `model/`:
  - `constants.py`: wallet roles, `WALLET_PRESETS` & `WALLET_BASE_PRESETS` (`standard`, `tracking_only`, `debt_source`, `custom`), `wallet_preset_labels()`, `wallet_preset_descriptions()`, and `DEFAULT_SETTINGS` (including `currency`, `backup_dir`, `onboarding_done`).
  - `database.py`: SQLite schema v2, public `open_connection()` factory (`timeout=15` s, `foreign_keys=ON`, `fold()`), `get_latest_transactions()`, whitelisted sorting, `has_user_data()`, recurring-rule deletion guards, custom `backup_dir` with fallback, `restore_backup_file()`, and `get_diagnostics_info()`.
- `controller/`:
  - `app_controller.py` (with read-only `db_path`/`data_dir` properties, `auto_backup_on_start()`, `restore_backup_from_path()`, `get_diagnostics_info()`), `common.py` (`Result.validation`, `@safe`), `income_controller.py`, `expense_controller.py`, `debt_controller.py`, `transfer_controller.py`, `stats_controller.py`, `settings_controller.py` (`set_backup_dir()`, `get_wallets_with_balances()`), `budget_controller.py`, `recurring_controller.py`, `import_controller.py`, `onboarding_controller.py` (`OnboardingController`, `should_show_onboarding()`).
- `services/`:
  - `app_info.py`: single source of truth for `APP_NAME` and `__version__ = "1.1.0"`.
  - `currency.py`: Tk-free multi-currency display formatter (`EUR`, `USD`, `GBP`), Excel number formats, and symbol stripping.
  - `i18n.py`: Tk-free translation service (`t`, `tn`, `peek_language`, `peek_theme`, `detect_os_language`).
  - `locale/`: explicit PyInstaller-registered bilingual catalog modules (`__init__.py`, `common.py`, `nav.py`, `export.py`, `settings.py`, `dashboard.py`, `transactions.py`, `stats_debt.py`, `model_msgs.py`, `dialogs.py`, `startup.py`, `onboarding.py`).
  - `startup_check.py`: read-only `PRAGMA quick_check`, backup candidate listing/validation, quarantine, and SQLite backup-API restore.
  - `single_instance.py`: cross-platform OS-level file lock (`msvcrt.locking` on Windows, `fcntl.flock` on POSIX).
  - `starter_packs.py`: Tk-free bilingual starter accounts, expense category packs (*Essential household*, *Minimal*, *None*), and income sources.
  - `diagnostics.py`: Tk-free privacy-safe plain-text diagnostics report builder with home-path masking (`~`).
  - `app_logging.py`, `csv_importer.py`, `exporter.py`, `resources.py`, `splash.py`.
- `view/`:
  - `base_view.py`, `main_window.py`, `dashboard_view.py`, `income_view.py`, `expense_view.py`, `transfer_view.py`, `stats_view.py`, `debt_view.py`, `settings_view.py`, `history_view.py`, `debt_actions.py`, `theme.py` (with WCAG AA tokens `ON_ACCENT`, `ON_DANGER`, `ON_WARNING`, `DANGER_SOLID`, `DANGER_SOLID_HOVER`).
  - `icons.py`, `sidebar_state.py`, `shortcuts.py`.
- `view/widgets/`:
  - `about_dialog.py`, `backup_dialog.py`, `charts.py`, `csv_import_dialog.py`, `datepicker.py`, `debt_strip.py`, `error_dialog.py`, `euro_entry.py`, `expense_amount_fields.py`, `filter_bar.py`, `form_error.py`, `history_tree.py`, `icon_button.py`, `mini_bars.py`, `multi_select.py`, `onboarding_wizard.py`, `pager.py`, `popups.py`, `recurring_dialog.py`, `taxonomy_dialog.py`, `tooltip.py`, `utils.py`, `wallet_picker.py`.
- `dev_tools/`: `check_db.py`, `dialog_stress.py` (excluded from runtime and PyInstaller builds).
- `tests/`: 39 test modules (**656** passing unit tests, `0` skipped), including 12 new v1.1.0 test suites:
  - `test_v110_schema_frozen.py`, `test_v110_cleanup.py`, `test_v110_currency.py`, `test_v110_layering.py`, `test_v110_startup_safety.py`, `test_v110_account_types.py`, `test_v110_taxonomy_dialogs.py`, `test_v110_history_ui.py`, `test_v110_contrast.py`, `test_v110_onboarding.py`, `test_v110_diagnostics.py`, `test_v110_docs.py`.

---

## 3. Data Model & `app_settings`

The SQLite schema remains frozen at **version 2** (`PRAGMA user_version = 2`, `journal_mode = delete`) with zero table, column, index, or trigger changes from v1.0.2:

- `sources`, `categories`, `subcategories` (`fixed_price_cents`, `additional_wallet_id`, `comment_hint`, preserved `group_name`).
- `wallets` (capability flags, `role`, `opening_balance_cents`).
- `income`, `expenses`, `debt_repayments`, `transfers`.
- `category_budgets` and `subcategory_budgets`.
- `recurring_transactions`.
- `app_settings` keys:
  - `language`: `"en"` | `"el"` (OS-detected on first run; `"el"` preserved for legacy databases/backups lacking the key).
  - `currency`: `"EUR"` (default) | `"USD"` | `"GBP"`.
  - `theme`: `"dark"` | `"light"`.
  - `initial_tab`: default `"dashboard"`.
  - `auto_backup`, `backup_retention` (`1–365`), `backup_dir` (`""` = `<data_dir>/backups`).
  - `onboarding_done`: `"false"` (default) | `"true"`.
  - `warn_negative_balance`, `sidebar_collapsed`.
  - `last_expense_wallet`, `last_expense_category`, `last_expense_subcategory`, `last_income_wallet`, `last_income_source`.

---

## 4. UI / UX & Quality Guards

- **Account Types & Taxonomy Management:** Settings presents 3 clear account types with live descriptions and collapsed-by-default flags; *Income* and *Expenses* forms use single **Manage…** buttons opening modal `ManageSourcesDialog` / `ManageCategoriesDialog`.
- **Sortable History, Context Menus & Undo-First Deletes:** `HistoryTree` and `DebtView` support clickable column sorting (`▲`/`▼`), right-click themed `tk.Menu` popups, bottom hint labels, whole-result-set comment-column visibility, and immediate transaction deletions backed by 8-second Undo toasts.
- **Inline Validation & Empty States:** `FormError` shows validation failures inline on Income/Expense/Transfer forms; Overview, Income, and Expenses display actionable empty-state CTAs when no accounts, sources, or categories exist.
- **Automated Quality Guards:**
  - `test_v110_schema_frozen.py`: locks tables, columns, indexes, triggers, `user_version`, and `journal_mode`.
  - `test_v110_layering.py`: AST guard forbidding `app.db` access anywhere under `view/`.
  - `test_v110_contrast.py`: verifies WCAG AA contrast ratios across all theme token pairs in Dark & Light modes.
  - `test_i18n.py`: AST guards for key existence, placeholder parity, zero Greek literals in runtime code and logs, plus `BilingualLayoutOverlapTests` across all tabs and dialogs in `el`/`en` (`EUR` & `USD`) at `1400×900` and `1000×720`.
  - `test_v110_docs.py` & `test_installer.py`: verify version sync (`1.1.0`), installer AppData safety, and README image-link integrity.

---

## 5. Known Limitations & Deferred v2.0.0 Items

- **Debt-source wallet balance display:** A debt-source wallet tile can show a negative balance that does not recover after debt repayments (semantics deferred to v2.0.0).
- **Surplus semantics:** Overpayment surplus on debt repayments is not counted in *Net available* (deferred to v2.0.0).
- **Schema v3 items deferred to v2.0.0:** Entity archiving (accounts/categories/sources), enforced foreign keys, versioned migration framework, and Trends/Net-Available semantic unification.
- **Packaging & platforms:** `installer/FinanceTracker.iss` targets Windows (`x64compatible`) via Inno Setup 6; Linux users run from source or package with `./build.sh`; macOS is not supported. User wallet PNG icons in `wallet_icons/` remain independent of SQLite `.db` backups.
