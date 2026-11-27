# Assinador PDF (standalone)

Abre um PDF, deixa marcar com o mouse um ou mais locais (em qualquer página) e aplica uma assinatura digital visível (PAdES) em cada um, com certificado `.pfx`/`.p12`. Não precisa de PdfCraft nem de Python: é um `AssinadorPDF.exe` só.

- Só certificado em arquivo `.pfx`/`.p12`. Para usar o repositório do Windows ou um token A3, use o app de [`../pdfcraft`](../pdfcraft/README.md).
- A senha fica só na memória até fechar o programa e nunca é gravada em disco.
- O original não é alterado: o resultado sai como `<nome>_assinado.pdf`.
- A conferência depois de assinar checa se cada assinatura está íntegra e se a criptografia bate. Ela **não** confere a cadeia ICP-Brasil, que não vem no exe.

## Download

Baixe o `AssinadorPDF.exe` na página de [Releases](https://github.com/vnmartinez/assinador_pdf_python/releases/latest).

## Uso

Dê dois cliques em `AssinadorPDF.exe` ou arraste um PDF sobre ele.

1. Clique em "Escolher .pfx..." e digite a senha.
2. Arraste na página para marcar cada local. O clique com o botão direito num retângulo o remove.
3. Clique em **ASSINAR**.

As preferências ficam em `%APPDATA%\AssinadorPDF\config.json`.

## Gerar o exe

Rode `build.bat`. Ele cria `.venv`, instala `requirements.txt` e gera `dist\AssinadorPDF.exe`. Só a máquina que gera o exe precisa de Python 3.

## Testar

```
.venv\Scripts\python selftest.py
```

O teste gera um certificado de teste e assina e confere PDFs: duas marcas, senha errada, PDF que já veio assinado e página girada.

Limitação: em página com rotação (`/Rotate`), o carimbo vai para o lugar certo, mas o texto sai de lado.
