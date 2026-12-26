"""config/cursos.demo.json: catálogo de prueba. Cada clave de archivo existe en materiales/ y es material de prueba."""

from __future__ import annotations

import json

from chatbot.catalog import FICHA_CLAVES, load_catalog
from chatbot.config import RAIZ
from chatbot.materiales import es_material_de_prueba, ruta_de_material

DEMO = RAIZ / "config" / "cursos.demo.json"
MATERIALES = RAIZ / "materiales"


def _datos() -> dict:
    return json.loads(DEMO.read_text(encoding="utf-8"))


def test_el_catalogo_demo_dice_que_no_se_usa_con_clientes():
    nota = _datos()["_nota"]
    assert "DATOS DE PRUEBA" in nota
    assert "NO SE USA CON CLIENTES" in nota


def test_dos_cursos_aprobados_con_fichas_de_prueba():
    aprobados = load_catalog(DEMO).approved_courses()
    assert len(aprobados) == 2
    for curso in aprobados:
        assert curso.name.startswith("Curso ficticio")
        assert set(curso.facts) == set(FICHA_CLAVES), "la ficha tiene los siete campos"
        assert all(valor == "DATOS DE PRUEBA" for valor in curso.facts.values())


def test_cada_clave_de_archivo_existe_y_es_material_de_prueba():
    for curso in _datos()["cursos"]:
        assert curso["aprobado"] is True
        assert "brochure" in curso["archivos"]
        for rol, clave in curso["archivos"].items():
            ruta = ruta_de_material(clave, MATERIALES, rol)  # falla si no existe o hay más de uno
            assert ruta.suffix == ".pdf", f"{clave} debe ser un PDF de prueba"
            assert es_material_de_prueba(ruta), f"{ruta.name} debe llevar la marca MATERIAL DE PRUEBA"
