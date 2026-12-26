"""Pruebas adversariales del validador de cifras."""

from __future__ import annotations

import pytest

from chatbot.contracts import CourseSheet, Promotion
from chatbot.nlu.validator import numero_normalizado, normalizar, validate_reply


def _ficha(**overrides) -> CourseSheet:
    datos = dict(
        course_id="curso-prueba",
        name="Curso de Excel 2016",
        aliases=("excel",),
        facts={
            "precio": "S/ 250",
            "inicio": "15 de enero de 2027",
            "horario": "lunes a viernes de 7:00 pm a 9:00 pm",
            "modalidad": "presencial",
            "duracion": "3 meses, 40 horas",
            "certificado": "se entrega certificado",
            "requisitos": "ninguno",
        },
        promotions=(Promotion("20% de descuento en la matrícula", "2027-01-31"),),
        approved=True,
    )
    datos.update(overrides)
    return CourseSheet(**datos)


FICHA = _ficha()


# --- normalización -----------------------------------------------------------

def test_normaliza_espacios_despues_de_soles_y_minusculas_sin_tildes():
    assert normalizar("El precio es S/. 250 DÓLARES") == "el precio es s/250 dolares"
    assert normalizar("S/ 250") == normalizar("S/250")


def test_numeros_con_ceros_decimales_y_separadores_de_miles():
    assert numero_normalizado("250.00") == "250"
    assert numero_normalizado("250") == "250"
    assert numero_normalizado("250,5") == numero_normalizado("250.50") == "250.5"
    assert numero_normalizado("1,000") == numero_normalizado("1.000") == "1000"
    assert numero_normalizado("0.50") == "0.5"


# --- montos ------------------------------------------------------------------

@pytest.mark.parametrize(
    "cuerpo",
    [
        "El precio es S/ 250.",
        "El precio es S/250.",
        "El precio es S/250.00.",
        "Cuesta 250 soles.",
        "Cuesta doscientos cincuenta soles.",
        "Son 250 nuevos soles.",
    ],
)
def test_montos_iguales_a_la_ficha_pasan(cuerpo):
    assert validate_reply(cuerpo, FICHA) == []


@pytest.mark.parametrize(
    "cuerpo",
    [
        "El precio es S/ 260.",
        "El precio es S/260.",
        "Cuesta doscientos sesenta soles.",
        "Cuesta 2.500 soles.",
    ],
)
def test_montos_distintos_a_la_ficha_fallan(cuerpo):
    assert validate_reply(cuerpo, FICHA)


def test_moneda_debe_coincidir_aunque_el_numero_sea_el_mismo():
    assert validate_reply("Cuesta $ 250.", FICHA)
    assert validate_reply("Cuesta US$ 250.", FICHA)


def test_monto_sin_moneda_en_la_ficha_no_autoriza_monto_con_moneda():
    ficha_sin_moneda = _ficha(facts={**FICHA.facts, "precio": "250"})
    assert validate_reply("Cuesta S/ 250.", ficha_sin_moneda)
    assert validate_reply("Cuesta 250.", ficha_sin_moneda) == []


def test_separador_de_miles_en_la_ficha_se_compara_por_valor():
    ficha = _ficha(facts={**FICHA.facts, "precio": "S/ 1,200"})
    assert validate_reply("Cuesta S/1200.", ficha) == []
    assert validate_reply("Cuesta 1.200 soles.", ficha) == []
    assert validate_reply("Cuesta S/ 1.250.", ficha)


def test_decimal_con_coma_en_la_ficha():
    ficha = _ficha(facts={**FICHA.facts, "precio": "S/ 250,50"})
    assert validate_reply("Cuesta S/ 250.5.", ficha) == []


# --- porcentajes, duraciones, fechas, horas ----------------------------------

def test_porcentaje_de_promocion_pasa_y_otro_no():
    assert validate_reply("Tienes 20% de descuento.", FICHA) == []
    assert validate_reply("Tienes 20 por ciento de descuento.", FICHA) == []
    assert validate_reply("Tienes 25% de descuento.", FICHA)


@pytest.mark.parametrize("cuerpo", ["Dura 3 meses.", "Dura tres meses.", "Son 40 horas.", "Dura 40 horas."])
def test_duraciones_de_la_ficha_pasan(cuerpo):
    assert validate_reply(cuerpo, FICHA) == []


@pytest.mark.parametrize("cuerpo", ["Dura 4 meses.", "Dura 12 semanas.", "Son 50 horas.", "Son 2 clases."])
def test_duraciones_que_no_estan_en_la_ficha_fallan(cuerpo):
    assert validate_reply(cuerpo, FICHA)


@pytest.mark.parametrize(
    "cuerpo",
    [
        "Empieza el 15 de enero de 2027.",
        "Empieza el 15/01/2027.",
        "Empieza el 15-01-2027.",
        "Empieza el 2027-01-15.",
        "Empieza el 15 de enero.",
        "Empieza el quince de enero de 2027.",
    ],
)
def test_fechas_de_la_ficha_pasan(cuerpo):
    assert validate_reply(cuerpo, FICHA) == []


@pytest.mark.parametrize(
    "cuerpo",
    [
        "Empieza el 16 de enero.",
        "Empieza el 15/01/2028.",
        "Empieza el 15 de febrero de 2027.",
        "Empieza el 2027-01-16.",
    ],
)
def test_fechas_distintas_fallan(cuerpo):
    assert validate_reply(cuerpo, FICHA)


def test_fecha_de_vencimiento_de_promocion_cuenta_como_dato_de_la_ficha():
    assert validate_reply("La promoción vence el 31 de enero de 2027.", FICHA) == []
    assert validate_reply("La promoción vence el 1 de febrero de 2027.", FICHA)


@pytest.mark.parametrize("cuerpo", ["Clases a las 19:00.", "Clases a las 7 pm.", "Clases a las 7:00 p.m.", "Clases a las 7 de la noche."])
def test_horas_equivalentes_pasan(cuerpo):
    assert validate_reply(cuerpo, FICHA) == []


@pytest.mark.parametrize("cuerpo", ["Clases a las 7:00.", "Clases a las 7 am.", "Clases a las 8:00 pm.", "Clases a las 7 de la mañana."])
def test_horas_distintas_fallan(cuerpo):
    assert validate_reply(cuerpo, FICHA)


# --- números sueltos y marcadores de lista -----------------------------------

def test_numero_suelto_debe_estar_en_la_ficha_o_en_promociones():
    assert validate_reply("Tenemos 3 grupos.", FICHA) == []  # 3 meses está en la ficha
    assert validate_reply("Tenemos 8 grupos.", FICHA)  # el 8 no aparece en ningún dato


def test_nombre_del_curso_con_numero_no_es_violacion():
    assert validate_reply("Curso de Excel 2016: inscripciones abiertas.", FICHA) == []


def test_marcadores_de_lista_sin_ficha_no_son_violacion():
    cuerpo = "Puedes elegir:\n1. Excel básico\n2) Excel avanzado\n9. Power BI"
    assert validate_reply(cuerpo, None) == []


def test_marcador_de_dos_digitos_no_es_marcador():
    assert validate_reply("10. Excel básico", None)


def test_numero_al_inicio_de_linea_sin_puntuacion_no_es_marcador():
    assert validate_reply("2 clases a la semana", None)


def test_decimal_al_inicio_de_linea_no_es_marcador():
    assert validate_reply("1.5 horas de práctica", None)


def test_cero_no_es_marcador_de_lista():
    assert validate_reply("0. Inicio", None)


def test_marcador_no_perdona_otros_numeros_de_la_misma_linea():
    assert validate_reply("1. Excel 2016", None)
    assert validate_reply("1. Excel básico", None) == []


# --- sin ficha y ficha no aprobada -------------------------------------------

def test_sin_ficha_cualquier_cifra_es_violacion():
    assert validate_reply("El precio es S/ 250.", None)
    assert validate_reply("Hay 20% de descuento.", None)
    assert validate_reply("Empieza el 15 de enero.", None)
    assert validate_reply("Dura 3 meses.", None)


def test_ficha_no_aprobada_cuenta_como_sin_ficha():
    ficha_borrador = _ficha(approved=False)
    assert validate_reply("El precio es S/ 250.", ficha_borrador)


def test_texto_sin_cifras_pasa_sin_ficha():
    assert validate_reply("Hola, bienvenido al centro. ¿En qué curso te puedo ayudar?", None) == []
    assert validate_reply("Un asesor te responde en el horario de atención.", None) == []


def test_cuerpo_vacio_no_tiene_violaciones():
    assert validate_reply("", FICHA) == []
    assert validate_reply("", None) == []


def test_varias_violaciones_se_reportan_sin_repetir():
    violaciones = validate_reply("Cuesta S/ 999 y S/ 999.", FICHA)
    assert len(violaciones) == 1
