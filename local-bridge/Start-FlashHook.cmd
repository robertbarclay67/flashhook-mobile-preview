@echo off
cd /d "%~dp0"
where python >nul 2>nul
if errorlevel 1 goto use_py
python bridge.py
goto done
:use_py
where py >nul 2>nul
if errorlevel 1 goto missing
py -3 bridge.py
goto done
:missing
echo Python 3.11 or newer is required. Install Python, then launch again.
:done
pause
