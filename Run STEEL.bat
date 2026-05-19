@echo off
REM ──────────────────────────────────────────────────────────────────────────────
REM STEEL launcher
REM
REM Double-click this file to run the editor on Windows.
REM Requires Python 3.10+ installed and on PATH (or via the "py" launcher).
REM On first run, installs Pillow automatically.
REM ──────────────────────────────────────────────────────────────────────────────

setlocal

REM Run from this .bat's own folder, regardless of where it's launched from
cd /d "%~dp0"

REM ── Locate Python ─────────────────────────────────────────────────────────────
set PYEXE=
where py >nul 2>nul
if %ERRORLEVEL%==0 (
    set PYEXE=py -3
    goto :found_python
)

where python >nul 2>nul
if %ERRORLEVEL%==0 (
    set PYEXE=python
    goto :found_python
)

echo.
echo  ERROR: Python was not found on this PC.
echo.
echo  Install Python 3.10 or newer from https://www.python.org/downloads/
echo  and make sure "Add Python to PATH" is checked during installation.
echo.
pause
exit /b 1

:found_python

REM ── First-run setup ───────────────────────────────────────────────────────────
REM If the marker file doesn't exist, install dependencies and create it.
if not exist ".steel_setup_done" (
    echo  First run detected -- installing required packages...
    echo.
    %PYEXE% -m pip install --upgrade pip --quiet
    %PYEXE% -m pip install Pillow --quiet
    if %ERRORLEVEL% neq 0 (
        echo.
        echo  WARNING: Pillow could not be installed. Texture previews will be
        echo  unavailable, but STEEL will still run.
        echo.
        pause
    ) else (
        echo  Setup complete.
        echo.
    )
    echo. > .steel_setup_done
)

REM ── Launch STEEL ──────────────────────────────────────────────────────────────
%PYEXE% STEEL.py

REM If the editor exited with an error, pause so the user can read the message.
if %ERRORLEVEL% neq 0 (
    echo.
    echo  STEEL exited with an error (code %ERRORLEVEL%^).
    pause
)

endlocal