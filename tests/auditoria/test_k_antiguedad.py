"""K5 · antiguedad_maxima_minutos en Settings (config.py): por defecto 30; CHATBOT_ANTIGUEDAD_MAXIMA_MINUTOS lo cambia.

rules.antiguedad_maxima lo lee. Un mensaje de 40 minutos caduca con el valor por defecto y no con 45.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest

from chatbot import rules
from chatbot.config import Settings, load_settings
from chatbot.contracts import ChatState, Handoff
from fakes import make_catalog, msg

CHAT = "51999000005"
AHORA = datetime(2026, 12, 22, 15, 30, tzinfo=timezone.utc)  # martes 10:30 de Lima, dentro de horario
CATALOGO = make_catalog()


def _decidir(ajustes, recibido):
    estado = ChatState(chat_id=CHAT, last_inbound_at=AHORA - timedelta(minutes=1))  # sesión en curso
    decision = rules.decide([msg("k5", "hola", chat=CHAT, at=recibido)], estado, CATALOGO, AHORA, ajustes)
    return [accion.reason for accion in decision.actions if isinstance(accion, Handoff)]


def test_valor_por_defecto_es_30_minutos():
    assert Settings().antiguedad_maxima_minutos == 30
    ajustes = load_settings(environ={})
    assert ajustes.antiguedad_maxima_minutos == 30
    assert rules.antiguedad_maxima(ajustes) == timedelta(minutes=30)


def test_variable_de_entorno_cambia_el_valor():
    ajustes = load_settings(environ={"CHATBOT_ANTIGUEDAD_MAXIMA_MINUTOS": "45"})
    assert ajustes.antiguedad_maxima_minutos == 45
    assert rules.antiguedad_maxima(ajustes) == timedelta(minutes=45)


def test_valor_no_numerico_falla_en_voz_alta():
    with pytest.raises(ValueError, match="CHATBOT_ANTIGUEDAD_MAXIMA_MINUTOS"):
        load_settings(environ={"CHATBOT_ANTIGUEDAD_MAXIMA_MINUTOS": "media hora"})


def test_con_el_valor_por_defecto_un_mensaje_de_40_minutos_caduca():
    assert _decidir(load_settings(environ={}), AHORA - timedelta(minutes=40)) == ["mensaje_antiguo"]


def test_con_override_de_45_minutos_el_mismo_mensaje_si_se_responde():
    ajustes = load_settings(environ={"CHATBOT_ANTIGUEDAD_MAXIMA_MINUTOS": "45"})
    assert _decidir(ajustes, AHORA - timedelta(minutes=40)) == []
