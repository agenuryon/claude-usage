@echo off
setlocal EnableDelayedExpansion
title Claude Usage - build
cd /d "%~dp0"
set VERSION=1.0.0

echo.
echo === Claude Usage: preparando o build ===
echo.

REM 1) Acha um Python compativel (3.12, 3.13 ou 3.11). Versoes mais novas ainda nao
REM    tem o pythonnet, que o painel precisa, entao o build falharia.
set PYV=
for %%v in (3.12 3.13 3.11) do (
  if not defined PYV (
    py -%%v -c "import sys" >nul 2>&1 && set PYV=%%v
  )
)

if not defined PYV (
  echo Nao achei o Python 3.12 instalado. Instalando agora...
  py install 3.12 >nul 2>&1
  py -3.12 -c "import sys" >nul 2>&1 && set PYV=3.12
)
if not defined PYV (
  winget install -e --id Python.Python.3.12 --scope user --accept-package-agreements --accept-source-agreements
  py -3.12 -c "import sys" >nul 2>&1 && set PYV=3.12
)
if not defined PYV (
  echo.
  echo [ERRO] Preciso do Python 3.12. Baixe em:
  echo   https://www.python.org/downloads/release/python-31210/
  echo Instale, feche esta janela e rode o build.bat de novo.
  goto :erro
)
echo Usando Python %PYV%

REM 2) Ambiente isolado so para o app (nao mexe no seu Python)
if not exist ".venv\Scripts\python.exe" (
  py -%PYV% -m venv .venv || goto :erro
)
set PY=.venv\Scripts\python.exe

echo.
echo === Instalando dependencias ===
%PY% -m pip install --upgrade pip >nul
%PY% -m pip install -r requirements.txt pyinstaller || goto :erro

echo.
echo === Gerando o ClaudeUsage.exe ===
taskkill /IM ClaudeUsage.exe /F >nul 2>&1
%PY% -m PyInstaller --noconfirm --onefile --noconsole --name ClaudeUsage ^
  --icon assets\icon.ico --add-data "ui;ui" --add-data "assets;assets" claude_usage.py || goto :erro

if not exist "dist\ClaudeUsage.exe" goto :erro

REM 3) Instalador (opcional, se o Inno Setup 6 estiver instalado)
set ISCC="%ProgramFiles(x86)%\Inno Setup 6\ISCC.exe"
if exist %ISCC% (
  echo.
  echo === Gerando o instalador ===
  %ISCC% /Q /DMyAppVersion=%VERSION% installer\ClaudeUsage.iss || goto :erro
)

echo.
echo ============================================================
echo  PRONTO!
echo  App:        %~dp0dist\ClaudeUsage.exe
if exist "dist\ClaudeUsage-Setup-%VERSION%.exe" echo  Instalador: %~dp0dist\ClaudeUsage-Setup-%VERSION%.exe
echo.
echo  Vou abrir o app agora. O icone aparece perto do relogio.
echo  Se nao aparecer, clique na setinha ^^ ao lado do relogio.
echo ============================================================
start "" "dist\ClaudeUsage.exe"
explorer "dist"
pause
exit /b 0

:erro
echo.
echo ============================================================
echo  Algo deu errado. Tire um print desta janela (role para cima
echo  ate a primeira mensagem vermelha/ERROR) e mande para o Claude.
echo ============================================================
pause
exit /b 1
