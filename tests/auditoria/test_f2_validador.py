"""H-06 y H-15: el validador de cifras bloquea números en palabras, monedas, cantidades y porcentajes que no
están en la ficha. Antes del arreglo, "novecientos noventa y nueve", "cinco cuotas", "€ 250" y "Quedan 250 cupos"
pasaban. El artículo "un" ("por un mes") no es un número y debe pasar.
"""

from __future__ import annotations

import pytest

from chatbot.contracts import CourseSheet, Promotion
from chatbot.nlu.validator import validate_reply

FICHA = CourseSheet(
    course_id="excel-basico",
    name="Curso de Excel básico",
    aliases=("excel basico",),
    facts={
        "precio": "S/ 350",
        "inicio": "15 de enero de 2027",
        "horario": "lunes a viernes de 7:00 pm a 9:00 pm",
        "modalidad": "presencial",
        "duracion": "3 meses, 40 horas",
        "certificado": "se entrega certificado",
        "requisitos": "ninguno",
    },
    promotions=(Promotion("20% de descuento en la matrícula", "2027-01-31"),),
    assets={"brochure": "brochure-excel"},
    approved=True,
)

BLOQUEADOS_H06 = [
    "El precio es novecientos noventa y nueve soles.",  # número compuesto en palabras
    "Puede pagar en cinco cuotas.",  # cantidad de cuotas que no está en la ficha
    "Cuesta € 250.",  # símbolo del euro
    "Cuesta US$ 250.",  # dólares estadounidenses
    "Cuesta 999 dólares.",  # nombre de moneda
    "Quedan 250 cupos.",  # cupos que no están en la ficha
    "Cuesta veinte mil soles.",  # número en palabras con "mil"
    "Hay un millón de cupos.",  # "un millón" sí cuenta como número
    "El descuento es del 90 %.",  # porcentaje que no está en la ficha
    "Tiene diez semanas de práctica.",  # semanas que no están en la ficha
]

PERMITIDOS = [
    "Tendras acceso por un mes.",  # H-15: el artículo "un" no es una cifra
    "Es un curso práctico.",
    "El precio es S/ 350.",
    "Las clases empiezan el 15 de enero de 2027.",
    "Son 3 meses y 40 horas en total.",
    "El descuento del 20% vence el 31 de enero de 2027.",
]


@pytest.mark.parametrize("texto", BLOQUEADOS_H06)
def test_cifras_fuera_de_la_ficha_se_bloquean(texto):
    assert validate_reply(texto, FICHA), f"debe bloquearse: {texto!r}"


@pytest.mark.parametrize("texto", PERMITIDOS)
def test_articulos_y_datos_de_la_ficha_pasan(texto):
    assert validate_reply(texto, FICHA) == [], f"no debe bloquearse: {texto!r}"


def test_h15_tendras_acceso_por_un_mes_pasa():
    assert validate_reply("Tendras acceso por un mes.", FICHA) == []


def test_h06_la_ficha_sigue_permitiendo_su_propia_cifra():
    assert validate_reply("El precio es S/ 350.", FICHA) == []
    assert validate_reply("El precio es trescientos cincuenta soles.", FICHA) == []
