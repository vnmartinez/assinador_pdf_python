@echo off
rem Abre o Assinador PDF. Arraste um PDF sobre este arquivo para abri-lo direto.

rem Valida o PdfCraft (mesmos locais que find_cli no script).
set "CLI="
for %%P in ("%LOCALAPPDATA%\Programs\ArtCraft\PdfCraft" "%ProgramFiles%\ArtCraft\PdfCraft" "%ProgramFiles(x86)%\ArtCraft\PdfCraft") do if exist "%%~P\pdfcraft-cli.exe" set "CLI=1"
if not defined CLI where pdfcraft-cli >nul 2>nul && set "CLI=1"
if not defined CLI (
  echo PdfCraft nao encontrado: pdfcraft-cli.exe nao esta instalado.
  echo Instale o PdfCraft e rode este arquivo de novo.
  pause
  exit /b 1
)

where pyw >nul 2>nul && (start "" pyw "%~dp0assinador_pdfcraft.py" %* & exit /b)
where pythonw >nul 2>nul && (start "" pythonw "%~dp0assinador_pdfcraft.py" %* & exit /b)
echo Python nao encontrado. Instale em https://www.python.org/downloads/ (marque "Add python.exe to PATH").
pause
