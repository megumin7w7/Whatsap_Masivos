"""F1 · H-15 (negación antes del traspaso), H-14 (stickers, reacciones y tipos no soportados) y H-03 (antigüedad
en la decisión).

- H-15: "no tengo reclamo" ya no pasa a un asesor; "tengo un reclamo" sigue pasando. Antes: probe p1, "no tengo
  reclamo" -> Handoff:reclamo.
- H-14: un sticker o una reacción no recibe respuesta, y un tipo no soportado recibe "Recibí tu mensaje..." (nunca
  "archivo"). Antes: probe S4b, "Recibí tu archivo...".
- H-03: un mensaje de más de 30 minutos no se responde y abre un solo caso mensaje_antiguo por chat.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest

from chatbot import rules
from chatbot.contracts import ChatState, Handoff, MessageKind, OutboundText
from fakes import make_catalog, make_settings, msg

CHAT = "51999000001"
AHORA = datetime(2026, 12, 22, 15, 30, tzinfo=timezone.utc)  # martes 10:30 de Lima, dentro de horario
CATALOGO = make_catalog()
SETTINGS = make_settings()


def _estado() -> ChatState:
    return ChatState(chat_id=CHAT, last_inbound_at=AHORA - timedelta(minutes=1))  # sesión en curso: sin saludo


def _lote(textos, *, recibido=AHORA, kinds=None):
    kinds = kinds or [MessageKind.TEXT] * len(textos)
    return [msg(f"r{i}", texto, chat=CHAT, kind=kinds[i], at=recibido) for i, texto in enumerate(textos)]


def _decidir(textos, *, recibido=AHORA, kinds=None, estado=None):
    return rules.decide(_lote(textos, recibido=recibido, kinds=kinds), estado or _estado(), CATALOGO, AHORA, SETTINGS)


def _motivos(decision) -> list[str]:
    return [accion.reason for accion in decision.actions if isinstance(accion, Handoff)]


def _textos(decision) -> list[str]:
    return [accion.body for accion in decision.actions if isinstance(accion, OutboundText)]


# --- H-15: negaciones antes del traspaso ---------------------------------------------------------


@pytest.mark.parametrize("texto", ["no tengo reclamo", "no tengo ningún reclamo", "no tengo queja", "sin reclamos ni quejas"])
def test_negado_no_dispara_traspaso_por_reclamo_ni_queja(texto):
    decision = _decidir([texto])
    assert "reclamo" not in _motivos(decision)
    assert "queja" not in _motivos(decision)


@pytest.mark.parametrize(
    "texto, motivo",
    [("tengo un reclamo", "reclamo"), ("quiero poner una queja", "queja"), ("quiero hablar con un asesor", "pidio_asesor")],
)
def test_pedido_afirmado_sigue_pasando_a_un_asesor(texto, motivo):
    assert motivo in _motivos(_decidir([texto]))


def test_la_negacion_no_cruza_la_coma_ni_el_punto():
    decision = _decidir(["no, gracias. Quiero hablar con un asesor"])
    assert _motivos(decision) == ["pidio_asesor"]


# --- H-14: stickers, reacciones y tipos no soportados --------------------------------------------


@pytest.mark.parametrize("tipo", [MessageKind.STICKER, MessageKind.REACTION])
def test_sticker_y_reaccion_no_reciben_respuesta_ni_caso(tipo):
    decision = _decidir([""], kinds=[tipo])
    assert decision.actions == ()
    assert decision.state.handoff_open is False


def test_tipo_no_soportado_recibe_frase_sin_la_palabra_archivo():
    decision = _decidir([""], kinds=[MessageKind.OTHER])
    (texto,) = _textos(decision)
    assert texto.startswith("Recibí tu mensaje")
    assert "archivo" not in texto


# --- H-03: antigüedad en la decisión -------------------------------------------------------------


def test_el_umbral_por_defecto_es_30_minutos():
    assert rules.antiguedad_maxima(SETTINGS) == timedelta(minutes=30)


def test_mensaje_de_mas_de_30_minutos_no_se_responde_y_abre_un_caso():
    decision = _decidir(["info del curso de excel basico"], recibido=AHORA - timedelta(minutes=31))
    assert _motivos(decision) == ["mensaje_antiguo"]
    assert _textos(decision) == []
    assert decision.state.handoff_open is True
    assert "de más de 30 min" in decision.actions[0].summary


def test_mensaje_de_29_minutos_sigue_recibiendo_respuesta():
    decision = _decidir(["info del curso de excel basico"], recibido=AHORA - timedelta(minutes=29))
    assert "mensaje_antiguo" not in _motivos(decision)
    assert any("Excel básico" in texto for texto in _textos(decision))


def test_varios_mensajes_viejos_del_mismo_chat_producen_un_solo_caso():
    decision = _decidir(["hola", "info", "precio"], recibido=AHORA - timedelta(hours=3))
    assert _motivos(decision) == ["mensaje_antiguo"]
    assert "3 mensajes" in decision.actions[0].summary
