@echo off
cd /d "%~dp0"
.venv\Scripts\python.exe -m PyInstaller desktop.spec --noconfirm
rmdir /s /q dist\desktop\config 2>nul
xcopy /e /i /y config dist\desktop\config >nul
rmdir /s /q dist\desktop\docs 2>nul
xcopy /e /i /y docs dist\desktop\docs >nul
if not exist "dist\data" mkdir dist\data
copy /y data\turning.db dist\data\turning.db >nul
echo.
echo Done: dist\desktop\desktop.exe
pause
