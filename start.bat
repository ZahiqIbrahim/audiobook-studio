@echo off
cd /d "%~dp0app" || exit /b 1
if exist "..\.venv\Scripts\python.exe" (
    "..\.venv\Scripts\python.exe" interface.py
) else (
    python interface.py
)
if errorlevel 1 pause
