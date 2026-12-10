@echo off
REM Build standalone Windows bundle (dist\FinanceTracker\FinanceTracker.exe) via PyInstaller.
REM Pass "nopause" as %1 to suppress interactive prompts in automated pipelines.
setlocal
cd /d "%~dp0"

if not exist ".venv\Scripts\python.exe" (
    echo [1/3] Creating virtual environment...
    py -3.12 -m venv .venv 2>nul || python -m venv .venv
    if errorlevel 1 goto :fail
)

echo [2/3] Installing build requirements...
".venv\Scripts\python.exe" -m pip install --quiet --upgrade pip
".venv\Scripts\python.exe" -m pip install --quiet -r requirements-build.txt
if errorlevel 1 goto :fail

echo [3/3] Building FinanceTracker...
".venv\Scripts\python.exe" -m PyInstaller --noconfirm --clean FinanceTracker.spec
if errorlevel 1 goto :fail

echo.
echo Done: dist\FinanceTracker\FinanceTracker.exe
if /i not "%~1"=="nopause" pause
exit /b 0

:fail
echo.
echo Build FAILED.
if /i not "%~1"=="nopause" pause
exit /b 1