@echo off
setlocal
cd /d "%~dp0"
set "PYTHONUTF8=1"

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

if exist "%~dp0python\python.exe" (
    "%~dp0python\python.exe" "%~dp0vpx_dmd_fitter.py" %*
    goto :eof
)
where py >nul 2>nul
if not errorlevel 1 (
    py -3 "%~dp0vpx_dmd_fitter.py" %*
    goto :eof
)
where python >nul 2>nul
if not errorlevel 1 (
    python "%~dp0vpx_dmd_fitter.py" %*
    goto :eof
)
echo Python 3.9 or newer was not found. Use the portable ZIP (it carries its own Python).
exit /b 1
