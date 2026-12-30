@echo off
rem Request shutdown of the managed inspection process.
setlocal
cd /d "%~dp0" || exit /b 1
".venv\Scripts\python.exe" -X utf8 windows_service.py stop
if errorlevel 1 (
    if not defined INSPECTION_NO_PAUSE pause
    exit /b 1
)
exit /b 0
