# Assinador PDF (PdfCraft)

Abre um PDF, deixa marcar com o mouse um ou mais locais (em qualquer página) e aplica uma assinatura digital visível em cada um, usando o servidor MCP do PdfCraft (`pdfcraft-cli mcp`).

- Certificado do repositório do Windows (A1 ou token A3) ou arquivo `.pfx`/`.p12`.
- A senha do `.pfx` fica só na memória até fechar o programa; nunca é gravada em disco.
- O original não é alterado: o resultado sai como `<nome>_assinado.pdf`.

## Requisitos

- Windows
- Python 3 com tkinter (padrão do instalador do python.org)
- PdfCraft instalado (traz o `pdfcraft-cli.exe`)

Só biblioteca padrão; nada para instalar com pip.

## Uso

Dê dois cliques em `Assinar PDF.bat` ou arraste um PDF sobre ele. O `.bat` confere se o PdfCraft está instalado antes de abrir.

1. Escolha o certificado (ou "Escolher .pfx..." e digite a senha).
2. Arraste na página para marcar cada local; clique direito num retângulo remove.
3. Clique em **ASSINAR**.

As preferências ficam em `%APPDATA%\AssinadorPdfCraft\config.json`.
