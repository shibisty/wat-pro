@echo off
rem Runs the launcher from the checkout (no build needed), with launcher\venv
rem (create it with launcher\install.bat). The launcher is a package next to
rem src\, so it starts from the repository root: python -m launcher.
rem Projects it opens run with the program's venv (venv\ at the root).
setlocal
cd /d "%~dp0.."
if not exist "launcher\venv\Scripts\python.exe" (
    echo launcher\venv not found - run launcher\install.bat first
    exit /b 1
)
"launcher\venv\Scripts\python.exe" -m launcher %*
