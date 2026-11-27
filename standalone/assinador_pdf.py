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
import os

import fitz
from pyhanko.pdf_utils.incremental_writer import IncrementalPdfFileWriter
from pyhanko.pdf_utils.reader import PdfFileReader
from pyhanko.sign import fields, signers
from pyhanko.sign.validation import validate_pdf_signature
from pyhanko.stamp import TextStampStyle
from pyhanko_certvalidator import ValidationContext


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
        return doc[page - 1].get_pixmap(dpi=int(round(dpi))).tobytes("png")


def _pdf_boxes(path, marks):
    """Converte as marcas (pt visiveis, origem no topo) para caixas no espaco do PDF."""
    out = []
    with fitz.open(path) as doc:
        for m in marks:
            p = doc[m["page"] - 1]
            r = (fitz.Rect(m["rect"]) * p.derotation_matrix * ~p.transformation_matrix).normalize()
            out.append((m["page"] - 1, (r.x0, r.y0, r.x1, r.y1)))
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


def main():
    pass


if __name__ == "__main__":
    main()
