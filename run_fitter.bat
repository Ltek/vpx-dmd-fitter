@echo off
setlocal
cd /d "%~dp0"
set "PYTHONUTF8=1"

rem With no options (or --ui) the app runs without a window, like the VPX Migration Wizard: the page in the browser is
rem the app, Stop on the page (or closing it) stops it, and what it prints goes to vpxfitter.log next to this file.
rem run_fitter_console.bat (or FITTER_CONSOLE=1) runs it in this window instead, to troubleshoot. Any other option
rem (--apply, --update, ...) runs in this window too.

rem An update the app downloaded (--update) is installed here, before Python starts, so nothing running is replaced.
rem The files it replaces are kept in _previous\last. This launcher itself is not replaced by an update.
if exist "_update\ready\vpx_dmd_fitter.py" (
    echo Installing the downloaded update...
    if not exist "_previous\last" mkdir "_previous\last"
    robocopy "." "_previous\last" *.py *.md /NFL /NDL /NJH /NJS /NP /R:2 /W:1 >nul
    robocopy "_update\ready" "." /E /XF run_fitter.bat /NFL /NDL /NJH /NJS /NP /R:2 /W:1 >nul
    if errorlevel 8 (
        echo The update could not be copied. The old version stays; the files are in _update\ready.
    ) else (
        rmdir /s /q "_update"
    )
)

set "HIDDEN="
if "%~1"=="" set "HIDDEN=1"
if /I "%~1"=="--ui" set "HIDDEN=1"
if "%FITTER_CONSOLE%"=="1" set "HIDDEN="

if exist "%~dp0python\python.exe" (
    if defined HIDDEN if exist "%~dp0python\pythonw.exe" (
        start "" /D "%~dp0." "%~dp0python\pythonw.exe" "%~dp0vpx_dmd_fitter.py" %*
        exit /b 0
    )
    "%~dp0python\python.exe" "%~dp0vpx_dmd_fitter.py" %*
    goto :done
)
where py >nul 2>nul
if not errorlevel 1 (
    if defined HIDDEN (
        where pyw >nul 2>nul && (start "" /D "%~dp0." pyw -3 "%~dp0vpx_dmd_fitter.py" %* & exit /b 0)
    )
    py -3 "%~dp0vpx_dmd_fitter.py" %*
    goto :done
)
where python >nul 2>nul
if not errorlevel 1 (
    if defined HIDDEN (
        where pythonw >nul 2>nul && (start "" /D "%~dp0." pythonw "%~dp0vpx_dmd_fitter.py" %* & exit /b 0)
    )
    python "%~dp0vpx_dmd_fitter.py" %*
    goto :done
)
echo Python 3.9 or newer was not found. Use the portable ZIP (it carries its own Python).
pause
exit /b 1

:done
if errorlevel 1 (
    echo.
    pause
)
