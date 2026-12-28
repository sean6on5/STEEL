@echo off
REM Double-click to start, or drag a roster .db file onto this file to open it.
setlocal
set "PYTHONPATH=%~dp0"

where py >nul 2>nul
if %ERRORLEVEL%==0 (
    py -3 -m editor %1
    goto :done
)
where python >nul 2>nul
if %ERRORLEVEL%==0 (
    python -m editor %1
    goto :done
)
echo.
echo  Python was not found. Install Python 3.10 or newer from
echo  https://www.python.org/downloads/ and check "Add Python to PATH".
echo.

:done
if not %ERRORLEVEL%==0 pause
