# Assinador PDF (Python)

Dois apps que abrem um PDF, deixam marcar com o mouse um ou mais locais e aplicam uma assinatura digital visível (PAdES) em cada um. O original não é alterado: sai `<nome>_assinado.pdf`.

## [pdfcraft/](pdfcraft/README.md)

Usa o PdfCraft instalado (`pdfcraft-cli mcp`). Aceita certificado do repositório do Windows (A1 ou token A3) e `.pfx`/`.p12`. Precisa de Python 3 e do PdfCraft.

## [standalone/](standalone/README.md)

`AssinadorPDF.exe`, um arquivo só: não precisa de Python nem de PdfCraft. Aceita só certificado `.pfx`/`.p12`. **Download:** [Releases](https://github.com/vnmartinez/assinador_pdf_python/releases/latest).
