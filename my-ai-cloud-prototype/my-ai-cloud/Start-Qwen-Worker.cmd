@echo off
cd /d "%~dp0" || exit /b 1
python -E -s laptop.py
if errorlevel 1 pause
