@echo off
cd /d "%~dp0\.."
if exist ".venv\Scripts\python.exe" (
    ".venv\Scripts\python.exe" -m jarvis.cli
) else (
    python -m jarvis.cli
)
pause
