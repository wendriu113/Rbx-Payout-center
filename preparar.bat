@echo off
setlocal
cd /d "%~dp0" || exit /b 1
set "venv_python=.venv\Scripts\python.exe"
set "PIP_DISABLE_PIP_VERSION_CHECK=1"
set "PIP_NO_INPUT=1"

if not exist "requirements.txt" (
    echo Nao encontrei requirements.txt na pasta do projeto.
    exit /b 1
)

if not exist "%venv_python%" (
    echo Preparando o ambiente Python na pasta .venv...
    python -c "import sys; sys.exit(not ((3, 11) <= sys.version_info < (4,)))" >nul 2>&1
    if not errorlevel 1 (
        python -m venv .venv
    ) else (
        py -3 -c "import sys; sys.exit(sys.version_info < (3, 11))" >nul 2>&1
        if errorlevel 1 goto :sem_python
        py -3 -m venv .venv
    )
    if errorlevel 1 goto :falha
)

"%venv_python%" -c "import sys; sys.exit(not ((3, 11) <= sys.version_info < (4,)))" >nul 2>&1
if errorlevel 1 (
    echo O Python da pasta .venv esta indisponivel ou incompativel.
    echo Renomeie a pasta .venv para preservar o ambiente antigo e tente novamente.
    exit /b 1
)

"%venv_python%" -c "import pip" >nul 2>&1
if errorlevel 1 (
    "%venv_python%" -m ensurepip
    if errorlevel 1 goto :falha
)

rem Sem --upgrade, o pip reutiliza os pacotes que ja atendem aos requisitos.
echo Verificando dependencias e instalando o que faltar...
"%venv_python%" -m pip install --quiet -r requirements.txt
if errorlevel 1 goto :falha
exit /b 0

:sem_python
echo Instale o Python 3.11 ou superior da serie 3 e execute novamente.
echo https://www.python.org/downloads/windows/
exit /b 1

:falha
echo Nao foi possivel preparar o ambiente. Confira o erro acima e sua conexao.
exit /b 1
