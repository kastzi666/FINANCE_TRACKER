# Contributing to Finance Tracker

Thank you for your interest in contributing to Finance Tracker! This guide covers local setup, running the test suite, and the architectural rules that keep the codebase reliable and maintainable.

## Development Setup

### Prerequisites
- **Python 3.12+**
- On Debian/Ubuntu Linux: `sudo apt install python3-tk python3-venv`
- Supported platforms: **Windows 10+** and **Linux** (macOS is not currently supported).

### Create a Virtual Environment
```powershell
# Windows (PowerShell)
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

```bash
# Linux (Bash)
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

## Running the Test Suite

All tests run against temporary or in-memory SQLite databases and **never** read or modify your real user data directory (`%APPDATA%\FinanceTracker\` or `~/.local/share/FinanceTracker/`).

```powershell
# Windows — full suite
.\.venv\Scripts\python.exe -m unittest discover -s tests -t .

# Run a single test module while iterating
.\.venv\Scripts\python.exe -m unittest tests.test_controller
```

```bash
# Linux — full suite
./.venv/bin/python -m unittest discover -s tests -t .
```

**Test expectations:**
- Pull requests must pass with **0 failures, 0 errors, and 0 skipped** tests on a machine with a display.
- Keep headless logic tests Tk-free where possible.
- Never leave disabled tests (e.g., early `return` at the start of a test method) or noisy `print()` output in tests.
- Never access `%APPDATA%\FinanceTracker\` or `~/.local/share/FinanceTracker/` from any test.

## Architecture & Coding Rules

1. **Strict Layering (`view/` → `controller/` → `model/` & `services/`):**
   - Views must **never** access `app.db` directly (enforced by `tests/test_v110_layering.py`). All reads and writes go through controllers returning `Result`.
   - Controllers must **never** import `tkinter` or `customtkinter` and must not open raw `sqlite3.connect` bypassing `model/database.py`.
   - Keep `services/i18n.py`, `services/currency.py`, `services/diagnostics.py`, `services/starter_packs.py`, `services/startup_check.py`, `services/single_instance.py`, and `view/icons.py` strictly Tk-free.

2. **English Code & Bilingual UI:**
   - Write all code identifiers, comments, docstrings, log messages, and developer documentation in **English**.
   - Never hardcode user-visible strings in `view/` or `controller/`. Add every UI string in **both** Greek (`el`) and English (`en`) under `services/locale/` with identical placeholders, and register new modules in `services/locale/__init__.py` and `MIGRATED_MODULES` in `tests/test_i18n.py`.

3. **Theming & Contrast:**
   - Never hardcode hex colors or font tuples in views. Use tokens from `view/theme.py` only.
   - Verify WCAG AA contrast (≥ 4.5:1 for normal text) in both Dark and Light modes (`tests/test_v110_contrast.py`) and zero layout overlaps/clipping at `1400×900` and `1000×720` in both `el` and `en` (`tests/test_i18n.py`).

4. **Data Safety & Schema Discipline:**
   - Store and compute all monetary values as **integer cents**; format only at the UI/export edge via `services.currency.format_money()` / `format_eur()`.
   - Dates are stored as ISO `YYYY-MM-DD` and displayed as `DD/MM/YYYY`.
   - Never modify the SQLite schema without a versioned (`PRAGMA user_version`), additive, idempotent migration preceded by an automatic `pre-schema` backup.
   - Do not add new third-party dependencies to `requirements.txt` without prior discussion.
