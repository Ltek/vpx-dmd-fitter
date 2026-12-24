@echo off
rem Runs the app in this console window, showing what it prints (to troubleshoot).
set "FITTER_CONSOLE=1"
call "%~dp0run_fitter.bat" %*
