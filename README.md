# Finance Tracker

A fast, offline-first personal finance desktop application built with **Python 3.12**, **CustomTkinter**, **SQLite**, **Matplotlib**, **openpyxl**, and **Pillow**.

Finance Tracker lets you manage accounts, income, expenses, transfers, internal debt/savings repayments, monthly category & subcategory budgets, and recurring transactions—with **bilingual English / Greek UI** and **Dark / Light themes**. No accounts, categories, or personal data are hardcoded: everything lives locally in your own SQLite database.

---

## Highlights

- **Bilingual UI (English & Greek):** Switch live between **English** and **Ελληνικά** in *Settings* without restarting. New installations default to English; existing databases seamlessly preserve their language.
- **Dark & Light Themes:** Live theme switching with crisp, Pillow-rendered icons (compatible across Windows and Linux/Tk 8.6 without colored-emoji glitches).
- **Flexible Money Accounts:** Track bank accounts, cash, cards, vouchers/tracking-only wallets (excluded from net available), or an internal debt/savings reserve source—each with opening balance, balance adjustment, and optional custom PNG icons.
- **Three Expense Modes:** Variable amount (`free`), `fixed` unit price × quantity (historical expenses retain their unit-price snapshot), and split `double` allocation across a secondary account.
- **Overview & 14-Day Upcoming Projection:** Current month totals, net available balance, account cards, latest transactions, **Upcoming (14 days)** recurring schedule with projected net available balance, and category budget mini-bars.
- **5-Tab Statistics Suite:** *Chart* (category donut), *Breakdown* (searchable/filterable subcategory table), *Trends* (interactive cumulative balance chart), *Comparison* (Month A vs. Month B table & grouped bar chart), and *Budgets* (monthly category/subcategory progress).
- **Safe Data Management:** Automatic & manual SQLite backups with one-click restore, 3-step **CSV Import Wizard** with duplicate detection and atomic `pre-import` backup, multi-sheet **Excel (`.xlsx`) Export**, and 8-second **Undo** toasts on record deletion.
- **Keyboard-First Workflow:** Collapsible sidebar with a clickable icon rail, `Ctrl+N` quick expense entry with remembered last-used defaults, `Ctrl+R` row duplication across all history views, and full shortcut parity on both English and Greek keyboard layouts.

---

## Installation

### Option 1 — Windows Installer (Recommended for Windows users)

1. Download and run **`FinanceTracker-Setup.exe`** (**v1.0.0**).
2. The installer performs a **per-user installation** by default (no Administrator privileges required) under `%LOCALAPPDATA%\Programs\FinanceTracker` and creates a Start Menu shortcut (plus an optional Desktop shortcut).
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

A fresh database starts completely clean—without predefined accounts, sources, or categories:

1. **Create Accounts:** Go to **Settings → Money accounts**, pick an account preset (*Standard*, *Tracking only (excluded from net)*, *Debt source (savings)*, or *Custom*), set an optional opening balance, and click **Save account**.
2. **Add Income Sources:** Open **Income** and click **`+`** next to *Source* to add sources (e.g., *Salary*, *Freelance*).
3. **Add Expense Categories & Subcategories:** Open **Expenses** and click **`+`** next to *Category* and *Subcategory*. Edit any subcategory (`✎`) to configure a fixed unit price, an additional allocation account, or a comment hint.
4. **Set Budgets & Recurring Rules (Optional):** In **Settings**, expand **Category budgets** to define monthly limits per category or subcategory, and add weekly/monthly rules under **Recurring transactions**.

---

## Keyboard Shortcuts

Press **`F1`** or **`Ctrl+/`** anywhere in the app to view the live shortcuts reference. All `Ctrl+<letter>` shortcuts work identically when an English or Greek keyboard layout is active, and never interfere with standard text-editing shortcuts (`Ctrl+C`, `Ctrl+V`, `Ctrl+X`, `Ctrl+A`, `Ctrl+Z`).

| Shortcut | Action |
|---|---|
| `Ctrl+1` … `Ctrl+7` | Switch directly between the 7 sidebar tabs (*Overview* → *Settings*) |
| `Ctrl+N` | **Quick new expense:** switches to *Expenses*, restores last-used account/category/subcategory, and focuses Amount |
| `Ctrl+B` | Expand / collapse the sidebar into the clickable icon rail |
| `Ctrl+S` / `Ctrl+Enter` | Save the active form (in *Settings*, saves the focused card with unsaved changes) |
| `Esc` | Close the topmost open dialog; otherwise cancel editing / clear the active form |
| `Ctrl+F` | Focus the search box in the current tab |
| `Enter` / `Delete` / `Ctrl+R` | Edit / Delete / Duplicate (`⧉`) the selected history row (when a history table has focus) |
| `Ctrl+E` | Export current view to Excel (from *Overview* / *Settings*: full multi-sheet export) |
| `Ctrl+Shift+B` | Open the Backups dialog |
| `F1` / `Ctrl+/` | Open / close the Keyboard Shortcuts dialog |

---

## CSV Import & Excel Export

### 3-Step CSV Import (**Settings → Data → Import CSV…**)
- Automatically detects encoding (`UTF-8`, `UTF-8 BOM`, `Windows-1253`) and delimiter (`;`, `,`, or tab).
- Accepts dates in `DD/MM/YYYY`, `DD/MM/YY`, `YYYY-MM-DD`, or `DD.MM.YYYY`, and amounts with `.` or `,` decimal separators, thousands separators, and optional `€`.
- **Step 1 (Columns):** Auto-guesses mappings from either English or Greek headers.
- **Step 2 (Unknown values):** Resolves each unique unknown source, category, or subcategory once (*Create new* or map to an existing item). Accounts are never auto-created—unknown account names must be mapped to an existing account or their rows are flagged as errors.
- **Step 3 (Preview & Atomic Apply):** Paginated row-by-row preview (`✓` Valid, `⚠` Duplicate, `✕` Error). Duplicates (matching date + amount + account + source/subcategory in the DB or file) are unchecked by default and can be toggled individually. Creates an automatic `pre-import` backup and writes everything in a single SQLite transaction.

### Excel Export (`.xlsx`)
- **Full Export** (sidebar button or `Ctrl+E` on *Overview* / *Settings*): writes formatted sheets for **History**, **Transfers**, and **Accounts** in the active UI language.
- **Filtered / Period Export** (*Income*, *Expenses*, *Transfers*, *Debt*, and *Statistics*): exports all rows matching the currently applied filters across all pages.

---

## Data Storage & Backups

Runtime user data is stored outside the application directory:

- **Windows:** `%APPDATA%\FinanceTracker\finance.db`
- **Linux:** `~/.local/share/FinanceTracker/finance.db`
- **Backups:** `<data_dir>/backups/` (automatic daily backup on exit with configurable retention, manual backups, plus automatic `pre-schema`, `pre-import`, and `before-restore` safety snapshots)
- **Logs:** `<data_dir>/logs/app.log` (rotating file log)
- **Custom Wallet Icons:** `<data_dir>/wallet_icons/<wallet_id>.png` (optional bundled fallback icons can also be placed in `assets/wallets/<normalized_name>.png`)

All monetary values are stored in SQLite as **integer euro cents** to eliminate floating-point rounding drift. Schema upgrades are strictly additive, idempotent, and preceded by an automatic `pre-schema` backup.

---

## Running Tests & Building Distributables

### Run the Unit Test Suite
All **562** passing tests (`0` skipped) run against temporary synthetic SQLite databases and never touch your user data directory:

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
- `dev_tools/local_profile_migration.py`: explicit CLI-only migration tool (`--db`, `--config`, `--apply`; dry-run by default) for converting legacy pre-wallet database codes via a user-supplied JSON mapping.
