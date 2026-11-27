@echo off
rem Gera dist\AssinadorPDF.exe (um arquivo so). Precisa do Python 3 so na maquina que gera.
cd /d "%~dp0"
if not exist .venv\Scripts\python.exe (
  py -m venv .venv || goto :erro
)
.venv\Scripts\python -m pip install -q -r requirements.txt || goto :erro
.venv\Scripts\pyinstaller --noconfirm --onefile --windowed --name AssinadorPDF --collect-all pyhanko --collect-all pyhanko_certvalidator assinador_pdf.py || goto :erro
echo.
echo Pronto: %~dp0dist\AssinadorPDF.exe
exit /b 0
:erro
echo Falhou ao gerar o exe.
pause
exit /b 1
