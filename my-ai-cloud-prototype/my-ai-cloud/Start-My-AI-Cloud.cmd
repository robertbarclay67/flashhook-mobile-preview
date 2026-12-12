@echo off
cd /d "%~dp0"
where python >nul 2>nul
if errorlevel 1 goto use_py
python server.py %*
goto done
:use_py
py -3 server.py %*
:done
pause
