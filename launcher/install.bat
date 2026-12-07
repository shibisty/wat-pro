@echo off
rem WAT Pro launcher: creates launcher\venv (if missing) and installs
rem launcher\requirements.txt into it. Run again any time to update.
rem Python: py -3.12 if the Python launcher has it, otherwise "python" from PATH.
setlocal
cd /d "%~dp0"

if exist "venv\Scripts\python.exe" goto install

where py >nul 2>nul && py -3.12 -c "import sys" >nul 2>nul
if not errorlevel 1 (
    echo == Creating venv with py -3.12
    py -3.12 -m venv venv
) else (
    echo == Creating venv with python from PATH
    python -m venv venv
)
if errorlevel 1 goto fail

:install
echo == Installing launcher dependencies
"venv\Scripts\python.exe" -m pip install --upgrade pip
if errorlevel 1 goto fail
"venv\Scripts\python.exe" -m pip install --upgrade -r requirements.txt
if errorlevel 1 goto fail

echo.
echo Done. Build the launcher with launcher\build.bat
exit /b 0

:fail
echo.
echo FAILED - see the messages above.
exit /b 1
