# Dois projetos (pdfcraft + standalone .exe) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Separar o repo em `pdfcraft/` (app atual) e `standalone/` (mesmo fluxo sem PdfCraft, entregue como `AssinadorPDF.exe`) e renomear o projeto para `assinador_pdf_python`.

**Architecture:** O app atual é movido sem mudanças. O standalone é uma cópia de `assinador_pdfcraft.py` em que a classe `PdfCraftMcp` dá lugar a funções locais de motor: PyMuPDF para desenhar as páginas, pyHanko para assinar com PKCS#12 e validar. O motor fica no topo de `assinador_pdf.py` e o `selftest.py` testa essas funções sem abrir a interface.

**Tech Stack:** Python 3 + tkinter, pymupdf, pyhanko (que traz cryptography), PyInstaller.

**Spec:** `docs/superpowers/specs/2026-11-27-dois-projetos-design.md`

## Global Constraints

- A senha do `.pfx` nunca vai para disco: nem config, nem log, nem arquivo temporário.
- O PDF original nunca é alterado. A saída é `<nome>_assinado.pdf`, com a mesma regra de `_output_path` do app atual.
- No standalone, só `.pfx/.p12`. Nada de repositório do Windows nem PKCS#11.
- O código de `pdfcraft/assinador_pdfcraft.py` e do `.bat` não muda: só `git mv`.
- As marcas seguem o formato do app atual: `{"page": n, "rect": [x0, y0, x1, y1]}`, com página contada a partir de 1 e coordenadas em pt com origem no topo.
- As preferências do standalone ficam em `%APPDATA%\AssinadorPDF\config.json`.
- `.bat` em CRLF (o `.gitattributes` já cuida disso) e redirecionamentos com `>nul`.

## Review Focus

- **`.pfx` com senha errada:** o motor levanta uma exceção com mensagem legível, sem gravar nada, e a interface limpa o campo de senha. É testado em `test_senha_errada` (Task 2).
- **Página com `/Rotate` ou MediaBox que não começa em (0,0):** o retângulo assinado tem que cair onde o usuário marcou. Use `page.rect` / `transformation_matrix` do PyMuPDF para converter e teste com uma página rotacionada em `test_pagina_rotacionada` (Task 2).
- **PDF de entrada que já tem assinatura:** a assinatura nova é incremental e não invalida a anterior. É testado em `test_pdf_ja_assinado` (Task 2).
- **Nomes de campo:** dois campos de assinatura nunca podem ter o mesmo nome (use `Assinatura<N>` com N livre), nem num PDF que já veio assinado. É coberto por `test_pdf_ja_assinado`.
- **Saída que já existe ou está aberta em outro programa:** quem resolve é o `_output_path` (incrementa o sufixo). Se a escrita falhar, a interface mostra o erro e o original fica intacto. A conferência é manual (Task 3).

---

### Task 1: Mover o app atual para `pdfcraft/` e ajustar a raiz

**Files:**
- Move: `assinador_pdfcraft.py`, `Assinar PDF.bat`, `README.md` → `pdfcraft/`
- Create: `README.md` (raiz)
- Modify: `.gitignore`

- [ ] **Step 1:** `git mv` dos três arquivos para `pdfcraft/`. O `.bat` usa `%~dp0`, então continua funcionando.
- [ ] **Step 2:** Criar o `README.md` da raiz com duas seções curtas: **pdfcraft/** (precisa do PdfCraft; aceita repositório do Windows e A3) e **standalone/** (`AssinadorPDF.exe`; só `.pfx/.p12`; não precisa de Python nem de PdfCraft). Cada seção aponta para o README da pasta.
- [ ] **Step 3:** Acrescentar `standalone/build/`, `standalone/dist/`, `standalone/.venv/` e `*.spec` ao `.gitignore`.
- [ ] **Step 4: Verificar.** Rode `py -c "import ast,io;ast.parse(io.open('pdfcraft/assinador_pdfcraft.py',encoding='utf-8').read())"` e `git status`. Esperado: o parse não dá erro e o status mostra 3 renames, sem mudança de conteúdo.
- [ ] **Step 5: Commit** com a mensagem `Move app PdfCraft para pdfcraft/`.

### Task 2: Motor do standalone (desenhar, assinar, validar) + selftest

**Files:**
- Create: `standalone/assinador_pdf.py` (nesta task, só o bloco de motor, mais `main()` com guard)
- Create: `standalone/selftest.py`
- Create: `standalone/requirements.txt`, com `pymupdf`, `pyhanko` e `pyinstaller`

**Interfaces (Produces), usadas pela Task 3:**
- `page_count(path: str) -> int`
- `page_size_pt(path: str, page: int) -> tuple[float, float]`: largura e altura visíveis, com a rotação já aplicada
- `render_png(path: str, page: int, dpi: float) -> bytes`: PNG para `tk.PhotoImage(data=...)`
- `sign_marks(src: str, out: str, marks: list[dict], pfx: str, password: str, reason: str = "", location: str = "", show_reason_location: bool = True, progress=None) -> int`: assina as marcas em ordem de página. Cada assinatura é incremental sobre a anterior e vai para `out`. `progress(i, total)` é opcional. Devolve quantas assinou. Erro levanta `SignError(str)`, e senha errada vira `SignError` com "senha" na mensagem.
- `verify(path: str) -> list[dict]`: devolve um item `{"field": str, "signer": str, "intact": bool, "valid": bool}` por assinatura.
- `class SignError(Exception)`

**Notas de implementação:**
- **Página:** a página do app conta a partir de 1, e o `on_page` do pyHanko a partir de 0.
- **Coordenadas:** o retângulo vem com origem no topo, no espaço da página visível. Converta para o espaço do PDF (origem embaixo, sem rotação) com `fitz.Rect(rect) * page.derotation_matrix` e depois `y' = mediabox.height - y`, somando o deslocamento do mediabox. Normalize para `(x0, y0, x1, y1)` com x0 < x1 e y0 < y1.
- **Assinatura:** carregue o certificado com `signers.SimpleSigner.load_pkcs12(pfx, password.encode())`. Se devolver `None` ou levantar exceção, gere `SignError("Senha do certificado incorreta ou arquivo .pfx inválido")`.
- **Escrita:** cada marca abre o arquivo atual com `IncrementalPdfFileWriter` e cria o campo com `fields.SigFieldSpec(name, on_page, box)`. Assine com `signers.PdfSigner(PdfSignatureMetadata(field_name=name, reason=..., location=..., subfilter=PADES), signer, stamp_style=TextStampStyle(stamp_text=...))`. Escreva num `BytesIO` e só grave em `out` no fim de todas as marcas, para que o original nunca seja tocado e não sobre arquivo pela metade.
- **Texto do carimbo:** `"Assinado digitalmente por %(signer)s\nData: %(ts)s"`, mais `"\nMotivo: <reason>"` e `"\nLocal: <location>"` quando houver valor e `show_reason_location` for verdadeiro.
- **`verify`:** use `validation.validate_pdf_signature(sig, ValidationContext(allow_fetching=False))` e leia `status.intact` e `status.valid`. Não use `trusted`/`bottom_line`, porque a cadeia ICP-Brasil não está disponível.

- [ ] **Step 1: Escrever `standalone/selftest.py`**, que roda com `python selftest.py` e usa só asserts, sem pytest. Ele gera em `tempfile.mkdtemp()` um `.pfx` autoassinado (`cryptography`, `pkcs12.serialize_key_and_certificates`, senha `"teste123"`) e um PDF A4 de 2 páginas (PyMuPDF), e roda estes testes:

```python
def test_duas_marcas():
    n = sign_marks(pdf, out, [{"page": 1, "rect": [50, 50, 250, 110]},
                              {"page": 2, "rect": [300, 700, 500, 760]}], pfx, "teste123", reason="Teste")
    assert n == 2
    sigs = verify(out)
    assert len(sigs) == 2 and all(s["intact"] and s["valid"] for s in sigs)
    assert open(pdf, "rb").read() == original_bytes   # original intacto

def test_senha_errada():
    try:
        sign_marks(pdf, out2, [{"page": 1, "rect": [50, 50, 250, 110]}], pfx, "errada")
        assert False
    except SignError as e:
        assert "senha" in str(e).lower()
    assert not os.path.exists(out2)

def test_pdf_ja_assinado():
    sign_marks(out, out3, [{"page": 1, "rect": [300, 50, 500, 110]}], pfx, "teste123")
    sigs = verify(out3)
    assert len(sigs) == 3 and all(s["intact"] and s["valid"] for s in sigs)
    assert len({s["field"] for s in sigs}) == 3

def test_pagina_rotacionada():
    # PDF de 1 página com set_rotation(90); marca no canto superior esquerdo visível
    sign_marks(rot_pdf, rot_out, [{"page": 1, "rect": [20, 20, 220, 80]}], pfx, "teste123")
    # retângulo do widget de assinatura em coordenadas visíveis (annot.rect * page.rotation_matrix)
    r = widget_rect_visivel(rot_out)          # helper do selftest
    assert all(abs(a - b) <= 1 for a, b in zip(r, (20, 20, 220, 80)))
```

Ao terminar, imprime `OK 4 testes`.

- [ ] **Step 2:** Criar o venv e instalar: `py -m venv standalone\.venv && standalone\.venv\Scripts\pip install -r standalone\requirements.txt`. Esperado: termina sem erro. Se o Python 3.14 falhar, use `py -3.13 -m venv`.
- [ ] **Step 3: Rodar e ver falhar.** `standalone\.venv\Scripts\python standalone\selftest.py` deve falhar com ImportError ou nome indefinido.
- [ ] **Step 4:** Implementar as funções da seção Interfaces em `standalone/assinador_pdf.py`.
- [ ] **Step 5: Rodar e ver passar.** `standalone\.venv\Scripts\python standalone\selftest.py` deve imprimir `OK 4 testes`.
- [ ] **Step 6: Commit** com a mensagem `Standalone: motor PyMuPDF + pyHanko com selftest`.

### Task 3: Interface do standalone

**Files:**
- Modify: `standalone/assinador_pdf.py` (acrescenta `App` e `main`)

**Interfaces (Consumes):** as funções da Task 2.

- [ ] **Step 1:** Copiar para `assinador_pdf.py` as classes `App`, `load_cfg`, `save_cfg` e `main` de `pdfcraft/assinador_pdfcraft.py` e fazer estas mudanças:
  - Constantes: `APP = "Assinador PDF"` e `CFG_DIR = %APPDATA%\AssinadorPDF`.
  - Sem `find_cli`, `PdfCraftMcp`, `McpError` nem `self.mcp`. Também sem `view_doc`: o estado do documento passa a ser só `self.pdf_path` e `self.pages = page_count(path)`.
  - `render` usa `tk.PhotoImage(data=render_png(self.pdf_path, self.page, dpi))`. O cálculo do `base_dpi` passa a usar `page_size_pt(path, 1)` no lugar da sonda de 36 dpi.
  - Certificado: sai o combobox do repositório do Windows. Fica um rótulo com o `.pfx` atual, o botão "Escolher .pfx..." e o campo de senha. O caminho é salvo em `cfg["pfx"]`, a senha não.
  - `sign` / `_sign_worker`: chamam `sign_marks(...)` em thread e passam `progress` pela `ui_queue`, como hoje. Depois rodam `verify(out)`. `_sign_done` marca como inválida a assinatura com `not (intact and valid)` e, em `SignError` com "senha", limpa `var_pwd`.
  - O resto (marcação, zoom, lista, `_output_path`, abrir o resultado) fica igual.
- [ ] **Step 2: Verificar.** Rode o selftest de novo (deve dar `OK 4 testes`) e `standalone\.venv\Scripts\python -c "import sys;sys.path.insert(0,'standalone');import assinador_pdf"` (sem erro e sem abrir janela).
- [ ] **Step 3: Verificação manual.** Abra `standalone\.venv\Scripts\pythonw standalone\assinador_pdf.py <um PDF>`, escolha o `.pfx` de teste gerado pelo selftest (guarde uma cópia dele fora do temp), marque 2 locais em páginas diferentes e assine. Esperado: mensagem "2 assinatura(s) aplicada(s)", sem aviso de inválida, e o PDF abre com os 2 carimbos onde foram marcados. Tente também senha errada (o campo é limpo) e uma saída aberta em outro programa (aparece erro e o original fica intacto).
- [ ] **Step 4: Commit** com a mensagem `Standalone: interface tkinter`.

### Task 4: Build do `.exe` e README do standalone

**Files:**
- Create: `standalone/build.bat`, `standalone/README.md`

- [ ] **Step 1:** Escrever o `standalone/build.bat` em CRLF. Ele faz `cd /d "%~dp0"`, cria `.venv` se não existir (`py -m venv .venv`), instala `requirements.txt` e roda `.venv\Scripts\pyinstaller --noconfirm --onefile --windowed --name AssinadorPDF --collect-all pyhanko --collect-all pyhanko_certvalidator assinador_pdf.py`. Se o exe não abrir por falta de módulo, acrescente as `--collect-*` / `--hidden-import` necessárias. Se algum passo falhar, termina com `pause` e `exit /b 1`.
- [ ] **Step 2: Rodar o build.** `standalone\build.bat`. Esperado: `standalone\dist\AssinadorPDF.exe` existe.
- [ ] **Step 3: Verificar o exe.** Abra `standalone\dist\AssinadorPDF.exe <um PDF>` e repita o roteiro do Step 3 da Task 3 com o exe. Esperado: o mesmo resultado, sem janela de console.
- [ ] **Step 4:** Escrever o `standalone/README.md` com o que faz, o requisito (só Windows, nada para instalar), o uso (dois cliques ou arrastar o PDF sobre o exe), "só .pfx/.p12" e a explicação de que a conferência verifica integridade, não a cadeia ICP-Brasil. Inclua como gerar o exe (`build.bat`) e como testar (`selftest.py`).
- [ ] **Step 5: Commit** com a mensagem `Standalone: build do exe e README`. O `dist/` não entra no commit.

### Task 5: Renomear para `assinador_pdf_python`

**Files:**
- Modify: `README.md` (raiz, se citar o nome antigo)
- Vault: hub do projeto em `C:\SegundoCerebro\Projetos\...`

- [ ] **Step 1: Confirmar com o usuário antes**, porque é uma ação externa. Depois rode `gh repo rename assinador_pdf_python --yes` e `git remote set-url origin https://github.com/vnmartinez/assinador_pdf_python.git`.
- [ ] **Step 2: Verificar.** `git remote get-url origin` mostra a URL nova e `git ls-remote origin` responde.
- [ ] **Step 3:** Atualizar o hub no vault: título, `repositório:`, `localização: C:\Fontes\assinador_pdf_python`, contexto rápido (dois projetos), mapa do código e `commit_base:`. Suba com `vault-sync.ps1 push -Message "assinador_pdf_python: dois projetos"`.
- [ ] **Step 4:** Commit e push da branch, conforme o usuário decidir no fechamento.
- [ ] **Step 5:** Avisar o usuário para renomear a pasta `C:\Fontes\assinador_python_pdfcraft` → `C:\Fontes\assinador_pdf_python` depois de fechar a sessão.
