"""Materiales: rutas dentro de materiales/, validación de archivos, PDF de prueba y copia segura."""

from __future__ import annotations

import re

import pytest

from chatbot.materiales import (
    AJUSTES,
    MARCA_PRUEBA,
    ErrorMaterial,
    SettingsMateriales,
    copiar_material,
    es_material_de_prueba,
    escribir_materiales_de_prueba,
    pdf_de_prueba,
    revisar_origen,
    ruta_de_material,
    tipo_mime,
)

from .ayudas import archivo_origen, mp4_minimo, pdf_sin_marca

CLAVES_INSEGURAS = [
    "../secreto",
    "../../etc/passwd",
    "/etc/passwd",
    "a/b",
    "sub/..",
    "..",
    ".",
    "Brochure",
    "brochure curso",
    "brochure\n",
]


@pytest.mark.parametrize("clave", CLAVES_INSEGURAS)
def test_rutas_fuera_de_materiales_se_rechazan(entorno, clave):
    _, carpeta = entorno
    (carpeta.parent / "secreto.pdf").write_bytes(pdf_sin_marca())  # existe, pero está afuera
    with pytest.raises(ErrorMaterial, match="no válida"):
        ruta_de_material(clave, carpeta)


def test_copiar_con_clave_insegura_no_escribe_nada_afuera(entorno):
    _, carpeta = entorno
    origen = archivo_origen(carpeta, "folleto.pdf", pdf_sin_marca())
    with pytest.raises(ErrorMaterial, match="no válida"):
        copiar_material(origen, carpeta, "../fuera", "brochure")
    assert not (carpeta.parent / "fuera.pdf").exists()


def test_enlace_que_sale_de_la_carpeta_se_rechaza(entorno):
    _, carpeta = entorno
    afuera = carpeta.parent / "afuera.pdf"
    afuera.write_bytes(pdf_sin_marca())
    (carpeta / "brochure-x.pdf").symlink_to(afuera)
    with pytest.raises(ErrorMaterial, match="es un enlace"):
        ruta_de_material("brochure-x", carpeta)


def test_falta_o_hay_dos_archivos_de_la_misma_clave(entorno):
    _, carpeta = entorno
    with pytest.raises(ErrorMaterial, match="falta brochure-x.pdf"):
        ruta_de_material("brochure-x", carpeta, rol="brochure")
    (carpeta / "video-x.pdf").write_bytes(pdf_sin_marca())
    (carpeta / "video-x.mp4").write_bytes(mp4_minimo())
    with pytest.raises(ErrorMaterial, match="más de un archivo"):
        ruta_de_material("video-x", carpeta, rol="video")


def test_el_rol_limita_las_extensiones(entorno):
    _, carpeta = entorno
    (carpeta / "x.mp4").write_bytes(mp4_minimo())
    with pytest.raises(ErrorMaterial, match="falta x.pdf"):
        ruta_de_material("x", carpeta, rol="brochure")  # el brochure solo acepta PDF
    assert ruta_de_material("x", carpeta, rol="video") == carpeta / "x.mp4"


def test_revisar_origen_acepta_extension_cabecera_y_tamano_correctos(entorno):
    _, carpeta = entorno
    assert revisar_origen(archivo_origen(carpeta, "Folleto.PDF", pdf_sin_marca()), "brochure") == ".pdf"
    assert revisar_origen(archivo_origen(carpeta, "clip.mp4", mp4_minimo()), "video") == ".mp4"
    # Decisión documentada: en el rol video también se acepta PDF, solo como prueba.
    assert revisar_origen(archivo_origen(carpeta, "clip.pdf", pdf_sin_marca()), "video") == ".pdf"


@pytest.mark.parametrize(
    "nombre, contenido, rol, fragmento",
    [
        ("folleto.docx", b"x" * 20, "brochure", "no lo es"),
        ("video.mp4", mp4_minimo(), "brochure", "no lo es"),
        ("video.mov", mp4_minimo(), "video", "no lo es"),
        ("falso.pdf", b"esto no es un pdf", "brochure", "no es un PDF válido"),
        ("falso.mp4", b"\x00" * 12, "video", "no es un MP4 válido"),
        ("vacio.pdf", b"", "brochure", "está vacío"),
    ],
)
def test_revisar_origen_rechaza_lo_que_no_es_material(entorno, nombre, contenido, rol, fragmento):
    _, carpeta = entorno
    with pytest.raises(ErrorMaterial, match=re.escape(fragmento)):
        revisar_origen(archivo_origen(carpeta, nombre, contenido), rol)


def test_revisar_origen_aplica_el_limite_de_tamano(entorno):
    _, carpeta = entorno
    pequeno = SettingsMateriales(max_bytes_brochure=100, max_bytes_video=16)
    with pytest.raises(ErrorMaterial, match="límite"):
        revisar_origen(archivo_origen(carpeta, "grande.pdf", pdf_sin_marca()), "brochure", pequeno)
    with pytest.raises(ErrorMaterial, match="límite"):
        revisar_origen(archivo_origen(carpeta, "clip.mp4", mp4_minimo()), "video", pequeno)


def test_limites_y_extensiones_por_defecto():
    assert AJUSTES.max_bytes_brochure == 100_000_000  # documento: 100 MB
    assert AJUSTES.max_bytes_video == 16_000_000  # video: 16 MB
    assert AJUSTES.extensiones_brochure == (".pdf",)
    assert ".mp4" in AJUSTES.extensiones_video


def _xref_bien_formada(pdf: bytes) -> None:
    inicio = int(re.search(rb"startxref\s+(\d+)\s+%%EOF", pdf).group(1))
    assert pdf[inicio : inicio + 4] == b"xref"
    cabecera = re.match(rb"xref\n0 (\d+)\n", pdf[inicio:])
    total = int(cabecera.group(1))
    primera = inicio + cabecera.end()
    for numero in range(1, total):
        entrada = pdf[primera + 20 * numero : primera + 20 * (numero + 1)]
        assert len(entrada) == 20 and entrada.endswith(b"n \n")
        assert pdf[int(entrada[:10]) :].startswith(f"{numero} 0 obj".encode("ascii"))


def test_pdf_de_prueba_empieza_con_pdf_termina_con_eof_y_tiene_xref_correcta():
    pdf = pdf_de_prueba([MARCA_PRUEBA, "Curso: Curso A (ejemplo)", "Rol: brochure"])
    assert pdf.startswith(b"%PDF")
    assert pdf.rstrip().endswith(b"%%EOF")
    _xref_bien_formada(pdf)


def test_pdf_de_prueba_pone_la_marca_en_el_contenido_de_la_primera_pagina():
    pdf = pdf_de_prueba([MARCA_PRUEBA, "Curso: X"])
    contenido = pdf[pdf.index(b"stream\n") : pdf.index(b"endstream")]
    assert MARCA_PRUEBA.encode("ascii") in contenido


def test_tipo_mime_segun_la_extension(tmp_path):
    assert tipo_mime(tmp_path / "a.PDF") == "application/pdf"
    assert tipo_mime(tmp_path / "a.mp4") == "video/mp4"
    with pytest.raises(ErrorMaterial):
        tipo_mime(tmp_path / "a.txt")


def test_demo_crea_un_pdf_de_prueba_por_clave_con_la_marca(entorno):
    _, carpeta = entorno
    avisos = escribir_materiales_de_prueba(
        [("brochure-curso-a", "brochure", "Curso A"), ("video-curso-a", "video", "Curso A")], carpeta
    )
    assert len(avisos) == 2
    for clave in ("brochure-curso-a", "video-curso-a"):
        ruta = carpeta / f"{clave}.pdf"
        datos = ruta.read_bytes()
        assert datos.startswith(b"%PDF") and datos.rstrip().endswith(b"%%EOF")
        _xref_bien_formada(datos)
        assert es_material_de_prueba(ruta)


def test_demo_no_reemplaza_material_real(entorno):
    _, carpeta = entorno
    real = carpeta / "brochure-curso-a.pdf"
    real.write_bytes(pdf_sin_marca())
    avisos = escribir_materiales_de_prueba([("brochure-curso-a", "brochure", "Curso A")], carpeta)
    assert avisos[0].startswith("no se toca brochure-curso-a")
    assert real.read_bytes() == pdf_sin_marca()


def test_demo_no_crea_pdf_si_ya_hay_video_real_con_esa_clave(entorno):
    _, carpeta = entorno
    (carpeta / "video-x.mp4").write_bytes(mp4_minimo())
    avisos = escribir_materiales_de_prueba([("video-x", "video", "X")], carpeta)
    assert avisos[0].startswith("no se toca video-x")
    assert not (carpeta / "video-x.pdf").exists()


def test_demo_se_puede_repetir_y_solo_reemplaza_sus_propios_archivos(entorno):
    _, carpeta = entorno
    entradas = [("brochure-x", "brochure", "X")]
    escribir_materiales_de_prueba(entradas, carpeta)
    avisos = escribir_materiales_de_prueba(entradas, carpeta)
    assert avisos[0].startswith("creado")
    assert es_material_de_prueba(carpeta / "brochure-x.pdf")


def test_copia_con_nombre_seguro_y_quita_la_otra_extension_del_mismo_rol(entorno):
    _, carpeta = entorno
    mp4 = archivo_origen(carpeta, "Video Final (v2).mp4", mp4_minimo())
    destino = copiar_material(mp4, carpeta, "video-curso-a", "video")
    assert destino == carpeta / "video-curso-a.mp4"
    assert destino.read_bytes() == mp4_minimo()
    pdf = archivo_origen(carpeta, "de prueba.pdf", pdf_sin_marca())
    copiar_material(pdf, carpeta, "video-curso-a", "video")
    assert not (carpeta / "video-curso-a.mp4").exists()
    assert ruta_de_material("video-curso-a", carpeta) == carpeta / "video-curso-a.pdf"
    assert sorted(p.name for p in carpeta.iterdir()) == ["video-curso-a.pdf"]  # sin temporales
