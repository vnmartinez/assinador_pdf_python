# -*- coding: utf-8 -*-
"""
Assinador PDF (standalone)
--------------------------
Abre um PDF, deixa marcar com o mouse um ou mais locais (em qualquer pagina)
e aplica uma assinatura digital visivel (PAdES) em cada local com um
certificado .pfx/.p12. Nao depende do PdfCraft: PyMuPDF desenha as paginas e
pyHanko assina e confere.

- A senha do .pfx fica so na memoria ate fechar o programa; nunca e gravada.
- O arquivo original nao e alterado: o resultado sai como <nome>_assinado.pdf.
"""
import io
import json
import os
import queue
import subprocess
import sys
import threading
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

import pymupdf as fitz
from pyhanko.pdf_utils.incremental_writer import IncrementalPdfFileWriter
from pyhanko.pdf_utils.reader import PdfFileReader
from pyhanko.sign import fields, signers
from pyhanko.sign.validation import validate_pdf_signature
from pyhanko.stamp import TextStampStyle
from pyhanko_certvalidator import ValidationContext

APP = "Assinador PDF"
PAD = 12                     # margem do desenho da pagina no canvas (px)
MIN_W_PT, MIN_H_PT = 30, 15  # tamanho minimo de um retangulo de assinatura (pt)
CFG_DIR = os.path.join(os.environ.get("APPDATA") or os.path.expanduser("~"), "AssinadorPDF")
CFG_FILE = os.path.join(CFG_DIR, "config.json")




# --------------------------------------------------------------------------- motor
class SignError(Exception):
    pass


def page_count(path):
    with fitz.open(path) as doc:
        return doc.page_count


def page_size_pt(path, page):
    with fitz.open(path) as doc:
        r = doc[page - 1].rect  # ja com a rotacao aplicada
        return r.width, r.height


def render_png(path, page, dpi):
    with fitz.open(path) as doc:
        z = dpi / 72.0  # sem arredondar o dpi: a interface usa a mesma escala para posicionar as marcas
        return doc[page - 1].get_pixmap(matrix=fitz.Matrix(z, z)).tobytes("png")


def _pdf_boxes(path, marks):
    """Converte as marcas (pt visiveis, origem no topo) para caixas no espaco do PDF."""
    out = []
    with fitz.open(path) as doc:
        for m in marks:
            p = doc[m["page"] - 1]
            # transformation_matrix perde o deslocamento quando ha /Rotate; converte a mao.
            # PyMuPDF: cropbox.x em espaco PDF, cropbox.y medido a partir do topo do MediaBox (pinado em requirements).
            c = (fitz.Rect(m["rect"]) * p.derotation_matrix).normalize()  # sem rotacao, relativo ao CropBox, y para baixo
            cb, top = p.cropbox, p.mediabox.y1
            box = (c.x0 + cb.x0, top - (c.y1 + cb.y0), c.x1 + cb.x0, top - (c.y0 + cb.y0))
            out.append((m["page"] - 1, box))
    return out


def sign_marks(src, out, marks, pfx, password, reason="", location="", show_reason_location=True, progress=None):
    """Assina cada marca (em ordem de pagina), incrementalmente, e grava em `out` so no fim. Devolve quantas."""
    try:
        signer = signers.SimpleSigner.load_pkcs12(pfx, passphrase=password.encode("utf-8"))
    except Exception:
        signer = None
    if signer is None:
        raise SignError("Senha do certificado incorreta ou arquivo .pfx inválido.")
    text = "Assinado digitalmente por %(signer)s\nData: %(ts)s"
    if show_reason_location and reason:
        text += "\nMotivo: " + reason.replace("%", "%%")
    if show_reason_location and location:
        text += "\nLocal: " + location.replace("%", "%%")
    style = TextStampStyle(stamp_text=text)
    marks = sorted(marks, key=lambda m: m["page"])
    boxes = _pdf_boxes(src, marks)
    with open(src, "rb") as f:
        data = f.read()
    try:
        for i, (on_page, box) in enumerate(boxes):
            if progress:
                progress(i + 1, len(boxes))
            w = IncrementalPdfFileWriter(io.BytesIO(data), strict=False)
            used = {name for name, _, _ in fields.enumerate_sig_fields(w.prev)}
            n = 1
            while "Assinatura%d" % n in used:
                n += 1
            name = "Assinatura%d" % n
            meta = signers.PdfSignatureMetadata(field_name=name, reason=reason or None,
                                                location=location or None,
                                                subfilter=fields.SigSeedSubFilter.PADES)
            pdf_signer = signers.PdfSigner(meta, signer, stamp_style=style,
                                           new_field_spec=fields.SigFieldSpec(name, on_page=on_page, box=box))
            buf = pdf_signer.sign_pdf(w, output=io.BytesIO())
            data = buf.getvalue()
    except SignError:
        raise
    except Exception as e:
        raise SignError("Falha ao assinar: %s" % e) from e
    with open(out, "wb") as f:
        f.write(data)
    return len(boxes)


def verify(path):
    """Uma entrada por assinatura: integridade e criptografia (sem cadeia de confianca)."""
    res = []
    with open(path, "rb") as f:
        reader = PdfFileReader(f, strict=False)
        for sig in reader.embedded_signatures:
            st = validate_pdf_signature(sig, ValidationContext(allow_fetching=False))
            res.append({"field": sig.field_name, "signer": st.signing_cert.subject.human_friendly,
                        "intact": bool(st.intact), "valid": bool(st.valid)})
    return res


# --------------------------------------------------------------------------- config
def load_cfg():
    try:
        with open(CFG_FILE, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {}


def save_cfg(cfg):
    cfg = {k: v for k, v in cfg.items() if k != "password"}  # senha nunca vai para o disco
    try:
        os.makedirs(CFG_DIR, exist_ok=True)
        with open(CFG_FILE, "w", encoding="utf-8") as f:
            json.dump(cfg, f, ensure_ascii=False, indent=2)
    except Exception:
        pass



# --------------------------------------------------------------------------- app
class App:
    def __init__(self, root, initial_pdf=None):
        self.root = root
        self.cfg = load_cfg()
        self.pdf_path = None
        self.pages = 0
        self.page = 1
        self.zoom = 1.0
        self.base_dpi = 96.0
        self.img = None          # PhotoImage atual (manter referencia)
        self.img_cache = {}
        self.marks = []          # [{"page": n, "rect": [x0, y0, x1, y1]}] em pt, origem no topo
        self.drag = None
        self.busy = False
        self.ui_queue = queue.Queue()  # mensagens da thread de assinatura -> interface

        root.title(APP)
        root.geometry(self.cfg.get("geometry", "1200x820"))
        root.protocol("WM_DELETE_WINDOW", self.on_close)
        self._build_ui()
        root.after(50, lambda: self._start(initial_pdf))
        root.after(100, self._poll_queue)

    # ---------------------------------------------------------------- UI
    def _build_ui(self):
        top = ttk.Frame(self.root, padding=(8, 6))
        top.pack(side=tk.TOP, fill=tk.X)
        ttk.Button(top, text="Abrir PDF...", command=self.open_dialog).pack(side=tk.LEFT)
        self.lbl_file = ttk.Label(top, text="Nenhum PDF aberto", width=50)
        self.lbl_file.pack(side=tk.LEFT, padx=8)
        ttk.Button(top, text="+", width=3, command=lambda: self.set_zoom(self.zoom * 1.2)).pack(side=tk.RIGHT)
        ttk.Button(top, text="-", width=3, command=lambda: self.set_zoom(self.zoom / 1.2)).pack(side=tk.RIGHT)
        ttk.Label(top, text="Zoom").pack(side=tk.RIGHT, padx=4)
        ttk.Button(top, text="▶", width=3, command=lambda: self.goto(self.page + 1)).pack(side=tk.RIGHT, padx=(0, 16))
        self.lbl_page = ttk.Label(top, text="Página -/-", width=14, anchor=tk.CENTER)
        self.lbl_page.pack(side=tk.RIGHT)
        ttk.Button(top, text="◀", width=3, command=lambda: self.goto(self.page - 1)).pack(side=tk.RIGHT)

        body = ttk.Frame(self.root)
        body.pack(fill=tk.BOTH, expand=True)

        side = ttk.Frame(body, padding=8, width=330)
        side.pack(side=tk.RIGHT, fill=tk.Y)
        side.pack_propagate(False)

        view = ttk.Frame(body)
        view.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        self.canvas = tk.Canvas(view, bg="#6b6b6b", highlightthickness=0, cursor="crosshair")
        vs = ttk.Scrollbar(view, orient=tk.VERTICAL, command=self.canvas.yview)
        hs = ttk.Scrollbar(view, orient=tk.HORIZONTAL, command=self.canvas.xview)
        self.canvas.configure(yscrollcommand=vs.set, xscrollcommand=hs.set)
        vs.pack(side=tk.RIGHT, fill=tk.Y)
        hs.pack(side=tk.BOTTOM, fill=tk.X)
        self.canvas.pack(fill=tk.BOTH, expand=True)
        self.canvas.bind("<ButtonPress-1>", self.on_down)
        self.canvas.bind("<B1-Motion>", self.on_move)
        self.canvas.bind("<ButtonRelease-1>", self.on_up)
        self.canvas.bind("<Button-3>", self.on_right)
        self.canvas.bind("<MouseWheel>", self.on_wheel)
        self.canvas.bind("<Button-4>", lambda e: self.canvas.yview_scroll(-3, "units"))
        self.canvas.bind("<Button-5>", lambda e: self.canvas.yview_scroll(3, "units"))
        self.root.bind("<Prior>", lambda e: self.goto(self.page - 1))
        self.root.bind("<Next>", lambda e: self.goto(self.page + 1))

        # --- certificado
        ttk.Label(side, text="Certificado (.pfx / .p12)", font=("Segoe UI", 10, "bold")).pack(anchor=tk.W)
        self.lbl_pfx = ttk.Label(side, text="Nenhum escolhido", foreground="#666")
        self.lbl_pfx.pack(anchor=tk.W, pady=(2, 2))
        ttk.Button(side, text="Escolher .pfx...", command=self.pick_pfx).pack(anchor=tk.W)

        ttk.Label(side, text="Senha do .pfx").pack(anchor=tk.W, pady=(8, 0))
        self.var_pwd = tk.StringVar()
        self.ent_pwd = ttk.Entry(side, textvariable=self.var_pwd, show="•")
        self.ent_pwd.pack(fill=tk.X)
        ttk.Label(side, text="Digitada uma vez; fica só na memória\naté fechar o programa.",
                  foreground="#666").pack(anchor=tk.W)

        # --- dados da assinatura
        ttk.Separator(side).pack(fill=tk.X, pady=8)
        ttk.Label(side, text="Motivo (opcional)").pack(anchor=tk.W)
        self.var_reason = tk.StringVar(value=self.cfg.get("reason", ""))
        ttk.Entry(side, textvariable=self.var_reason).pack(fill=tk.X)
        ttk.Label(side, text="Local (opcional)").pack(anchor=tk.W, pady=(4, 0))
        self.var_location = tk.StringVar(value=self.cfg.get("location", ""))
        ttk.Entry(side, textvariable=self.var_location).pack(fill=tk.X)
        self.var_show_rl = tk.BooleanVar(value=self.cfg.get("show_reason_location", True))
        ttk.Checkbutton(side, text="Mostrar motivo/local no carimbo", variable=self.var_show_rl).pack(anchor=tk.W, pady=(4, 0))
        self.var_keep = tk.BooleanVar(value=self.cfg.get("keep_marks", False))
        ttk.Checkbutton(side, text="Manter marcações ao abrir outro PDF", variable=self.var_keep).pack(anchor=tk.W)

        # --- marcacoes
        ttk.Separator(side).pack(fill=tk.X, pady=8)
        ttk.Label(side, text="Locais de assinatura", font=("Segoe UI", 10, "bold")).pack(anchor=tk.W)
        ttk.Label(side, text="Arraste na página para marcar.\nClique-direito num retângulo remove.",
                  foreground="#666").pack(anchor=tk.W)
        self.lst = tk.Listbox(side, height=9, activestyle="none")
        self.lst.pack(fill=tk.BOTH, expand=True, pady=(4, 2))
        self.lst.bind("<<ListboxSelect>>", self.on_list_select)
        row = ttk.Frame(side)
        row.pack(fill=tk.X)
        ttk.Button(row, text="Remover", command=self.remove_selected).pack(side=tk.LEFT)
        ttk.Button(row, text="Limpar tudo", command=self.clear_marks).pack(side=tk.LEFT, padx=4)

        self.btn_sign = ttk.Button(side, text="ASSINAR", command=self.sign)
        self.btn_sign.pack(fill=tk.X, pady=(10, 4), ipady=8)
        self.lbl_status = ttk.Label(side, text="", foreground="#0a5", wraplength=310, justify=tk.LEFT)
        self.lbl_status.pack(anchor=tk.W)

    def _poll_queue(self):
        try:
            while True:
                fn, args = self.ui_queue.get_nowait()
                fn(*args)
        except queue.Empty:
            pass
        self.root.after(100, self._poll_queue)

    def status(self, text, error=False):
        self.lbl_status.configure(text=text, foreground="#c00" if error else "#0a5")

    # ---------------------------------------------------------------- inicio
    def _start(self, initial_pdf):
        pfx = self.cfg.get("pfx")
        if pfx and os.path.isfile(pfx):
            self.lbl_pfx.configure(text=os.path.basename(pfx), foreground="")
        if initial_pdf:
            self.open_pdf(initial_pdf)

    # ---------------------------------------------------------------- certificado
    def pick_pfx(self):
        p = filedialog.askopenfilename(title="Certificado digital (.pfx / .p12)",
                                       filetypes=[("Certificado", "*.pfx *.p12"), ("Todos", "*.*")])
        if not p:
            return
        self.cfg["pfx"] = p
        self.var_pwd.set("")
        self.lbl_pfx.configure(text=os.path.basename(p), foreground="")
        self.ent_pwd.focus_set()

    # ---------------------------------------------------------------- PDF
    def open_dialog(self):
        p = filedialog.askopenfilename(title="Abrir PDF", initialdir=self.cfg.get("last_dir") or None,
                                       filetypes=[("PDF", "*.pdf"), ("Todos", "*.*")])
        if p:
            self.open_pdf(p)

    def open_pdf(self, path):
        if self.busy:
            return
        path = os.path.abspath(path)
        try:
            pages = page_count(path)
        except Exception as e:
            messagebox.showerror(APP, "Não foi possível abrir o PDF:\n%s" % e)
            return
        self.pages = pages
        self.pdf_path = path
        self.cfg["last_dir"] = os.path.dirname(path)
        self.img_cache.clear()
        if not self.var_keep.get():
            self.marks = []
        else:
            self.marks = [m for m in self.marks if m["page"] <= self.pages]
        self.lbl_file.configure(text=os.path.basename(path))
        self.root.title("%s - %s" % (os.path.basename(path), APP))
        # dpi para caber a altura da janela (a partir da 1a pagina)
        try:
            h_pt = page_size_pt(path, 1)[1]
            avail = max(self.canvas.winfo_height() - 2 * PAD, 300)
            self.base_dpi = max(36.0, min(200.0, 72.0 * avail / h_pt))
        except Exception:
            self.base_dpi = 96.0
        self.zoom = 1.0
        self.page = 1
        self.refresh_list()
        self.render()
        self.status("%d página(s). Marque os locais e clique em ASSINAR." % self.pages)

    @property
    def scale(self):  # px por pt
        return (self.base_dpi * self.zoom) / 72.0

    def render(self):
        if not self.pdf_path:
            return
        dpi = round(self.base_dpi * self.zoom, 1)
        key = (self.page, dpi)
        if key not in self.img_cache:
            try:
                self.root.configure(cursor="watch")
                self.root.update_idletasks()
                self.img_cache[key] = tk.PhotoImage(data=render_png(self.pdf_path, self.page, dpi))
            except Exception as e:
                self.status("Erro ao desenhar a página: %s" % e, True)
                return
            finally:
                self.root.configure(cursor="")
        self.img = self.img_cache[key]
        c = self.canvas
        c.delete("all")
        c.create_rectangle(PAD + 3, PAD + 3, PAD + self.img.width() + 3, PAD + self.img.height() + 3,
                           fill="#333", outline="")
        c.create_image(PAD, PAD, image=self.img, anchor=tk.NW)
        c.configure(scrollregion=(0, 0, self.img.width() + 2 * PAD, self.img.height() + 2 * PAD))
        self.lbl_page.configure(text="Página %d/%d" % (self.page, self.pages))
        self.draw_marks()

    def draw_marks(self):
        c = self.canvas
        c.delete("mark")
        s = self.scale
        for i, m in enumerate(self.marks):
            if m["page"] != self.page:
                continue
            x0, y0, x1, y1 = [v * s + PAD for v in m["rect"]]
            c.create_rectangle(x0, y0, x1, y1, outline="#d00", width=2, fill="#ff0000",
                               stipple="gray12", tags="mark")
            c.create_text(x0 + 4, y0 + 2, text="#%d" % (i + 1), anchor=tk.NW, fill="#d00",
                          font=("Segoe UI", 10, "bold"), tags="mark")

    def goto(self, page):
        if self.pdf_path and 1 <= page <= self.pages and page != self.page:
            self.page = page
            self.render()
            self.canvas.yview_moveto(0)

    def set_zoom(self, z):
        if self.pdf_path:
            self.zoom = max(0.3, min(4.0, z))
            self.render()

    def on_wheel(self, e):
        if e.state & 0x4:  # Ctrl + roda = zoom
            self.set_zoom(self.zoom * (1.1 if e.delta > 0 else 1 / 1.1))
        else:
            self.canvas.yview_scroll(int(-e.delta / 40), "units")

    # ---------------------------------------------------------------- marcacao
    def _pt(self, e):
        s = self.scale
        x = (self.canvas.canvasx(e.x) - PAD) / s
        y = (self.canvas.canvasy(e.y) - PAD) / s
        return x, y

    def _page_size_pt(self):
        return (self.img.width() / self.scale, self.img.height() / self.scale) if self.img else (0, 0)

    def on_down(self, e):
        if not self.pdf_path or self.busy:
            return
        self.drag = (self.canvas.canvasx(e.x), self.canvas.canvasy(e.y))
        self.canvas.delete("drag")

    def on_move(self, e):
        if not self.drag:
            return
        self.canvas.delete("drag")
        self.canvas.create_rectangle(self.drag[0], self.drag[1], self.canvas.canvasx(e.x),
                                     self.canvas.canvasy(e.y), outline="#06c", width=2, dash=(4, 2), tags="drag")

    def on_up(self, e):
        if not self.drag:
            return
        sx, sy = self.drag
        self.drag = None
        self.canvas.delete("drag")
        s = self.scale
        w, h = self._page_size_pt()
        x0, y0 = (sx - PAD) / s, (sy - PAD) / s
        x1, y1 = self._pt(e)
        x0, x1 = sorted((max(0, min(w, x0)), max(0, min(w, x1))))
        y0, y1 = sorted((max(0, min(h, y0)), max(0, min(h, y1))))
        if x1 - x0 < MIN_W_PT or y1 - y0 < MIN_H_PT:
            if (x1 - x0) > 3 or (y1 - y0) > 3:
                self.status("Retângulo pequeno demais (mín. %dx%d pt)." % (MIN_W_PT, MIN_H_PT), True)
            return
        self.marks.append({"page": self.page, "rect": [round(x0, 2), round(y0, 2), round(x1, 2), round(y1, 2)]})
        self.refresh_list()
        self.draw_marks()
        self.status("%d local(is) marcado(s)." % len(self.marks))

    def on_right(self, e):
        x, y = self._pt(e)
        for i in range(len(self.marks) - 1, -1, -1):
            m = self.marks[i]
            x0, y0, x1, y1 = m["rect"]
            if m["page"] == self.page and x0 <= x <= x1 and y0 <= y <= y1:
                del self.marks[i]
                self.refresh_list()
                self.draw_marks()
                return

    def refresh_list(self):
        self.lst.delete(0, tk.END)
        for i, m in enumerate(self.marks):
            x0, y0, x1, y1 = m["rect"]
            self.lst.insert(tk.END, "#%d  página %d  (%.0f x %.0f pt)" % (i + 1, m["page"], x1 - x0, y1 - y0))

    def on_list_select(self, _e=None):
        sel = self.lst.curselection()
        if sel:
            self.goto(self.marks[sel[0]]["page"])

    def remove_selected(self):
        sel = self.lst.curselection()
        if sel:
            del self.marks[sel[0]]
            self.refresh_list()
            self.draw_marks()

    def clear_marks(self):
        self.marks = []
        self.refresh_list()
        self.draw_marks()

    # ---------------------------------------------------------------- assinatura
    def _output_path(self):
        stem, _ = os.path.splitext(self.pdf_path)
        out = stem + "_assinado.pdf"
        n = 2
        while os.path.exists(out):
            out = "%s_assinado_%d.pdf" % (stem, n)
            n += 1
        return out

    def sign(self):
        if self.busy:
            return
        if not self.pdf_path:
            messagebox.showwarning(APP, "Abra um PDF primeiro.")
            return
        if not self.marks:
            messagebox.showwarning(APP, "Marque pelo menos um local arrastando o mouse sobre a página.")
            return
        pfx = self.cfg.get("pfx")
        if not pfx or not os.path.isfile(pfx):
            messagebox.showwarning(APP, "Escolha o certificado .pfx / .p12.")
            return
        pwd = self.var_pwd.get()
        if not pwd:
            messagebox.showwarning(APP, "Digite a senha do certificado .pfx.")
            self.ent_pwd.focus_set()
            return
        out = self._output_path()
        args = dict(pfx=pfx, password=pwd, reason=self.var_reason.get().strip(),
                    location=self.var_location.get().strip(), show_reason_location=self.var_show_rl.get())
        marks = sorted(self.marks, key=lambda m: m["page"])
        self._save_settings()
        self.busy = True
        self.btn_sign.configure(state=tk.DISABLED)
        self.status("Assinando 1/%d..." % len(marks))
        threading.Thread(target=self._sign_worker, args=(self.pdf_path, out, marks, args), daemon=True).start()

    def _sign_worker(self, src, out, marks, args):
        def progress(i, n):
            self.ui_queue.put((self.status, ("Assinando %d/%d..." % (i, n),)))
        try:
            done = sign_marks(src, out, marks, progress=progress, **args)
            try:
                check = verify(out)
            except Exception:
                check = None  # o arquivo ja foi gravado; so a conferencia falhou
            self.ui_queue.put((self._sign_done, (out, done, check, None)))
        except Exception as e:
            self.ui_queue.put((self._sign_done, (out, 0, None, str(e))))

    def _sign_done(self, out, done, check, err):
        self.busy = False
        self.btn_sign.configure(state=tk.NORMAL)
        if err:
            low = err.lower()
            if "password" in low or "senha" in low or "mac" in low and "verif" in low:
                self.var_pwd.set("")
                msg = "Senha do certificado incorreta. Digite novamente.\n\n" + err
            else:
                msg = err
            self.status("Falhou: " + err, True)
            messagebox.showerror(APP, msg)
            return
        bad = [s for s in (check or []) if not (s["intact"] and s["valid"])]
        resumo = "%d assinatura(s) aplicada(s).\nArquivo: %s" % (done, out)
        if check is None:
            resumo += "\n\nNão foi possível conferir as assinaturas."
        elif bad:
            resumo +="\n\nATENÇÃO: %d assinatura(s) inválida(s) na verificação." % len(bad)
        self.status(resumo, bool(bad))
        if messagebox.askyesno(APP, resumo + "\n\nAbrir o PDF assinado?"):
            try:
                if os.name == "nt":
                    os.startfile(out)
                else:
                    subprocess.Popen(["xdg-open", out])
            except Exception:
                pass

    # ---------------------------------------------------------------- saida
    def _save_settings(self):
        self.cfg.update(reason=self.var_reason.get(), location=self.var_location.get(),
                        show_reason_location=self.var_show_rl.get(), keep_marks=self.var_keep.get())
        save_cfg(self.cfg)

    def on_close(self):
        if self.busy and not messagebox.askyesno(APP, "Assinatura em andamento. Sair mesmo assim?"):
            return
        try:
            self.cfg["geometry"] = self.root.geometry()
        except Exception:
            pass
        self._save_settings()
        self.var_pwd.set("")
        self.root.destroy()


def main():
    if os.name == "nt":
        try:
            import ctypes
            ctypes.windll.shcore.SetProcessDpiAwareness(1)
        except Exception:
            pass
    root = tk.Tk()
    initial = sys.argv[1] if len(sys.argv) > 1 and os.path.isfile(sys.argv[1]) else None
    App(root, initial)
    root.mainloop()


if __name__ == "__main__":
    main()
