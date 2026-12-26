"""Catálogo: validación de esquema, cursos no aprobados, promociones vencidas, búsqueda y render."""

from __future__ import annotations

import copy
import re
from datetime import datetime, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest

from chatbot.catalog import CatalogError, Catalog, load_catalog, normalize, render_course_info
from chatbot.contracts import Referral

from fakes import CATALOGO_PRUEBA, make_catalog

RAIZ = Path(__file__).resolve().parents[1]
LIMA = ZoneInfo("America/Lima")


def _con(cambios: dict) -> dict:
    data = copy.deepcopy(CATALOGO_PRUEBA)
    for ruta, valor in cambios.items():
        curso_idx, campo = ruta
        if valor is ...:
            del data["cursos"][curso_idx][campo]
        else:
            data["cursos"][curso_idx][campo] = valor
    return data


@pytest.mark.parametrize(
    "data, fragmento",
    [
        ([], "la raíz debe ser un objeto"),
        ({}, "falta la lista 'cursos'"),
        ({"cursos": [], "otra": 1}, "clave desconocida en la raíz"),
        (_con({(0, "ficha"): ...}), "falta 'ficha'"),
        (_con({(0, "precioo"): 1}), "clave desconocida"),
        (_con({(0, "id"): "Excel Básico"}), "use minúsculas"),
        (_con({(0, "alias"): []}), "al menos un alias"),
        (_con({(0, "alias"): ["  "]}), "debe ser texto no vacío"),
        (_con({(0, "aprobado"): "si"}), "debe ser true o false"),
        (_con({(0, "ficha"): {"precio": "S/ 1"}}), "falta 'inicio'"),
        (_con({(1, "archivos"): {"brochure": "b", "pdf": "x"}}), "rol desconocido"),
        (_con({(1, "archivos"): {}}), "sin archivo 'brochure'"),
        (_con({(0, "promociones"): [{"texto": "x", "vence": "2026-13-01"}]}), "fecha inválida"),
        (_con({(0, "promociones"): [{"texto": "x"}]}), "debe tener 'texto' y 'vence'"),
        (_con({(0, "promociones"): [{"texto": "x", "vence": None, "extra": 1}]}), "clave desconocida"),
    ],
)
def test_schema_errors_fail_loudly(data, fragmento):
    with pytest.raises(CatalogError, match=re.escape(fragmento)):
        Catalog.from_dict(data, origen="prueba")


def test_approved_course_with_placeholder_fails():
    data = _con({(0, "ficha"): dict(CATALOGO_PRUEBA["cursos"][0]["ficha"], precio="por definir")})
    with pytest.raises(CatalogError, match="por definir"):
        Catalog.from_dict(data)


def test_duplicate_ids_and_aliases_fail():
    dup_id = copy.deepcopy(CATALOGO_PRUEBA)
    dup_id["cursos"][1]["id"] = "excel-basico"
    with pytest.raises(CatalogError, match="id de curso repetido"):
        Catalog.from_dict(dup_id)
    dup_alias = copy.deepcopy(CATALOGO_PRUEBA)
    dup_alias["cursos"][1]["alias"] = ["curso de excel"]
    with pytest.raises(CatalogError, match="aparece en"):
        Catalog.from_dict(dup_alias)


def test_invalid_json_and_missing_file_fail(tmp_path):
    malo = tmp_path / "malo.json"
    malo.write_text("{no es json", encoding="utf-8")
    with pytest.raises(CatalogError, match="JSON inválido"):
        load_catalog(malo)
    with pytest.raises(CatalogError, match="no existe el catálogo"):
        load_catalog(tmp_path / "no-existe.json")


def test_example_catalog_loads_with_no_approved_courses():
    catalogo = load_catalog(RAIZ / "data" / "cursos.ejemplo.json")
    assert len(catalogo.all_courses()) == 3
    assert catalogo.approved_courses() == ()
    assert catalogo.find_by_text("curso a") is None


def test_unapproved_courses_are_never_used():
    catalogo = make_catalog()
    assert [c.course_id for c in catalogo.approved_courses()] == ["excel-basico", "gestion-proyectos"]
    assert catalogo.find_by_text("quiero info de python") is None
    assert catalogo.find_by_text("programacion python") is None
    assert catalogo.find_by_referral(Referral(headline="Python (no aprobado)")) is None
    assert catalogo.approved_by_id("python") is None
    python = next(c for c in catalogo.all_courses() if c.course_id == "python")
    with pytest.raises(CatalogError, match="no aprobado"):
        render_course_info(python, datetime(2026, 12, 21, 15, tzinfo=timezone.utc))


def test_expired_promotions_are_excluded_and_boundary_is_inclusive():
    catalogo = make_catalog()
    curso = catalogo.approved_by_id("excel-basico")
    dentro = render_course_info(curso, datetime(2026, 12, 31, 12, 0, tzinfo=LIMA))
    assert "10% de descuento" in dentro  # vence el 31: aún vigente ese día
    assert "Promo sin fecha" in dentro
    assert "Promo vencida" not in dentro  # venció el 20
    despues = render_course_info(curso, datetime(2027, 1, 1, 0, 30, tzinfo=LIMA))
    assert "10% de descuento" not in despues
    assert "Promo sin fecha" in despues


def test_expiry_uses_lima_date_not_utc():
    catalogo = make_catalog()
    curso = catalogo.approved_by_id("excel-basico")
    # 2027-01-01 04:30 UTC = 2026-12-31 23:30 en Lima: la promo todavía vale.
    assert "10% de descuento" in render_course_info(curso, datetime(2027, 1, 1, 4, 30, tzinfo=timezone.utc))
    # 2027-01-01 05:30 UTC = 2027-01-01 00:30 en Lima: ya venció.
    assert "10% de descuento" not in render_course_info(curso, datetime(2027, 1, 1, 5, 30, tzinfo=timezone.utc))


def test_render_uses_only_sheet_strings():
    catalogo = make_catalog()
    curso = catalogo.approved_by_id("excel-basico")
    texto = render_course_info(curso, datetime(2026, 12, 21, 15, tzinfo=timezone.utc))
    fuente = " ".join([curso.name, *curso.facts.values(), *(p.text for p in curso.promotions)])
    cifras_texto = re.findall(r"\d+", texto)
    cifras_fuente = set(re.findall(r"\d+", fuente))
    assert cifras_texto and set(cifras_texto) <= cifras_fuente
    for valor in curso.facts.values():
        assert valor in texto


def test_accent_insensitive_matching_and_normalize():
    catalogo = make_catalog()
    assert normalize("  Devolución  ¿Información?  ") == "devolucion informacion"
    assert catalogo.find_by_text("quiero info de GESTIÓN de Proyectos").course_id == "gestion-proyectos"
    assert catalogo.find_by_text("gestion de proyectos").course_id == "gestion-proyectos"


def test_text_naming_two_courses_returns_none():
    catalogo = make_catalog()
    assert catalogo.find_by_text("quiero excel basico y gestion de proyectos") is None


def test_longest_alias_wins_over_shorter_overlap():
    data = {
        "cursos": [
            {"id": "excel", "nombre": "Excel", "alias": ["excel"], "ficha": dict(CATALOGO_PRUEBA["cursos"][0]["ficha"]),
             "archivos": {"brochure": "b"}, "aprobado": True},
            {"id": "excel-avanzado", "nombre": "Excel avanzado", "alias": ["excel avanzado"],
             "ficha": dict(CATALOGO_PRUEBA["cursos"][0]["ficha"]), "archivos": {"brochure": "b"}, "aprobado": True},
        ]
    }
    catalogo = Catalog.from_dict(data)
    assert catalogo.find_by_text("quiero excel avanzado").course_id == "excel-avanzado"
    assert catalogo.find_by_text("quiero excel").course_id == "excel"


def test_no_match_and_referral_headline():
    catalogo = make_catalog()
    assert catalogo.find_by_text("hola, buenas tardes") is None
    assert catalogo.find_by_referral(None) is None
    assert catalogo.find_by_referral(Referral(headline=None)) is None
    assert catalogo.find_by_referral(Referral(headline="Curso de Excel")).course_id == "excel-basico"
