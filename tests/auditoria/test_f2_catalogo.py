"""H-16: un curso aprobado no puede llevar "DATOS DE PRUEBA" ni "por definir" en ningún campo, salvo en un catálogo
con "de_prueba": true (la demo). Antes solo se rechazaba "por definir" como valor exacto de la ficha.
"""

from __future__ import annotations

import pytest

from chatbot.catalog import Catalog, CatalogError, load_catalog
from chatbot.config import RAIZ

FICHA = {
    "precio": "S/ 350",
    "inicio": "15 de enero de 2027",
    "horario": "lunes a viernes de 7:00 pm a 9:00 pm",
    "modalidad": "presencial",
    "duracion": "3 meses",
    "certificado": "se entrega certificado",
    "requisitos": "ninguno",
}


def _curso(**cambios) -> dict:
    curso = {
        "id": "excel-basico",
        "nombre": "Curso de Excel básico",
        "alias": ["excel basico"],
        "ficha": dict(FICHA),
        "promociones": [],
        "archivos": {"brochure": "brochure-excel"},
        "aprobado": True,
    }
    curso.update(cambios)
    return curso


def _catalogo(curso: dict, **raiz) -> dict:
    return {"cursos": [curso], **raiz}


def test_curso_aprobado_con_datos_de_prueba_se_rechaza():
    ficha = {**FICHA, "precio": "DATOS DE PRUEBA"}
    with pytest.raises(CatalogError, match="DATOS DE PRUEBA"):
        Catalog.from_dict(_catalogo(_curso(ficha=ficha)), origen="f2")


def test_por_definir_dentro_de_un_texto_tambien_se_rechaza():
    ficha = {**FICHA, "precio": "S/ 350 (por definir)"}
    with pytest.raises(CatalogError, match="por definir"):
        Catalog.from_dict(_catalogo(_curso(ficha=ficha)), origen="f2")


def test_por_definir_en_una_promocion_se_rechaza():
    promo = [{"texto": "Descuento por definir", "vence": None}]
    with pytest.raises(CatalogError, match="por definir"):
        Catalog.from_dict(_catalogo(_curso(promociones=promo)), origen="f2")


def test_con_de_prueba_true_el_mismo_curso_carga_y_el_catalogo_lo_dice():
    ficha = {**FICHA, "precio": "DATOS DE PRUEBA"}
    catalogo = Catalog.from_dict(_catalogo(_curso(ficha=ficha), de_prueba=True), origen="f2")
    assert catalogo.es_de_prueba is True
    assert catalogo.approved_by_id("excel-basico") is not None


def test_un_catalogo_normal_no_es_de_prueba():
    assert Catalog.from_dict(_catalogo(_curso()), origen="f2").es_de_prueba is False
    assert Catalog(()).es_de_prueba is False


def test_un_curso_no_aprobado_puede_tener_por_definir():
    curso = _curso(aprobado=False, ficha={**FICHA, "precio": "por definir"})
    catalogo = Catalog.from_dict(_catalogo(curso), origen="f2")
    assert [c.course_id for c in catalogo.all_courses()] == ["excel-basico"]
    assert catalogo.approved_courses() == ()


def test_de_prueba_debe_ser_booleano():
    with pytest.raises(CatalogError, match="de_prueba"):
        Catalog.from_dict(_catalogo(_curso(), de_prueba="si"), origen="f2")


def test_el_catalogo_demo_es_de_prueba_y_sus_cursos_aprobados_cargan():
    catalogo = load_catalog(RAIZ / "config" / "cursos.demo.json")
    assert catalogo.es_de_prueba is True
    assert len(catalogo.approved_courses()) == 2
