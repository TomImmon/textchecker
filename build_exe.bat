@echo off
rem Baut die Standalone-App als EINE Datei: dist\TextChecker.exe und dist\TextChecker-<version>-win64.zip
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
    python -m venv .venv || goto :error
    ".venv\Scripts\python.exe" -m pip install -r requirements.txt || goto :error
)
".venv\Scripts\python.exe" -m pip install -q "pyinstaller>=6.16" || goto :error
".venv\Scripts\python.exe" tools\build_exe.py || goto :error
exit /b 0
:error
echo Build fehlgeschlagen.
pause
exit /b 1
