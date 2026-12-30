@echo off
setlocal
call "%~dp0preparar.bat"
if errorlevel 1 (
    pause
    exit /b 1
)
"%~dp0.venv\Scripts\python.exe" -B -X utf8 -u "%~dp0painel.py"
set "resultado=%errorlevel%"
if not "%resultado%"=="0" pause
exit /b %resultado%
