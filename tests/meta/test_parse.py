"""Parseo de webhooks: tipos de mensaje, referral, estados, datos faltantes y tipos desconocidos."""

import copy
import json
from datetime import datetime, timezone
from pathlib import Path

from chatbot.contracts import MessageKind, Referral
from chatbot.meta.parse import parse_webhook

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures" / "meta"
PHONE_NUMBER_ID = "111111111111111"
# 2026-12-21 15:00 UTC (lunes 10:00 en Lima); el timestamp del ejemplo es 1797865200.
FECHA_EJEMPLO = datetime(2026, 12, 21, 15, 0, tzinfo=timezone.utc)


def cargar(nombre: str) -> dict:
    return json.loads((FIXTURES / nombre).read_text(encoding="utf-8"))


def test_texto_con_referral_del_anuncio():
    resultado = parse_webhook(cargar("webhook_texto_anuncio.json"), phone_number_id=PHONE_NUMBER_ID)
    assert len(resultado.messages) == 1
    mensaje = resultado.messages[0]
    assert mensaje.external_id == "wamid.EJEMPLO_TEXTO_ANUNCIO_1"
    assert mensaje.chat_id == "51999000001"
    assert mensaje.kind is MessageKind.TEXT
    assert mensaje.text == "Hola, quiero info del curso de excel"
    assert mensaje.media_id is None
    assert mensaje.referral == Referral(
        source_url="https://fb.me/EJEMPLO_ANUNCIO",
        headline="Curso de Excel básico",
        ctwa_clid="EJEMPLO_CTWA_CLID",
    )
    assert mensaje.received_at == FECHA_EJEMPLO
    assert mensaje.received_at.utcoffset().total_seconds() == 0
    assert (resultado.statuses, resultado.skipped, resultado.foreign) == (0, 0, 0)


def test_audio_imagen_video_y_documento_con_sus_ids_y_pies():
    mensajes = parse_webhook(cargar("webhook_multimedia.json")).messages
    assert [m.kind for m in mensajes] == [
        MessageKind.AUDIO,
        MessageKind.IMAGE,
        MessageKind.VIDEO,
        MessageKind.DOCUMENT,
    ]
    assert [m.media_id for m in mensajes] == [
        "EJEMPLO_MEDIA_AUDIO",
        "EJEMPLO_MEDIA_IMAGEN",
        "EJEMPLO_MEDIA_VIDEO",
        "EJEMPLO_MEDIA_DOCUMENTO",
    ]
    # El pie de foto se lee como texto; el audio no tiene pie.
    assert [m.text for m in mensajes] == ["", "Pie de foto de ejemplo", "", "Documento de ejemplo"]
    assert all(m.referral is None for m in mensajes)
    assert mensajes[-1].received_at == FECHA_EJEMPLO.replace(second=4)


def test_eventos_de_estado_se_cuentan_y_no_son_mensajes():
    resultado = parse_webhook(cargar("webhook_estados.json"), phone_number_id=PHONE_NUMBER_ID)
    assert resultado.messages == ()
    assert resultado.statuses == 3
    assert resultado.skipped == 0


def test_tipos_desconocidos_y_datos_faltantes_no_rompen_el_lote():
    resultado = parse_webhook(cargar("webhook_tipos_mixtos.json"))
    # El sticker tiene tipo propio desde la corrección de H-14 (antes era OTHER).
    assert [m.kind for m in resultado.messages] == [MessageKind.OTHER, MessageKind.STICKER, MessageKind.TEXT]
    assert resultado.messages[-1].text == "Precio del curso de excel"
    assert resultado.messages[0].text == ""
    # Se omiten el mensaje sin timestamp y el mensaje sin id.
    assert resultado.skipped == 2


def test_numero_ajeno_se_ignora_cuando_se_indica_el_nuestro():
    payload = cargar("webhook_otro_numero.json")
    ignorado = parse_webhook(payload, phone_number_id=PHONE_NUMBER_ID)
    assert ignorado.messages == ()
    assert ignorado.foreign == 1
    sin_filtro = parse_webhook(payload)
    assert len(sin_filtro.messages) == 1


def test_otro_objeto_de_meta_se_ignora():
    resultado = parse_webhook(cargar("webhook_otro_objeto.json"))
    assert resultado.messages == ()
    assert resultado.foreign == 1


def test_raiz_que_no_es_objeto_se_omite():
    resultado = parse_webhook([1, 2, 3])
    assert resultado.messages == ()
    assert resultado.skipped == 1


def test_mensaje_que_no_es_objeto_se_omite_sin_afectar_a_los_demas():
    payload = cargar("webhook_texto_anuncio.json")
    value = payload["entry"][0]["changes"][0]["value"]
    value["messages"].insert(0, "texto suelto")
    resultado = parse_webhook(payload)
    assert len(resultado.messages) == 1
    assert resultado.skipped == 1


def test_timestamp_invalido_se_omite():
    payload = cargar("webhook_texto_anuncio.json")
    payload["entry"][0]["changes"][0]["value"]["messages"][0]["timestamp"] = "ayer"
    resultado = parse_webhook(payload)
    assert resultado.messages == ()
    assert resultado.skipped == 1


def test_messages_que_no_es_lista_se_cuenta_como_omitido():
    payload = cargar("webhook_texto_anuncio.json")
    payload["entry"][0]["changes"][0]["value"]["messages"] = "no es lista"
    resultado = parse_webhook(payload)
    assert resultado.messages == ()
    assert resultado.skipped == 1


def test_cambio_sin_value_se_cuenta_como_omitido():
    payload = copy.deepcopy(cargar("webhook_texto_anuncio.json"))
    payload["entry"][0]["changes"].append({"field": "messages"})
    resultado = parse_webhook(payload)
    assert len(resultado.messages) == 1
    assert resultado.skipped == 1


def test_referral_vacio_no_crea_referral():
    payload = cargar("webhook_texto_anuncio.json")
    payload["entry"][0]["changes"][0]["value"]["messages"][0]["referral"] = {}
    assert parse_webhook(payload).messages[0].referral is None


def test_texto_sin_cuerpo_queda_vacio_y_no_rompe():
    payload = cargar("webhook_texto_anuncio.json")
    payload["entry"][0]["changes"][0]["value"]["messages"][0]["text"] = {}
    mensaje = parse_webhook(payload).messages[0]
    assert mensaje.kind is MessageKind.TEXT
    assert mensaje.text == ""
