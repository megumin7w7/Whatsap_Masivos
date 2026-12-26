"""Funciones puras: elección de curso en la lista, piloto nocturno, banco de frases y guardia de cifras."""

from __future__ import annotations

import copy
import json
from datetime import UTC, datetime, time

import pytest

from chatbot import rules
from chatbot.bot import construir_guardia
from chatbot.config import RAIZ, Frases, FrasesError, cargar_frases, frases_por_defecto
from fakes import make_catalog, make_settings


# --- elección de curso en la lista numerada ----------------------------------------

@pytest.mark.parametrize(
    "texto, tipo, curso",
    [
        ("1", "curso", "excel-basico"),
        ("A", "curso", "excel-basico"),
        ("el primero", "curso", "excel-basico"),
        ("curso a", "curso", "excel-basico"),
        ("Excel basico", "curso", "excel-basico"),
        ("curso de excel", "curso", "excel-basico"),
        ("2", "curso", "gestion-proyectos"),
        ("el segundo", "curso", "gestion-proyectos"),
        ("b", "curso", "gestion-proyectos"),
        ("no", "no", None),
        ("después", "despues", None),
        ("despues luego", "despues", None),
        ("sí", "si", None),
        ("dale", "si", None),
        ("tal vez", "desconocido", None),
        ("", "desconocido", None),
    ],
)
def test_interpretar_eleccion(texto, tipo, curso):
    eleccion = rules.interpretar_eleccion(texto, make_catalog())
    assert eleccion.tipo == tipo
    assert (eleccion.curso.course_id if eleccion.curso else None) == curso


def test_la_lista_solo_numera_cursos_aprobados():
    # el curso "python" no está aprobado: no puede ocupar el lugar 3 de la lista
    eleccion = rules.interpretar_eleccion("3", make_catalog())
    assert eleccion.tipo == "desconocido"


# --- piloto nocturno -----------------------------------------------------------------

LUNES_10 = datetime(2026, 12, 21, 15, 0, tzinfo=UTC)  # 10:00 Lima, dentro de horario
LUNES_20 = datetime(2026, 12, 22, 1, 0, tzinfo=UTC)  # 20:00 Lima, fuera de horario


def test_pilot_allows_dentro_de_horario_siempre_permite():
    cfg = make_settings()
    assert rules.pilot_allows(LUNES_10, None, cfg) is True
    assert rules.pilot_allows(LUNES_10, "excel-basico", cfg) is True


def test_pilot_allows_fuera_de_horario_sin_piloto_no_permite():
    cfg = make_settings(piloto_nocturno_activo=False, piloto_cursos=("excel-basico",))
    assert rules.pilot_allows(LUNES_20, "excel-basico", cfg) is False


def test_pilot_allows_fuera_de_horario_solo_para_cursos_del_piloto():
    cfg = make_settings(piloto_nocturno_activo=True, piloto_cursos=("excel-basico",))
    assert rules.pilot_allows(LUNES_20, "excel-basico", cfg) is True
    assert rules.pilot_allows(LUNES_20, "gestion-proyectos", cfg) is False
    assert rules.pilot_allows(LUNES_20, None, cfg) is False


def test_pilot_allows_respeta_el_horario_configurado():
    cfg = make_settings(business_open=time(8, 0), business_close=time(21, 0))
    assert rules.en_horario(LUNES_20, cfg) is True  # 20:00 Lima entra en 08:00-21:00


def test_la_configuracion_rechaza_piloto_activo_sin_cursos():
    from chatbot.config import validate

    with pytest.raises(ValueError):
        validate(make_settings(piloto_nocturno_activo=True, piloto_cursos=()))


# --- banco de frases -------------------------------------------------------------------

def _datos_reales() -> dict:
    return json.loads((RAIZ / "config" / "frases.json").read_text(encoding="utf-8"))


def test_el_banco_de_frases_del_repo_es_valido():
    fr = frases_por_defecto()
    assert fr.texto("bienvenida", saludo="Buenas tardes", centro_al="al centro", centro_del="del centro")
    assert len(fr.dias_semana()) == 7
    info = fr.texto(
        "info_curso", nombre="Excel", precio="S/ 1", inicio="enero", horario="lunes", modalidad="presencial",
        duracion="8 semanas", certificado="sí", requisitos="ninguno",
    )
    assert "{" not in info and "S/ 1" in info


def test_cargar_frases_reporta_el_archivo_si_no_existe(tmp_path):
    with pytest.raises(FrasesError, match="no existe"):
        cargar_frases(tmp_path / "no.json")


def test_placeholder_desconocido_es_error():
    datos = _datos_reales()
    datos["bienvenida"] = "{saludo}, bienvenido {centro_al}. {xyz}"
    with pytest.raises(FrasesError):
        Frases(datos, origen="prueba")


def test_placeholder_no_permitido_en_esa_frase_es_error():
    datos = _datos_reales()
    datos["bienvenida"] = "{saludo}, bienvenido {centro_al}. Precio {precio}."  # precio no va en bienvenida
    with pytest.raises(FrasesError):
        Frases(datos, origen="prueba")


def test_cifra_literal_en_una_frase_es_error():
    datos = _datos_reales()
    datos["gracias"] = "Gracias, tienes 3 cupos reservados."
    with pytest.raises(FrasesError):
        Frases(datos, origen="prueba")


def test_clave_desconocida_es_error():
    datos = copy.deepcopy(_datos_reales())
    datos["clave_inventada"] = "hola"
    with pytest.raises(FrasesError):
        Frases(datos, origen="prueba")


def test_faltar_una_clave_obligatoria_es_error():
    datos = copy.deepcopy(_datos_reales())
    del datos["nlu"]
    with pytest.raises(FrasesError):
        Frases(datos, origen="prueba")


def test_dias_de_la_semana_deben_ser_siete():
    datos = copy.deepcopy(_datos_reales())
    datos["dias_semana"] = datos["dias_semana"][:6]
    with pytest.raises(FrasesError):
        Frases(datos, origen="prueba")


# --- guardia de cifras -------------------------------------------------------------------

def test_guardia_acepta_cifras_de_la_ficha_del_curso_y_el_horario_del_centro():
    cat = make_catalog()
    cfg = make_settings()
    guardia = construir_guardia(cat, cfg)
    curso = cat.approved_by_id("excel-basico")
    assert guardia("El precio de Excel básico es S/ 350.", curso) == []
    assert guardia("Atendemos de 09:00 a 19:00.", curso) == []


def test_guardia_rechaza_una_cifra_que_no_esta_en_la_ficha():
    cat = make_catalog()
    guardia = construir_guardia(cat, make_settings())
    curso = cat.approved_by_id("excel-basico")
    assert guardia("El precio de Excel básico es S/ 999.", curso) != []


def test_guardia_sin_curso_usa_las_fichas_aprobadas():
    cat = make_catalog()
    guardia = construir_guardia(cat, make_settings())
    assert guardia("El precio de gestión es S/ 500.", None) == []  # cifra de una ficha aprobada
    assert guardia("Cuesta S/ 999.", None) != []  # ninguna ficha lo dice
    assert guardia("Te responderá mañana a las 09:00.", None) == []  # horario del centro
