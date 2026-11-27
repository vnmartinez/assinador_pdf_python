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
from assinador_pdf import SignError, sign_marks, verify  # noqa: E402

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


def widget_rect_visivel(path):
    """/Rect cru do primeiro widget de assinatura convertido à mão para coordenadas visíveis (origem no topo)."""
    doc = fitz.open(path)
    page = doc[0]
    for xref in page.annot_xrefs():
        raw = doc.xref_get_key(xref[0], "Rect")[1].strip("[]").split()
        x0, y0, x1, y1 = map(float, raw)
        mb = page.mediabox
        r = fitz.Rect(x0 - mb.x0, mb.y1 - y1, x1 - mb.x0, mb.y1 - y0) * page.rotation_matrix
        doc.close()
        return tuple(r.normalize())
    raise AssertionError("nenhum widget")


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
    rot_pdf = make_pdf("rot.pdf", pages=1, rotation=90)
    rot_out = os.path.join(TMP, "rot_assinado.pdf")
    sign_marks(rot_pdf, rot_out, [{"page": 1, "rect": [20, 20, 220, 80]}], PFX, PWD)
    r = widget_rect_visivel(rot_out)
    assert all(abs(a - b) <= 1 for a, b in zip(r, (20, 20, 220, 80))), r


if __name__ == "__main__":
    tests = [test_duas_marcas, test_senha_errada, test_pdf_ja_assinado, test_pagina_rotacionada]
    for t in tests:
        t()
        print("ok", t.__name__)
    print("OK %d testes" % len(tests))
