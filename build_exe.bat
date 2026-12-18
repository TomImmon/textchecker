@echo off
rem Baut dist\TextChecker\TextChecker.exe (Ordner-Variante, startet schneller als --onefile).
cd /d "%~dp0"
".venv\Scripts\python.exe" -m pip install pyinstaller || goto :error
".venv\Scripts\python.exe" -m PyInstaller --noconfirm --clean --windowed --name TextChecker ^
    --add-data "textchecker\default_config;textchecker\default_config" ^
    --collect-submodules textchecker.tasks ^
    textchecker\__main__.py || goto :error
xcopy /E /I /Y plugins dist\TextChecker\plugins >nul
echo.
echo Fertig: dist\TextChecker\TextChecker.exe
echo Konfiguration wird beim ersten Start in dist\TextChecker\config angelegt.
exit /b 0
:error
echo Build fehlgeschlagen.
pause
