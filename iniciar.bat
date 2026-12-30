@echo off
setlocal
call "%~dp0preparar.bat"
if errorlevel 1 (
    pause
    exit /b 1
)
"%~dp0.venv\Scripts\python.exe" -B -X utf8 -u "%~dp0main.py" "%~1"
set "resultado=%errorlevel%"
echo.
pause
exit /b %resultado%
