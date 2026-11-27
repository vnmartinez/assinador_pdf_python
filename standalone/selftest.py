# -*- coding: utf-8 -*-
"""Teste do motor do standalone: python selftest.py  ->  'OK 4 testes'."""
import datetime
import os
import sys
import tempfile

import pymupdf as fitz
from cryptography import x509
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.hazmat.primitives.serialization import BestAvailableEncryption, pkcs12
from cryptography.x509.oid import NameOID

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from assinador_pdf import SignError, render_png, sign_marks, verify  # noqa: E402

TMP = tempfile.mkdtemp(prefix="assinador_selftest_")
PWD = "teste123"


def make_pfx():
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "Fulano de Teste")])
    now = datetime.datetime.now(datetime.timezone.utc)
    cert = (x509.CertificateBuilder().subject_name(name).issuer_name(name).public_key(key.public_key())
            .serial_number(x509.random_serial_number()).not_valid_before(now - datetime.timedelta(days=1))
            .not_valid_after(now + datetime.timedelta(days=365))
            .add_extension(x509.KeyUsage(True, True, False, False, False, False, False, False, False), True)
            .sign(key, hashes.SHA256()))
    path = os.path.join(TMP, "teste.pfx")
    with open(path, "wb") as f:
        f.write(pkcs12.serialize_key_and_certificates(b"teste", key, cert, None,
                                                      BestAvailableEncryption(PWD.encode())))
    return path


def make_pdf(name, pages=2, rotation=0):
    doc = fitz.open()
    for i in range(pages):
        p = doc.new_page(width=595, height=842)
        p.insert_text((72, 100), "Pagina %d" % (i + 1))
        if rotation:
            p.set_rotation(rotation)
    path = os.path.join(TMP, name)
    doc.save(path)
    doc.close()
    return path


def make_blank_pdf(name, mediabox, cropbox, rotation):
    """Página vazia com MediaBox/CropBox/Rotate gravados direto no dicionário."""
    doc = fitz.open()
    p = doc.new_page()
    doc.xref_set_key(p.xref, "MediaBox", "[%s]" % " ".join(map(str, mediabox)))
    if cropbox:
        doc.xref_set_key(p.xref, "CropBox", "[%s]" % " ".join(map(str, cropbox)))
    doc.xref_set_key(p.xref, "Rotate", str(rotation))
    path = os.path.join(TMP, name)
    doc.save(path)
    doc.close()
    return path


def stamp_bbox_visivel(path):
    """Verdade pelo desenho: renderiza a 72 dpi (1 px = 1 pt visível) e acha a caixa dos pixels escuros."""
    with fitz.open(path) as doc:
        pix = doc[0].get_pixmap(dpi=72, alpha=False)
    w, h, n, s = pix.width, pix.height, pix.n, pix.samples
    xs, ys = [], []
    for y in range(h):
        row = y * pix.stride
        for x in range(w):
            if s[row + x * n] < 128:
                xs.append(x)
                ys.append(y)
    assert xs, "carimbo não aparece na página"
    return min(xs), min(ys), max(xs) + 1, max(ys) + 1


PFX = make_pfx()
PDF = make_pdf("doc.pdf")
ORIGINAL = open(PDF, "rb").read()
OUT = os.path.join(TMP, "doc_assinado.pdf")


def test_duas_marcas():
    n = sign_marks(PDF, OUT, [{"page": 1, "rect": [50, 50, 250, 110]},
                              {"page": 2, "rect": [300, 700, 500, 760]}], PFX, PWD, reason="Teste")
    assert n == 2
    sigs = verify(OUT)
    assert len(sigs) == 2 and all(s["intact"] and s["valid"] for s in sigs), sigs
    assert open(PDF, "rb").read() == ORIGINAL


def test_senha_errada():
    out2 = os.path.join(TMP, "senha_errada.pdf")
    try:
        sign_marks(PDF, out2, [{"page": 1, "rect": [50, 50, 250, 110]}], PFX, "errada")
        assert False, "deveria falhar"
    except SignError as e:
        assert "senha" in str(e).lower()
    assert not os.path.exists(out2)


def test_pdf_ja_assinado():
    out3 = os.path.join(TMP, "duas_vezes.pdf")
    sign_marks(OUT, out3, [{"page": 1, "rect": [300, 50, 500, 110]}], PFX, PWD)
    sigs = verify(out3)
    assert len(sigs) == 3 and all(s["intact"] and s["valid"] for s in sigs), sigs
    assert len({s["field"] for s in sigs}) == 3


def test_pagina_rotacionada():
    """Todas as rotações, com MediaBox na origem e deslocado, com e sem CropBox: o carimbo aparece onde foi marcado."""
    mark = (20, 30, 220, 90)
    casos = [([0, 0, 595, 842], None), ([100, 200, 695, 1042], None),
             ([100, 200, 695, 1042], [150, 260, 600, 900])]
    for mb, cb in casos:
        for rot in (0, 90, 180, 270):
            src = make_blank_pdf("rot%d.pdf" % rot, mb, cb, rot)
            out = os.path.join(TMP, "rot%d_assinado.pdf" % rot)
            sign_marks(src, out, [{"page": 1, "rect": list(mark)}], PFX, PWD)
            r = stamp_bbox_visivel(out)
            assert all(abs(a - b) <= 2 for a, b in zip(r, mark)), (mb, cb, rot, r)


def test_render_dpi_fracionario():
    """A imagem tem o tamanho que a interface assume (dpi não arredondado), senão a marca desloca."""
    png = render_png(PDF, 1, 87.4)
    pix = fitz.Pixmap(png)
    assert abs(pix.width - 595 * 87.4 / 72) <= 1, pix.width
    assert abs(pix.height - 842 * 87.4 / 72) <= 1, pix.height


if __name__ == "__main__":
    tests = [test_duas_marcas, test_senha_errada, test_pdf_ja_assinado, test_pagina_rotacionada,
             test_render_dpi_fracionario]
    for t in tests:
        t()
        print("ok", t.__name__)
    print("OK %d testes" % len(tests))
