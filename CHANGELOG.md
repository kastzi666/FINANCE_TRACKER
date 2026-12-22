# Changelog

All notable changes to **Finance Tracker** are documented in this file.
The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and this project adheres to [Semantic Versioning](https://semver.org/).

## [1.1.0] - 2026-12-22

Zero database schema changes (`PRAGMA user_version` remains `2`); fully backward-compatible with v1.0.2 databases and backups.

### Added
- **Currency selection (`EUR`, `USD`, `GBP`):** Display-only currency setting (`app_settings.currency`) applied across all views, `EuroEntry` prefix/suffix symbols, charts, and Excel exports, with central formatting in `services/currency.py` and multi-symbol input/CSV parsing.
- **Startup integrity check & in-app recovery:** Read-only `PRAGMA quick_check` before opening the database (`services/startup_check.py`). Corrupt databases are quarantined (`finance.corrupt-YYYYmmdd-HHMMSS.db`, never deleted) with a plain-Tk recovery dialog offering restore from verified backups, browse for a `.db` file, start fresh, or quit.
- **Startup automatic backup:** Creates a daily auto-backup on launch when enabled, user data exists, and the latest auto-backup is older than 24 hours.
- **Custom backup folder & restore from any file:** New `app_settings.backup_dir` setting with writability validation and safe fallback to the default folder; Backups dialog adds *Restore from file…* and *Change folder…* / *Use default folder*.
- **Single-instance lock & SQLite busy timeout:** OS-level `app.lock` (`services/single_instance.py`, bypassed with `FT_ALLOW_MULTI=1`) and `timeout=15` s (`PRAGMA busy_timeout = 15000`) on database connections.
- **Recurring generation startup notice:** One-time info toast after launch when due recurring rules generate transactions.
- **Taxonomy management dialogs:** Dedicated modal *Manage categories* and *Manage income sources* dialogs (`view/widgets/taxonomy_dialog.py`) replacing inline `+`/`✎`/`✕` clutter in the Income and Expenses forms.
- **Sortable history tables & right-click context menus:** Clickable column headers with `▲`/`▼` indicators across Income, Expenses, Transfers, and Debt (persisted across pagination/refreshes and honoured by filtered Excel exports), themed right-click row menus, and a concise keyboard/mouse hint bar beneath each table.
- **Inline form validation:** `Result.validation` flag and `FormError` widget show validation errors inline in Income, Expense, and Transfer forms without modal popups (system/DB errors still open modals).
- **Clickable Overview rows:** Clicking any row in *Recent transactions* navigates directly to the corresponding tab and highlights the entry.
- **First-run OS language detection, empty-state CTAs, and 3-step Onboarding Wizard:** Detects Greek/English OS locale on first launch (`services.i18n.detect_os_language`), adds actionable empty-state cards/hints, and launches an idempotent 3-step setup wizard (`OnboardingWizard`, `controller/onboarding_controller.py`, `services/starter_packs.py`, `app_settings.onboarding_done`) reopenable from *Settings → Data*.
- **About & Diagnostics dialog:** New modal dialog (`view/widgets/about_dialog.py`) and Tk-free report builder (`services/diagnostics.py`) displaying versions, storage paths (with home directory masked as `~`), and table row counts—never user names, amounts, or comments—with *Copy diagnostics*, *Open data folder*, and *Open log folder* actions.
- **Single source of truth for version:** `services/app_info.py` (`APP_NAME`, `__version__`) verified against `installer/FinanceTracker.iss` by `tests/test_installer.py`.
- **WCAG AA contrast tokens & automated guards:** Added `ON_ACCENT`, `ON_DANGER`, `ON_WARNING`, `DANGER_SOLID`, and `DANGER_SOLID_HOVER` tokens in `view/theme.py`, verified by `tests/test_v110_contrast.py`, alongside schema-freeze (`tests/test_v110_schema_frozen.py`) and AST view-layering (`tests/test_v110_layering.py`) tests.

### Changed
- **Account types UX:** Wallet editor presents 3 clear account types (*Regular account*, *Tracking only (excluded from net)*, *Credit / debt source*) with dynamic plain-language descriptions and a collapsed-by-default *Advanced (individual flags)* section; legacy custom flag combinations remain supported without data loss.
- **Undo-first transaction deletions:** Deleting income, expense, transfer, or debt-repayment records executes immediately with the 8-second Undo toast (while retaining negative-balance/surplus confirmations and modal confirmations for non-undoable taxonomy/account/rule/backup deletions).
- **Performance & layering:** Moved Overview *Latest transactions* merge/sort into a single bounded SQL query (`Database.get_latest_transactions`), eliminated duplicate `stats.get_dashboard` queries per refresh, removed all direct `app.db` access from `view/`, and routed `ImportController` through public `Database` APIs.
- **Responsive `MiniBars` & stable comment-column visibility:** Category budget bars guarantee at least 60 px progress width at `1000×720`; Transfers and Debt repayments compute comment-column visibility across the entire filtered result set rather than the current page.
- **English logs & diagnostics:** Translated remaining runtime log and developer diagnostic strings to English and tightened `tests/test_i18n.py` AST checks to forbid Greek literals in runtime logging calls.

### Fixed
- Guarded `delete_category`, `delete_subcategory`, and `delete_source` against deleting items referenced by active or paused recurring rules.
- Preserved stored `subcategories.group_name` values when editing subcategory properties from the UI.
- Fixed Greek terminology inconsistencies (`rec.msg_updated` typo, unified «Λογαριασμός» export header with legacy «Μέθοδος» CSV import alias preserved, aligned Greek/English placeholders, and removed stray English word in `db.err_surplus_debt`).

### Removed
- Removed unused `group_name` input field from `EditSubcategoryDialog` (database column retained for compatibility).
- Removed 6 disabled (early-`return`) legacy ticket tests, orphaned `ExpenseController.set_unit_prices`, unused dead methods verified unreferenced across runtime and tests, and personal legacy migration scripts from the public tree.

## [1.0.2] - 2026-04-01

Baseline public release with bilingual English/Greek UI, Dark/Light themes, SQLite schema v2, 5-tab Statistics suite, budgets, recurring rules with 14-day projection, 3-step CSV import wizard, multi-sheet Excel export, and Windows Inno Setup 6 installer.
