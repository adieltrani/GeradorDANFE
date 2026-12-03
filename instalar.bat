@echo off
title Gerador de DANFE - instalacao
cd /d "%~dp0"
echo.
echo Instalando dependencias do Gerador de DANFE...
echo.
where python >nul 2>nul
if errorlevel 1 (
  echo Python nao encontrado. Instale o Python 3.10+ em https://www.python.org/downloads/
  echo e marque a opcao "Add python.exe to PATH" durante a instalacao.
  pause
  exit /b 1
)
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
echo.
echo Pronto! Use executar.bat para abrir o sistema.
pause
