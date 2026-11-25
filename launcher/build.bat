@echo off
rem WAT Pro launcher build: dist\launcher\launcher.exe
rem (goes to <install root>\launcher\, the program to <install root>\app\).
rem Uses launcher\venv (create it with launcher\install.bat). Runs from the
rem repository root: launcher.spec also packs src\translations, src\resources
rem and the shared project window from src\.
rem
rem Update key: if release_keys\release_public.key exists, it is baked into
rem the exe (launcher\_release_key.py), so this launcher accepts updates
rem signed with that key. Without it the build works, but refuses updates.
rem
rem Deliberately NOT adding C:\qt6install\bin to PATH (as build.bat of the
rem program does): the launcher uses the stock PyQt6 Qt from its venv.
setlocal
cd /d "%~dp0.."

if not exist "launcher\venv\Scripts\python.exe" (
    echo launcher\venv not found - run launcher\install.bat first
    exit /b 1
)
set PY=launcher\venv\Scripts\python.exe

if exist "release_keys\release_public.key" (
    set /p PUBKEY=<"release_keys\release_public.key"
    call :writekey
) else (
    echo == No release_keys\release_public.key: building without an update key
)

echo == PyInstaller: launcher
"%PY%" -m PyInstaller --noconfirm --clean --workpath build\launcher-work launcher.spec
if errorlevel 1 goto fail

if not exist "dist\launcher\launcher.exe" goto fail
echo.
echo Done: dist\launcher\launcher.exe
exit /b 0

:writekey
echo PUBLIC_KEY_HEX = "%PUBKEY%">launcher\_release_key.py
echo == Update key baked in: %PUBKEY%
exit /b 0

:fail
echo.
echo FAILED - see the messages above.
exit /b 1
