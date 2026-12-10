@echo off
REM Build FinanceTracker-Setup.exe using Inno Setup 6 (auto-invokes build.bat if dist bundle is missing).
REM Pass "rebuild" to force a fresh PyInstaller build first; pass "nopause" to skip interactive prompts.
setlocal
cd /d "%~dp0"

set "ROOT=%~dp0.."
set "DIST_EXE=%ROOT%\dist\FinanceTracker\FinanceTracker.exe"

if /i "%~1"=="rebuild" (
    echo [1/2] Rebuilding PyInstaller bundle...
    call "%ROOT%\build.bat" nopause
    if errorlevel 1 goto :fail
) else if not exist "%DIST_EXE%" (
    echo [1/2] PyInstaller bundle not found; running build.bat...
    call "%ROOT%\build.bat" nopause
    if errorlevel 1 goto :fail
)

if not exist "%DIST_EXE%" (
    echo ERROR: Expected "%DIST_EXE%" was not found.
    goto :fail
)

set "ISCC="
for %%P in (
    "ISCC.exe"
    "%ProgramFiles(x86)%\Inno Setup 6\ISCC.exe"
    "%ProgramFiles%\Inno Setup 6\ISCC.exe"
    "%LocalAppData%\Programs\Inno Setup 6\ISCC.exe"
) do (
    if not defined ISCC (
        where %%P >nul 2>nul && set "ISCC=%%~P"
        if not defined ISCC if exist "%%~P" set "ISCC=%%~P"
    )
)

if not defined ISCC (
    echo.
    echo ERROR: Inno Setup 6 compiler ^(ISCC.exe^) was not found.
    echo Install Inno Setup 6 from https://jrsoftware.org/isdl.php and re-run this script.
    goto :fail
)

echo [2/2] Compiling FinanceTracker-Setup.exe with Inno Setup...
"%ISCC%" "%~dp0FinanceTracker.iss"
if errorlevel 1 goto :fail

echo.
echo Done: installer\Output\FinanceTracker-Setup.exe
if /i not "%~1"=="nopause" if /i not "%~2"=="nopause" pause
exit /b 0

:fail
echo.
echo Installer build FAILED.
if /i not "%~1"=="nopause" if /i not "%~2"=="nopause" pause
exit /b 1
