"""Extracción de datos del cliente: número de personas y fecha de interés. Funciones puras."""

from __future__ import annotations

from datetime import date

import pytest

from chatbot.nlu.extraccion import extraer_fecha_interes, extraer_personas

HOY = date(2026, 12, 23)


@pytest.mark.parametrize(
    "texto, esperado",
    [
        ("somos 3", 3),
        ("somos tres", 3),
        ("para 2 personas", 2),
        ("2 personas", 2),
        ("3 alumnos", 3),
        ("hola", None),
        ("somos 0", None),
        ("somos 60", None),
    ],
)
def test_extraer_personas(texto, esperado):
    assert extraer_personas(texto) == esperado


@pytest.mark.parametrize(
    "texto, etiqueta, fecha",
    [
        ("quiero empezar mañana", "mañana", date(2026, 12, 24)),
        ("pasado mañana", "pasado mañana", date(2026, 12, 25)),
        ("hoy", "hoy", date(2026, 12, 23)),
        ("el 15 de enero", "15 de enero", date(2027, 1, 15)),
        ("el 15 de enero de 2027", "15 de enero", date(2027, 1, 15)),
        ("el lunes", "el lunes", date(2026, 12, 28)),
    ],
)
def test_extraer_fecha_exacta(texto, etiqueta, fecha):
    interes = extraer_fecha_interes(texto, HOY)
    assert interes is not None
    assert interes.etiqueta == etiqueta
    assert interes.fecha == fecha


def test_mes_sin_dia_toma_el_proximo_ano_si_ya_paso():
    interes = extraer_fecha_interes("en enero", HOY)  # enero ya pasó en 2026: es enero de 2027
    assert interes is not None
    assert (interes.mes, interes.anio, interes.fecha) == (1, 2027, None)


def test_la_manana_no_es_la_fecha_manana():
    assert extraer_fecha_interes("para la mañana", HOY) is None


def test_sin_fecha_devuelve_none():
    assert extraer_fecha_interes("no sé todavía", HOY) is None
