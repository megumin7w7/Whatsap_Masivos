"""K3 · Negación antes de la palabra de traspaso (rules.py, solo la detección de negación).

Una negación (no, ni, sin, nunca, jamas, ningún...) anula la palabra de traspaso que sigue si está dentro de las
6 palabras anteriores y en la misma cláusula. Separan cláusulas: comas, puntos, ! ; ? y "pero".

Decisión de esta corrección, fuera de la lista original: "sino", "sin embargo" y "no obstante" también separan
cláusulas. Con una ventana de 6 palabras, sin esto "no quiero info sino un asesor" y "no tengo reclamo sin embargo
quiero asesor" dejarían de pasar a asesor.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest

from chatbot import rules
from chatbot.contracts import ChatState, Handoff
from fakes import make_catalog, make_settings, msg

CHAT = "51999000007"
AHORA = datetime(2026, 12, 22, 15, 30, tzinfo=timezone.utc)  # martes 10:30 de Lima, dentro de horario
CATALOGO = make_catalog()
SETTINGS = make_settings()


def _motivos(texto: str) -> list[str]:
    estado = ChatState(chat_id=CHAT, last_inbound_at=AHORA - timedelta(minutes=1))  # sesión en curso
    decision = rules.decide([msg("k3", texto, chat=CHAT, at=AHORA)], estado, CATALOGO, AHORA, SETTINGS)
    return [accion.reason for accion in decision.actions if isinstance(accion, Handoff)]


# --- los casos del encargo ----------------------------------------------------------------------


@pytest.mark.parametrize(
    "texto",
    [
        "quiero hablar con un asesor",
        "hablar con una persona por favor",
        "no me respondieron, quiero un asesor",
        "no, gracias. Quiero un asesor",
    ],
)
def test_pedido_sin_negacion_pasa_a_asesor(texto):
    assert _motivos(texto) == ["pidio_asesor"]


@pytest.mark.parametrize(
    "texto",
    [
        "no quiero hablar con un asesor",
        "no tengo reclamo",
        "no tengo queja",
        "no quiero ninguna persona, solo info",
    ],
)
def test_pedido_negado_no_pasa_a_asesor(texto):
    assert _motivos(texto) == []


# --- cláusulas: signos y "pero" ------------------------------------------------------------------


@pytest.mark.parametrize(
    "texto",
    [
        "no tengo reclamo, quiero asesor",
        "no tengo reclamo. quiero asesor",
        "no tengo reclamo! quiero asesor",
        "no tengo reclamo; quiero asesor",
        "no tengo reclamo? quiero asesor",
        "no tengo reclamo pero quiero asesor",
        "no tengo reclamo PERO quiero asesor",
    ],
)
def test_signos_y_pero_separan_clausulas(texto):
    assert _motivos(texto) == ["pidio_asesor"]


def test_pero_corta_la_negacion_antes_de_la_clausula_afirmada():
    assert _motivos("no quiero info pero quiero un asesor") == ["pidio_asesor"]


def test_pero_no_negado_queda_el_motivo_de_la_clausula_afirmada():
    assert _motivos("no quiero asesor pero quiero poner un reclamo") == ["reclamo"]


def test_pero_no_se_pega_a_otras_palabras():
    # "perorata" no es "pero": la negación sigue dentro de la misma cláusula.
    assert _motivos("no quiero perorata asesor") == []


def test_negacion_con_mayusculas_y_acentos_tambien_cuenta():
    assert _motivos("NO QUIERO HABLAR CON UN ASESOR") == []
    assert _motivos("No tengo Reclamó") == []


# --- ventana de palabras -------------------------------------------------------------------------


def test_la_negacion_alcanza_hasta_seis_palabras_antes_del_traspaso():
    seis = "no " + " ".join(["uno"] * 5) + " asesor"  # "no" queda a 6 palabras
    assert _motivos(seis) == []


def test_una_negacion_a_siete_palabras_ya_no_cuenta():
    siete = "no " + " ".join(["uno"] * 6) + " asesor"  # "no" queda a 7 palabras
    assert _motivos(siete) == ["pidio_asesor"]


# --- decisiones fuera de la lista original -------------------------------------------------------


@pytest.mark.parametrize(
    "texto",
    [
        "no quiero info sino un asesor",
        "sin embargo quiero hablar con un asesor",
        "no obstante quiero un asesor",
        "no tengo reclamo sin embargo quiero asesor",
        "no tengo reclamo no obstante quiero asesor",
    ],
)
def test_sino_sin_embargo_y_no_obstante_separan_clausulas(texto):
    assert _motivos(texto) == ["pidio_asesor"]


def test_sino_no_quita_la_negacion_de_lo_que_va_antes():
    assert _motivos("no quiero asesor sino info") == []
