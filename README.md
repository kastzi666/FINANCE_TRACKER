# Finance Tracker

![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)
![Python 3.12](https://img.shields.io/badge/python-3.12-3776AB.svg)
![Platform: Windows | Linux](https://img.shields.io/badge/platform-Windows%20%7C%20Linux-lightgrey.svg)

A fast, offline-first personal finance desktop application built with **Python 3.12**, **CustomTkinter**, **SQLite**, **Matplotlib**, **openpyxl**, and **Pillow**.

Finance Tracker lets you manage accounts, income, expenses, transfers, internal debt/savings repayments, monthly category & subcategory budgets, and recurring transactions—with **bilingual English / Greek UI**, **Dark / Light themes**, and **EUR / USD / GBP display currency**. No accounts, categories, or personal data are hardcoded: everything lives locally in your own SQLite database.

<!--
## Screenshots

Place screenshots under `docs/screenshots/` (see `docs/screenshots/README.md` for filenames) and uncomment this block:

![Overview (Dark)](docs/screenshots/overview-dark.png)
![Overview (Light)](docs/screenshots/overview-light.png)
![Expenses](docs/screenshots/expenses.png)
![Statistics](docs/screenshots/statistics.png)
![Settings — Money accounts](docs/screenshots/settings-accounts.png)
![Initial setup wizard](docs/screenshots/onboarding.png)
-->

---

## Highlights

- **Bilingual UI (English & Greek):** Detects your OS language on first run and lets you switch live between **English** and **Ελληνικά** in *Settings* without restarting. Existing databases preserve their stored language.
- **Currency Selection (`EUR`, `USD`, `GBP`):** Display-only currency symbol applied consistently across all views, amount entries, charts, and Excel exports (no exchange-rate conversion; changes the display symbol across historical records).
- **First-Run Onboarding & Starter Packs:** A 3-step setup wizard helps new users pick language/currency, create starter accounts with optional opening balances, and optionally load a bilingual expense category pack (*Essential household* or *Minimal*) plus starter income sources. Reopenable anytime from *Settings → Data*.
- **Dark & Light Themes:** Live theme switching with WCAG AA contrast tokens and crisp, Pillow-rendered icons (compatible across Windows and Linux/Tk 8.6).
- **Clear Account Types:** Choose between *Regular account*, *Tracking only (excluded from net)*, or *Credit / debt source* with plain-language descriptions and collapsed-by-default advanced flags, opening balances, balance adjustment, and optional custom PNG icons.
- **Overview & 14-Day Upcoming Projection:** Current month totals, net available balance, clickable *Recent transactions* rows (jump straight to the record's tab), **Upcoming (14 days)** recurring schedule with projected net available balance, and responsive category budget mini-bars.
- **Sortable History & Fast Workflow:** Click any column header to sort (`▲`/`▼`) across *Income*, *Expenses*, *Transfers*, and *Debt* (honoured by filtered Excel exports), right-click any row for a themed context menu, inline form validation without modal interruptions, immediate delete with an 8-second **Undo** toast, `Ctrl+N` quick expense entry, and full shortcut parity on English & Greek keyboard layouts.
- **5-Tab Statistics Suite:** *Chart* (category donut), *Breakdown* (searchable/filterable subcategory table), *Trends* (interactive cumulative balance chart), *Comparison* (Month A vs. Month B table & grouped bar chart), and *Budgets* (monthly category/subcategory progress).
- **Data Safety, Recovery & Diagnostics:** Single-instance lock (`app.lock`), startup SQLite integrity check with quarantine-and-recovery dialog (corrupt files are renamed, never deleted), automatic startup (when >24 h old) and exit backups, configurable backup folder, restore from any `.db` file, 3-step **CSV Import Wizard**, multi-sheet **Excel (`.xlsx`) Export**, and a privacy-safe **About / Diagnostics** dialog.

---

## Key Concepts

- **Account types:**
  - **Regular account:** Counts toward *Net available*; receives income, pays expenses, and can repay debt.
  - **Tracking only (excluded from net):** Tracks its own balance (e.g., savings reserve or meal vouchers) without counting toward *Net available*.
  - **Credit / debt source:** Expenses paid from this account accumulate into the debt balance and are repaid from other accounts.
- **Net available:** The sum of balances of all accounts marked as *Included in net available*, minus any outstanding debt balance.
- **Categories, subcategories & fixed-price items:** Every expense belongs to a category and subcategory (managed via the *Manage…* dialogs on the *Income* and *Expenses* tabs). Subcategories default to variable amounts, or can be configured with a **fixed unit price** (multiplied by quantity; historical expenses retain their unit-price snapshot), a secondary split-payment wallet, or a comment hint.
- **Recurring transactions & 14-day projection:** Weekly or monthly rules generate due transactions automatically at startup (with an info toast when entries are created) or on demand in *Settings*. The Overview *Upcoming (14 days)* card projects upcoming rules onto your current *Net available* balance.
- **Budgets:** Optional monthly spending limits per category and/or subcategory, shown as progress bars on the Overview dashboard and in *Statistics → Budgets*.
- **Debt tab / debt-source account:** Tracks expenses made on a *Credit / debt source* account alongside repayments from regular accounts. *(Note: this is an advanced feature currently under review for v2.0.0; see Roadmap below.)*

---

## Installation

Supported platforms: **Windows 10+** and **Linux** (Debian/Ubuntu/Mint). **macOS is not supported.**

### Option 1 — Windows Installer (Recommended for Windows users)

1. Download **`FinanceTracker-Setup.exe`** (**v1.1.0**) from the [GitHub Releases](https://github.com/kastzi666/FINANCE_TRACKER/releases) page.
2. Run the installer. It performs a **per-user installation** by default (no Administrator privileges required) under `%LOCALAPPDATA%\Programs\FinanceTracker` and creates a Start Menu shortcut (plus an optional Desktop shortcut).
3. Your personal database, backups, logs, and custom wallet icons are stored separately in `%APPDATA%\FinanceTracker\` and are **never modified or deleted** during upgrades or uninstallation.

> **Note:** Because the installer is unsigned, Windows SmartScreen may show a warning on first run—click **More info → Run anyway** to proceed.

### Option 2 — Run from Source (Windows & Linux)

**Prerequisites:** Python **3.12+** (on Debian/Ubuntu Linux, ensure `python3-tk` and `python3-venv` are installed: `sudo apt install python3-tk python3-venv`).

#### Windows (PowerShell)
```powershell
git clone https://github.com/kastzi666/FINANCE_TRACKER.git
cd FINANCE_TRACKER
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
python main.py
```

#### Linux (Bash)
```bash
git clone https://github.com/kastzi666/FINANCE_TRACKER.git
cd FINANCE_TRACKER
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
python main.py
```

> **HiDPI tip (Linux):** You can override UI scaling via `FT_UI_SCALE=1.25 python main.py`.

---

## Getting Started (First Launch)

On a fresh database, the **3-step Initial Setup Wizard** opens automatically:

1. **Preferences:** Choose your UI language (*English* / *Ελληνικά*) and display currency (`€`, `$`, `£`).
2. **Accounts:** Select suggested accounts (*Bank account*, *Cash*, *Savings*), customize names, and optionally enter opening balances.
3. **Categories & sources:** Choose an expense category pack (*Essential household*, *Minimal*, or *None*) and optional starter income sources.

You can also skip the wizard and configure everything manually—actionable empty-state buttons guide you directly to *Settings → Money accounts* or the **Manage…** dialogs for income sources and expense categories. The setup wizard can be re-run safely anytime from **Settings → Data → Run setup wizard…** (existing items are skipped).

---

## Keyboard Shortcuts & History Interaction

Press **`F1`** or **`Ctrl+/`** anywhere in the app to view the live shortcuts reference. All `Ctrl+<letter>` shortcuts work identically when an English or Greek keyboard layout is active, and never interfere with standard text-editing shortcuts (`Ctrl+C`, `Ctrl+V`, `Ctrl+X`, `Ctrl+A`, `Ctrl+Z`).

| Shortcut / Action | Behaviour |
|---|---|
| `Ctrl+1` … `Ctrl+7` | Switch directly between the 7 sidebar tabs (*Overview* → *Settings*) |
| `Ctrl+N` | **Quick new expense:** switches to *Expenses*, restores last-used account/category/subcategory, and focuses Amount |
| `Ctrl+B` | Expand / collapse the sidebar into the clickable icon rail |
| `Ctrl+S` / `Ctrl+Enter` | Save the active form (in *Settings*, saves the focused card with unsaved changes) |
| `Esc` | Close the topmost open dialog; otherwise cancel editing / clear the active form |
| `Ctrl+F` | Focus the search box in the current tab |
| `Click column header` | Sort history ascending / descending (`▲` / `▼`); persists across pages and filtered exports |
| `Right-click row` | Open themed context menu (*Edit*, *Duplicate*, *Delete*) |
| `Enter` / `Delete` / `Ctrl+R` | Edit / Delete (immediate with 8 s **Undo** toast) / Duplicate (`⧉`) the selected history row |
| `Ctrl+E` | Export current view to Excel (from *Overview* / *Settings*: full multi-sheet export) |
| `Ctrl+Shift+B` | Open the Backups dialog |
| `F1` / `Ctrl+/` | Open / close the Keyboard Shortcuts dialog |

---

## CSV Import & Excel Export

### 3-Step CSV Import (**Settings → Data → Import from CSV…**)
- Automatically detects encoding (`UTF-8`, `UTF-8 BOM`, `Windows-1253`) and delimiter (`;`, `,`, or tab).
- Accepts dates in `DD/MM/YYYY`, `DD/MM/YY`, `YYYY-MM-DD`, or `DD.MM.YYYY`, and amounts with `.` or `,` decimal separators, thousands separators, and optional `€`, `$`, or `£`.
- **Step 1 (Columns):** Auto-guesses mappings from either English or Greek headers (including the legacy Greek «Μέθοδος» alias).
- **Step 2 (Unknown values):** Resolves each unique unknown source, category, or subcategory once (*Create new* or map to an existing item). Accounts are never auto-created—unknown account names must be mapped to an existing account or their rows are flagged as errors.
- **Step 3 (Preview & Atomic Apply):** Paginated row-by-row preview (`✓` Valid, `⚠` Duplicate, `✕` Error). Duplicates are unchecked by default and can be toggled individually. Creates an automatic `pre-import` backup and writes everything in a single SQLite transaction.

### Excel Export (`.xlsx`)
- **Full Export** (sidebar button or `Ctrl+E` on *Overview* / *Settings*): writes formatted sheets for **History**, **Transfers**, and **Accounts** in the active UI language and active currency format.
- **Filtered / Period Export** (*Income*, *Expenses*, *Transfers*, *Debt*, and *Statistics*): exports all rows matching the currently applied filters and active sort order across all pages.

---

## Data Storage, Backups & Recovery

Runtime user data is stored outside the application directory:

- **Windows:** `%APPDATA%\FinanceTracker\finance.db`
- **Linux:** `~/.local/share/FinanceTracker/finance.db`
- **Backups:** `<data_dir>/backups/` by default (configurable in the Backups dialog via *Change folder…*). Includes automatic startup (when >24 h old and data exists) and exit backups with configurable retention (`1–365`), manual backups (last 10), and `pre-schema`, `pre-import`, and `before-restore` safety snapshots (last 3 per kind). You can also restore from any `.db` file on disk.
- **Integrity Check & Recovery:** Before opening `finance.db`, Finance Tracker runs a read-only `PRAGMA quick_check`. If corruption is detected, a recovery dialog lets you restore a verified backup, pick a `.db` file, or start fresh—quarantining the corrupt file (`finance.corrupt-YYYYmmdd-HHMMSS.db`) instead of deleting it.
- **Logs:** `<data_dir>/logs/app.log` (rotating file log; accessible via **Settings → Data → About / Diagnostics…**).
- **Custom Wallet Icons:** `<data_dir>/wallet_icons/<wallet_id>.png` (optional bundled fallback icons can also be placed in `assets/wallets/<normalized_name>.png`).

All monetary values are stored in SQLite as **integer cents** to eliminate floating-point rounding drift. Schema upgrades are strictly additive, idempotent, and preceded by an automatic `pre-schema` backup.

---

## Roadmap

Planned for **v2.0.0**:
- Archiving accounts, categories, subcategories, and income sources without losing historical records.
- Schema v3 with enforced foreign keys and a versioned migration framework.
- Refined debt / liability model (resolving debt-source wallet negative balance display and surplus semantics).
- Unified Trends / Net-Available balance-history calculations.

---

## Running Tests & Building Distributables

### Run the Unit Test Suite
All **656** passing tests (`0` failures, `0` skipped) run against temporary synthetic SQLite databases and never touch your user data directory:

```powershell
# Windows
.\.venv\Scripts\python -m unittest discover -s tests -t .
```

```bash
# Linux
./.venv/bin/python -m unittest discover -s tests -t .
```

### Build Standalone Bundle (PyInstaller)
- **Windows:** `build.bat` → outputs `dist\FinanceTracker\FinanceTracker.exe`
- **Linux:** `./build.sh` → outputs `dist/FinanceTracker/FinanceTracker`

### Build Windows Setup Installer (Inno Setup 6)
Requires [Inno Setup 6](https://jrsoftware.org/isdl.php):

```powershell
installer\build_installer.bat
```

If `dist\FinanceTracker\FinanceTracker.exe` is not built yet, `build_installer.bat` invokes `build.bat` automatically and compiles **`installer\Output\FinanceTracker-Setup.exe`**.

---

## Developer Utilities (`dev_tools/`)

Standalone scripts under `dev_tools/` are excluded from the runtime application and PyInstaller builds:
- `dev_tools/check_db.py`: read-only SQLite diagnostics and CLI backup restore helper.
- `dev_tools/dialog_stress.py`: modal dialog & window-focus stress harness.

See [CONTRIBUTING.md](CONTRIBUTING.md) for development guidelines and [CHANGELOG.md](CHANGELOG.md) for release history.
