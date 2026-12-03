@echo off
title Gerador de DANFE - gerar executavel
cd /d "%~dp0"
python -m pip install pyinstaller
python -m PyInstaller --noconfirm --clean --windowed --name GeradorDANFE --icon "icone.ico" --add-data "icone.ico;." --add-data "icone.png;." --collect-all customtkinter --collect-all tkinterdnd2 --collect-submodules reportlab app.py
echo.
echo Executavel gerado em: dist\GeradorDANFE\GeradorDANFE.exe
pause
