# Renomear para assinador_pdf_python e separar em dois projetos

## Intenção
O repositório passa a se chamar `assinador_pdf_python` e guarda dois apps de assinatura de PDF:
- **pdfcraft/**: o app atual, que depende do PdfCraft instalado.
- **standalone/**: o mesmo fluxo sem PdfCraft, entregue como um `.exe` que roda em máquina sem Python nem PdfCraft.

## Objetivos
- O standalone abre o PDF, deixa marcar um ou mais retângulos em qualquer página e aplica uma assinatura PAdES visível em cada um, usando certificado `.pfx/.p12`.
- Ele sai como `AssinadorPDF.exe` (um arquivo só) e aceita um PDF arrastado sobre o exe.
- O app pdfcraft continua funcionando como hoje.

## Fora do escopo
- O standalone não aceita repositório de certificados do Windows nem token A3/PKCS#11. Foi decisão do usuário: só `.pfx/.p12`.
- Não há interface compartilhada entre os dois projetos.
- Não há instalador nem assinatura de código do exe.

## Seria um fracasso se
- O app pdfcraft parar de funcionar ou mudar de comportamento.
- A senha do `.pfx` for gravada em disco.
- O PDF original for alterado.

## Abordagens consideradas
- **A. Duas cópias independentes (escolhida).** O standalone nasce de uma cópia de `assinador_pdfcraft.py`, com o motor trocado. O app que já funciona fica intocado e cada pasta é entregue sozinha. O custo é que uma melhoria na interface precisa ser feita duas vezes.
- **B. Interface comum com dois motores.** Evitaria a duplicação, mas exigiria refatorar o app que já funciona e prenderia os dois projetos a uma pasta comum. Descartada.

## Estrutura
```
assinador_pdf_python/
  README.md              o que cada projeto é e qual usar
  .gitignore             inclui standalone/build/, standalone/dist/, *.spec
  .gitattributes         *.bat em CRLF (já existe)
  pdfcraft/              assinador_pdfcraft.py, Assinar PDF.bat, README.md (movidos com git mv, sem mudança de código)
  standalone/
    assinador_pdf.py     app tkinter
    requirements.txt     pymupdf, pyhanko, pyinstaller
    build.bat            cria um venv, instala os requisitos e roda o PyInstaller --onefile --windowed → dist/AssinadorPDF.exe
    selftest.py          teste automático (abaixo)
    README.md
```

## Como funciona o standalone
- **Página na tela:** o PyMuPDF (`pymupdf`) desenha a página em PNG para o `tk.PhotoImage`, no lugar de `render_png_b64`.
- **Assinatura:** o pyHanko carrega o certificado com `SimpleSigner.load_pkcs12(pfx, senha)`. Para cada marca, ordenada por página, ele assina de forma incremental o resultado da anterior (`IncrementalPdfFileWriter`), num campo novo com `SigFieldSpec(on_page, box)`. O `box` vem do retângulo da marca convertido para a origem embaixo (`y' = altura_da_página - y`). Saída `<nome>_assinado.pdf`, como hoje.
- **Aparência:** `TextStampStyle` com "Assinado digitalmente por <nome>", "Data: <data/hora>" e, se o usuário quiser, "Motivo:" e "Local:", igual ao app atual.
- **Conferência depois de assinar:** valida cada assinatura com o pyHanko. Ela só é marcada como inválida se o conteúdo tiver sido alterado ou a criptografia não bater (`intact` e `valid`). A cadeia de confiança não entra na conferência, porque a raiz ICP-Brasil não vem no exe.
- **Interface:** a mesma do app atual, sem a lista de certificados do Windows. Há um botão para escolher o `.pfx` e um campo de senha que fica só na memória. Senha errada limpa o campo e mostra a mensagem, como hoje.
- **Preferências:** ficam em `%APPDATA%\AssinadorPDF\config.json`: caminho do `.pfx`, motivo, local e zoom. A senha nunca é gravada.

## Teste
O `selftest.py` gera um certificado autoassinado em `.pfx` temporário (com `cryptography`, que já vem com o pyHanko). Depois cria um PDF de 2 páginas, assina 2 marcas em páginas diferentes usando as mesmas funções do app e valida que as 2 assinaturas estão íntegras. O exe é conferido abrindo-o com um PDF.

## Renomeação (por último, depois de o código estar pronto)
1. `gh repo rename assinador_pdf_python`. O GitHub redireciona a URL antiga.
2. `git remote set-url origin` para a nova URL.
3. Atualizar o hub do projeto no vault: `repositório:`, `localização:`, título, contexto rápido e mapa do código.
4. O usuário renomeia a pasta local `C:\Fontes\assinador_python_pdfcraft` para `C:\Fontes\assinador_pdf_python` depois de fechar a sessão, porque ela está em uso.

## Fica a critério de quem implementar
- O layout exato do carimbo e o tamanho da fonte.
- Os parâmetros do PyInstaller necessários para empacotar PyMuPDF e pyHanko (hidden imports e dados).
- Se o Python 3.14 der problema com o PyInstaller, o `build.bat` pode usar outra versão pelo `py -3.x`.
