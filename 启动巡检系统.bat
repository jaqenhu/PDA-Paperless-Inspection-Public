@echo off
rem Start the inspection system with the project virtual environment.
setlocal
cd /d "%~dp0" || exit /b 1
".venv\Scripts\python.exe" -X utf8 windows_service.py start
if errorlevel 1 (
    if not defined INSPECTION_NO_PAUSE pause
    exit /b 1
)
exit /b 0
