@echo off
cd /d "%~dp0" || exit /b 1
python -E -s worker_launcher.py
if errorlevel 1 pause
