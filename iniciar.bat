@echo off
setlocal
set "python_exe=%~dp0.venv\Scripts\python.exe"
if not exist "%python_exe%" (
    echo Ambiente Python ausente. Na pasta do projeto, execute os dois comandos abaixo.
    echo python -m venv .venv
    echo .venv\Scripts\python.exe -m pip install -r requirements.txt
    pause
    exit /b 1
)
"%python_exe%" -X utf8 -u "%~dp0main.py" "%~1"
set "resultado=%errorlevel%"
echo.
pause
exit /b %resultado%
