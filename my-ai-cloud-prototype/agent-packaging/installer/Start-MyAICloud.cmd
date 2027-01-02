@echo off
setlocal
cd /d "%~dp0" || exit /b 1
echo My AI Cloud v0.5.9 - fresh-install preview
echo This setup may install Python, Git and official Tailscale with your permission.
if exist "%LOCALAPPDATA%\Programs\Python\Python312\python.exe" goto localpython
where py.exe >nul 2>nul
if not errorlevel 1 (
  py -3.12 -c "import tkinter" >nul 2>nul
  if not errorlevel 1 goto launcher
)
where winget.exe >nul 2>nul
if errorlevel 1 (
  echo Windows App Installer / WinGet is required. Enable it, then rerun this setup.
  goto finish
)
choice /C YN /M "Install Python 3.12 using Windows Package Manager"
if errorlevel 2 goto finish
winget install --id Python.Python.3.12 --exact --source winget --accept-package-agreements --accept-source-agreements
if errorlevel 1 goto finish
if exist "%LOCALAPPDATA%\Programs\Python\Python312\python.exe" goto localpython
if exist "%ProgramFiles%\Python312\python.exe" goto systempython
where py.exe >nul 2>nul
if not errorlevel 1 goto launcher
echo Python installed. Close and reopen this setup to refresh the Windows path.
goto finish
:localpython
"%LOCALAPPDATA%\Programs\Python\Python312\python.exe" -E -s -B bootstrap.py
goto finish
:systempython
"%ProgramFiles%\Python312\python.exe" -E -s -B bootstrap.py
goto finish
:launcher
py -3.12 -E -s -B bootstrap.py
:finish
pause
