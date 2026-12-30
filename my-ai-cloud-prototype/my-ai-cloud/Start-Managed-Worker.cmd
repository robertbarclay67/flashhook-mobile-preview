@echo off
cd /d "%~dp0" || exit /b 1
start "" pythonw.exe -I -B "%~dp0agent_boot.py"
if errorlevel 1 pause
