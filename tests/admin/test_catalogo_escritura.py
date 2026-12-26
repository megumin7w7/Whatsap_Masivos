"""Escritura del catálogo: alta, fichas, promociones, aprobación y pendientes. Todo en carpetas temporales."""

from __future__ import annotations

import os
from collections import defaultdict
from datetime import date

import pytest

from chatbot.catalog import FICHA_CLAVES, load_catalog
from chatbot.catalogo_escritura import (
    ErrorEscritura,
    agregar_curso,
    agregar_material,
    agregar_promocion,
    aprobar_curso,
    pendientes,
    poner_campo_ficha,
    quitar_promocion,
)
from chatbot.materiales import (
    MARCA_PRUEBA,
    ErrorMaterial,
    escribir_materiales_de_prueba,
    pdf_de_prueba,
)

from .ayudas import (
    FICHA_PRUEBA,
    archivo_origen,
    escribir_json,
    leer_json,
    llenar_ficha,
    pdf_sin_marca,
    preparar_curso_aprobado,
)

HOY = date(2026, 12, 24)


def test_agregar_curso_queda_sin_aprobar_y_catalog_lo_lee(entorno):
    ruta, _ = entorno
    agregar_curso(ruta, "curso-excel", "Excel Básico")
    catalogo = load_catalog(ruta)  # el mismo lector que usa el bot
    (curso,) = catalogo.all_courses()
    assert curso.course_id == "curso-excel"
    assert curso.approved is False
    assert curso.aliases == ("excel basico",)  # alias por defecto: el nombre
    assert set(curso.facts.values()) == {"por definir"}
    assert curso.promotions == ()
    assert dict(curso.assets) == {}
    assert catalogo.approved_courses() == ()


def test_rechaza_ids_repetidos_sin_tocar_el_catalogo(entorno):
    ruta, _ = entorno
    agregar_curso(ruta, "curso-excel", "Excel")
    antes = ruta.read_bytes()
    with pytest.raises(ErrorEscritura, match="ya existe un curso con id 'curso-excel'"):
        agregar_curso(ruta, "curso-excel", "Otro nombre")
    assert ruta.read_bytes() == antes


def test_id_con_mayusculas_o_espacios_se_rechaza_con_sugerencia(entorno):
    ruta, _ = entorno
    with pytest.raises(ErrorEscritura, match="por ejemplo: excel-basico"):
        agregar_curso(ruta, "Excel Básico", "Excel")
    assert leer_json(ruta)["cursos"] == []


def test_alias_repetido_con_otro_curso_se_rechaza(entorno):
    ruta, _ = entorno
    agregar_curso(ruta, "curso-a", "Curso A", ["curso excel"])
    antes = ruta.read_bytes()
    with pytest.raises(ErrorEscritura, match="aparece en"):
        agregar_curso(ruta, "curso-b", "Curso B", ["curso excel"])
    assert ruta.read_bytes() == antes


def test_no_aprueba_con_por_definir_y_no_escribe(entorno):
    ruta, carpeta = entorno
    agregar_curso(ruta, "curso-excel", "Excel")
    antes = ruta.read_bytes()
    with pytest.raises(ErrorEscritura, match="por definir"):
        aprobar_curso(ruta, "curso-excel", carpeta)
    assert ruta.read_bytes() == antes


def test_aprueba_con_ficha_completa_y_brochure_real(entorno):
    ruta, carpeta = entorno
    preparar_curso_aprobado(ruta, carpeta)
    curso = load_catalog(ruta).approved_by_id("curso-excel")
    assert curso is not None
    assert curso.assets["brochure"] == "brochure-curso-excel"
    assert (carpeta / "brochure-curso-excel.pdf").read_bytes() == pdf_sin_marca()


def test_no_aprueba_sin_brochure(entorno):
    ruta, carpeta = entorno
    agregar_curso(ruta, "curso-excel", "Excel")
    llenar_ficha(ruta, "curso-excel")
    with pytest.raises(ErrorEscritura, match="falta el brochure"):
        aprobar_curso(ruta, "curso-excel", carpeta)
    assert load_catalog(ruta).approved_courses() == ()


def test_no_aprueba_con_material_de_prueba_copiado(entorno):
    ruta, carpeta = entorno
    agregar_curso(ruta, "curso-excel", "Excel")
    llenar_ficha(ruta, "curso-excel")
    de_prueba = archivo_origen(carpeta, "folleto.pdf", pdf_de_prueba([MARCA_PRUEBA, "Curso"]))
    agregar_material(ruta, "curso-excel", "brochure", de_prueba, carpeta)
    with pytest.raises(ErrorEscritura, match="material de prueba"):
        aprobar_curso(ruta, "curso-excel", carpeta)
    assert load_catalog(ruta).approved_courses() == ()


def test_no_aprueba_si_el_brochure_del_catalogo_es_el_de_la_demo(entorno):
    ruta, carpeta = entorno
    agregar_curso(ruta, "curso-excel", "Excel")
    llenar_ficha(ruta, "curso-excel")
    data = leer_json(ruta)
    data["cursos"][0]["archivos"] = {"brochure": "brochure-curso-excel"}
    escribir_json(ruta, data)
    escribir_materiales_de_prueba([("brochure-curso-excel", "brochure", "Excel")], carpeta)
    with pytest.raises(ErrorEscritura, match="material de prueba"):
        aprobar_curso(ruta, "curso-excel", carpeta)


def test_rechaza_material_que_comparte_clave_con_otro_curso(entorno):
    ruta, carpeta = entorno
    preparar_curso_aprobado(ruta, carpeta, "curso-a", "Curso A")
    agregar_curso(ruta, "curso-b", "Curso B")
    data = leer_json(ruta)
    data["cursos"][1]["archivos"] = {"brochure": "brochure-curso-a"}  # apunta al archivo de A
    escribir_json(ruta, data)
    origen = archivo_origen(carpeta, "otro.pdf", pdf_sin_marca())
    with pytest.raises(ErrorEscritura, match="ya la usa el curso curso-a"):
        agregar_material(ruta, "curso-b", "brochure", origen, carpeta)
    assert (carpeta / "brochure-curso-a.pdf").read_bytes() == pdf_sin_marca()


def test_clave_insegura_en_el_catalogo_no_copia_nada_afuera(entorno):
    ruta, carpeta = entorno
    agregar_curso(ruta, "curso-x", "X")
    data = leer_json(ruta)
    data["cursos"][0]["archivos"] = {"brochure": "../fuera"}
    escribir_json(ruta, data)
    origen = archivo_origen(carpeta, "folleto.pdf", pdf_sin_marca())
    with pytest.raises(ErrorMaterial, match="no válida"):
        agregar_material(ruta, "curso-x", "brochure", origen, carpeta)
    assert not (carpeta.parent / "fuera.pdf").exists()
    assert leer_json(ruta)["cursos"][0]["archivos"] == {"brochure": "../fuera"}


def test_ficha_solo_acepta_los_campos_permitidos(entorno):
    ruta, _ = entorno
    agregar_curso(ruta, "curso-x", "X")
    with pytest.raises(ErrorEscritura, match="no es un campo de la ficha"):
        poner_campo_ficha(ruta, "curso-x", "precioo", "x")
    with pytest.raises(ErrorEscritura, match="no puede estar vacío"):
        poner_campo_ficha(ruta, "curso-x", "precio", "   ")
    poner_campo_ficha(ruta, "curso-x", "ubicacion", "dirección de prueba")  # campo opcional
    assert load_catalog(ruta).all_courses()[0].facts["ubicacion"] == "dirección de prueba"


def test_editar_un_curso_aprobado_lo_deja_sin_aprobar_salvo_que_no_cambie_nada(entorno):
    ruta, carpeta = entorno
    preparar_curso_aprobado(ruta, carpeta)
    assert poner_campo_ficha(ruta, "curso-excel", "precio", FICHA_PRUEBA["precio"]) is False
    assert load_catalog(ruta).approved_by_id("curso-excel") is not None
    assert poner_campo_ficha(ruta, "curso-excel", "precio", "otro precio de prueba") is True
    assert load_catalog(ruta).approved_by_id("curso-excel") is None


def test_quitar_promocion_vencida_no_cambia_lo_que_ve_el_cliente(entorno):
    ruta, carpeta = entorno
    preparar_curso_aprobado(ruta, carpeta)
    data = leer_json(ruta)
    data["cursos"][0]["promociones"] = [{"texto": "Vieja", "vence": "2000-01-01"}]
    escribir_json(ruta, data)
    assert quitar_promocion(ruta, "curso-excel", "Vieja", hoy=HOY) is False
    assert load_catalog(ruta).approved_by_id("curso-excel") is not None


def test_promocion_vigente_desaprueba_y_fechas_mal_formadas_se_rechazan(entorno):
    ruta, carpeta = entorno
    preparar_curso_aprobado(ruta, carpeta)
    with pytest.raises(ErrorEscritura, match="ya venció"):
        agregar_promocion(ruta, "curso-excel", "Oferta", "2026-12-23", hoy=HOY)
    with pytest.raises(ErrorEscritura, match="AAAA-MM-DD"):
        agregar_promocion(ruta, "curso-excel", "Oferta", "31/12/2099", hoy=HOY)
    with pytest.raises(ErrorEscritura, match="inexistente"):
        agregar_promocion(ruta, "curso-excel", "Oferta", "2027-02-30", hoy=HOY)
    assert load_catalog(ruta).approved_by_id("curso-excel") is not None  # nada cambió
    quedo = agregar_promocion(ruta, "curso-excel", "Oferta de prueba", "2026-12-24", hoy=HOY)
    assert quedo is True  # vence hoy: ya es visible para el cliente
    assert [p.text for p in load_catalog(ruta).all_courses()[0].promotions] == ["Oferta de prueba"]
    assert load_catalog(ruta).approved_by_id("curso-excel") is None


def test_quitar_promocion_inexistente_falla(entorno):
    ruta, _ = entorno
    agregar_curso(ruta, "curso-x", "X")
    with pytest.raises(ErrorEscritura, match="no hay una promoción con ese texto"):
        quitar_promocion(ruta, "curso-x", "No existe")


def test_conserva_claves_con_guion_bajo_y_el_orden(entorno):
    ruta, _ = entorno
    escribir_json(
        ruta,
        {
            "_nota": "nota del catálogo",
            "cursos": [
                {
                    "_comentario": "primer curso",
                    "id": "curso-a",
                    "nombre": "Curso A",
                    "alias": ["curso a"],
                    "ficha": {"_nota": "ficha", **{campo: "por definir" for campo in FICHA_CLAVES}},
                    "promociones": [],
                    "archivos": {"_nota": "sin archivos"},
                    "aprobado": False,
                }
            ],
        },
    )
    poner_campo_ficha(ruta, "curso-a", "precio", "precio de prueba")
    agregar_curso(ruta, "curso-b", "Curso B")
    crudo = leer_json(ruta)
    assert list(crudo) == ["_nota", "cursos"]
    assert crudo["_nota"] == "nota del catálogo"
    primero = crudo["cursos"][0]
    assert list(primero) == ["_comentario", "id", "nombre", "alias", "ficha", "promociones", "archivos", "aprobado"]
    assert primero["_comentario"] == "primer curso"
    assert list(primero["ficha"])[:2] == ["_nota", "precio"]
    assert primero["ficha"]["_nota"] == "ficha"
    assert primero["archivos"] == {"_nota": "sin archivos"}
    assert [c["id"] for c in crudo["cursos"]] == ["curso-a", "curso-b"]


def test_escritura_atomica_no_deja_el_catalogo_a_medias(entorno, monkeypatch):
    ruta, _ = entorno
    antes = ruta.read_bytes()

    def reemplazo_fallido(origen, destino):
        raise OSError("disco lleno")

    monkeypatch.setattr(os, "replace", reemplazo_fallido)
    with pytest.raises(OSError, match="disco lleno"):
        agregar_curso(ruta, "curso-x", "X")
    monkeypatch.undo()
    assert ruta.read_bytes() == antes
    assert sorted(p.name for p in ruta.parent.iterdir()) == ["cursos.json"]  # sin temporales


def test_pendientes_son_una_sola_lista_con_lo_que_falta(entorno):
    ruta, carpeta = entorno
    agregar_curso(ruta, "curso-a", "Curso A")  # sin ficha ni brochure
    preparar_curso_aprobado(ruta, carpeta, "curso-b", "Curso B")
    data = leer_json(ruta)
    data["cursos"][1]["promociones"] = [{"texto": "Promo vieja", "vence": "2000-01-01"}]
    data["cursos"].append(
        {
            "id": "curso-c",
            "nombre": "Curso C",
            "alias": ["curso c"],
            "ficha": {campo: "por definir" for campo in FICHA_CLAVES},
            "promociones": [],
            "archivos": {"brochure": "brochure-curso-c"},  # el archivo no existe en materiales/
            "aprobado": False,
        }
    )
    escribir_json(ruta, data)
    por_curso: dict[str, list[str]] = defaultdict(list)
    for p in pendientes(load_catalog(ruta), carpeta, hoy=HOY):
        por_curso[p.curso_id].append(p.texto)

    a = " | ".join(por_curso["curso-a"])
    assert "ficha sin aprobar" in a and "campos por definir (7)" in a and "sin brochure" in a
    b = " | ".join(por_curso["curso-b"])
    assert "ficha sin aprobar" not in b and "promoción vencida el 2000-01-01" in b
    c = " | ".join(por_curso["curso-c"])
    assert "falta brochure-curso-c.pdf" in c and "ficha sin aprobar" in c


def test_video_en_pdf_aparece_como_pendiente_y_desaprueba_el_curso(entorno):
    ruta, carpeta = entorno
    preparar_curso_aprobado(ruta, carpeta)
    origen = archivo_origen(carpeta, "clip.pdf", pdf_sin_marca())
    agregar_material(ruta, "curso-excel", "video", origen, carpeta, hoy=HOY)
    textos = [p.texto for p in pendientes(load_catalog(ruta), carpeta, hoy=HOY)]
    assert any("video: video-curso-excel.pdf es PDF" in t for t in textos)
    assert any("ficha sin aprobar" in t for t in textos)  # quedó sin aprobar al cambiar el video
