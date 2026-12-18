@echo off
cd /d "%~dp0V1.00\sidecar"

echo.
echo  Personal Coding Agent  (desktop app)
echo.

where python >nul 2>&1
if errorlevel 1 (
    echo  Python not found. Install from https://www.python.org/downloads/
    echo  Check "Add Python to PATH" during install.
    pause
    exit /b 1
)

if not exist "venv" (
    echo  Creating virtual environment...
    python -m venv venv
)

call venv\Scripts\activate.bat
if not exist "venv\Lib\site-packages\fastapi" (
    echo  Installing dependencies...
    pip install -r requirements.txt -q
)

echo  Launching app window (not a browser)...
start "" "%~dp0V1.00\sidecar\venv\Scripts\pythonw.exe" "%~dp0V1.00\sidecar\desktop.py"
timeout /t 2 /nobreak >nul
exit /b 0
