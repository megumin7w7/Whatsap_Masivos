"""Tienda SQLite: dedup, estado con JSON y fechas, cola FIFO por chat, escritura atómica y persistencia."""

from __future__ import annotations

from datetime import timedelta, timezone

import pytest

from chatbot.contracts import ChatState, Handoff, MessageKind, OutboundFile, OutboundText
from chatbot.store import Store, from_db, state_from_json, state_to_json, to_db

from fakes import EN_HORARIO_UTC, msg

CHAT_A = "51999000001"
CHAT_B = "51999000002"


@pytest.fixture
def store(tmp_path):
    tienda = Store(tmp_path / "prueba.db")
    yield tienda
    tienda.close()


def test_state_round_trips_through_json_with_aware_datetimes():
    estado = ChatState(
        chat_id=CHAT_A,
        course_id="excel-basico",
        handoff_open=True,
        bot_paused=False,
        unknown_count=1,
        last_inbound_at=EN_HORARIO_UTC.astimezone(timezone(timedelta(hours=-5))),
        awaiting_course=True,
    )
    recuperado = state_from_json(state_to_json(estado))
    assert recuperado == estado
    assert recuperado.last_inbound_at.tzinfo is not None
    assert recuperado.last_inbound_at == EN_HORARIO_UTC


def test_state_json_without_new_field_uses_default():
    recuperado = state_from_json('{"chat_id": "51999000001", "last_inbound_at": null}')
    assert recuperado.awaiting_course is False
    assert recuperado.course_id is None


def test_to_db_rejects_naive_datetime():
    with pytest.raises(ValueError):
        to_db(EN_HORARIO_UTC.replace(tzinfo=None))
    assert from_db(to_db(EN_HORARIO_UTC)) == EN_HORARIO_UTC


def test_default_state_for_unknown_chat(store):
    estado = store.load_state(CHAT_A)
    assert estado == ChatState(chat_id=CHAT_A)


def test_record_inbound_deduplicates(store):
    mensaje = msg("m1", "hola", chat=CHAT_A)
    assert store.record_inbound(mensaje) is True
    assert store.record_inbound(mensaje) is False


def test_inbound_round_trip_keeps_kind_time_and_referral_headline(store):
    original = msg("m2", "", chat=CHAT_A, kind=MessageKind.AUDIO, headline="Excel básico")
    store.record_inbound(original)
    recuperado = store.unprocessed_inbound()
    assert len(recuperado) == 1
    assert recuperado[0].kind is MessageKind.AUDIO
    assert recuperado[0].received_at == original.received_at
    assert recuperado[0].referral.headline == "Excel básico"


def test_apply_batch_marks_processed_and_queues_items(store):
    mensaje = msg("m3", "info", chat=CHAT_A)
    store.record_inbound(mensaje)
    estado = ChatState(chat_id=CHAT_A, course_id="excel-basico")
    store.apply_batch(
        CHAT_A, estado, ["m3"], "respuesta",
        [OutboundText(CHAT_A, "hola", "m3")],
        [OutboundFile(CHAT_A, "brochure-excel", "Brochure", "m3")],
        [],
        EN_HORARIO_UTC,
    )
    assert store.unprocessed_inbound() == []
    assert store.load_state(CHAT_A).course_id == "excel-basico"
    assert store.pending_count("text") == 1
    assert store.pending_count("file") == 1
    fila = next(r for r in store.messages_rows() if r["external_id"] == "m3")
    assert fila["outcome"] == "respuesta" and fila["processed_at"]


def test_apply_batch_is_atomic(store):
    store.record_inbound(msg("m4", "hola", chat=CHAT_A))
    estado = ChatState(chat_id=CHAT_A, course_id="excel-basico")
    caso_invalido = Handoff(CHAT_A, None, "sin motivo")  # reason NOT NULL: la transacción debe deshacerse
    with pytest.raises(Exception):
        store.apply_batch(CHAT_A, estado, ["m4"], "handoff", [OutboundText(CHAT_A, "x", "m4")], [], [caso_invalido], EN_HORARIO_UTC)
    assert store.load_state(CHAT_A).course_id is None
    assert store.pending_count() == 0
    assert len(store.unprocessed_inbound()) == 1


def test_due_outbox_is_fifo_and_keeps_order_within_a_chat(store):
    store.apply_batch(CHAT_A, ChatState(chat_id=CHAT_A), [], "respuesta",
                      [OutboundText(CHAT_A, "a1", None), OutboundText(CHAT_A, "a2", None)], [], [], EN_HORARIO_UTC)
    store.apply_batch(CHAT_B, ChatState(chat_id=CHAT_B), [], "respuesta",
                      [OutboundText(CHAT_B, "b1", None)], [], [], EN_HORARIO_UTC)
    primero = store.due_outbox("text", EN_HORARIO_UTC, limit=1)[0]
    assert primero.payload["body"] == "a1"
    siguiente = store.due_outbox("text", EN_HORARIO_UTC, exclude_ids=[primero.id], limit=1)[0]
    # a2 no puede salir antes que a1; sale b1 de otro chat.
    assert siguiente.payload["body"] == "b1"


def test_retry_blocks_later_items_of_same_chat_only(store):
    store.apply_batch(CHAT_A, ChatState(chat_id=CHAT_A), [], "respuesta",
                      [OutboundText(CHAT_A, "a1", None), OutboundText(CHAT_A, "a2", None)], [], [], EN_HORARIO_UTC)
    store.apply_batch(CHAT_B, ChatState(chat_id=CHAT_B), [], "respuesta",
                      [OutboundText(CHAT_B, "b1", None)], [], [], EN_HORARIO_UTC)
    item_a1 = store.due_outbox("text", EN_HORARIO_UTC, limit=1)[0]
    store.mark_retry(item_a1.id, "red", EN_HORARIO_UTC + timedelta(seconds=5))
    disponibles = [i.payload["body"] for i in store.due_outbox("text", EN_HORARIO_UTC, limit=10)]
    assert disponibles == ["b1"]  # a2 espera detrás de a1; b1 sigue


def test_mark_sent_failed_and_attempt_bookkeeping(store):
    store.apply_batch(CHAT_A, ChatState(chat_id=CHAT_A), [], "respuesta",
                      [OutboundText(CHAT_A, "a1", None)], [], [], EN_HORARIO_UTC)
    item = store.due_outbox("text", EN_HORARIO_UTC, limit=1)[0]
    store.mark_attempt(item.id, EN_HORARIO_UTC)
    store.mark_attempt(item.id, EN_HORARIO_UTC + timedelta(seconds=9))  # solo cuenta el primero
    store.mark_sent(item.id, "wa-1", EN_HORARIO_UTC + timedelta(seconds=1))
    fila = store.outbox_rows()[0]
    assert fila["status"] == "sent" and fila["provider_message_id"] == "wa-1"
    assert from_db(fila["first_attempt_at"]) == EN_HORARIO_UTC
    assert fila["attempts"] == 1


def test_open_handoff_is_deduplicated_per_chat_and_sets_state(store):
    primero = store.open_handoff(CHAT_A, "pidio_asesor", "primero", EN_HORARIO_UTC)
    segundo = store.open_handoff(CHAT_A, "reclamo", "segundo", EN_HORARIO_UTC)
    assert primero == segundo
    abiertos = store.open_handoffs()
    assert len(abiertos) == 1 and abiertos[0]["summary"] == "segundo"
    assert store.load_state(CHAT_A).handoff_open is True


def test_media_cache_put_and_get(store):
    assert store.media_get("brochure-excel") is None
    store.media_put("brochure-excel", "media-1", EN_HORARIO_UTC, EN_HORARIO_UTC + timedelta(days=30))
    media_id, vence = store.media_get("brochure-excel")
    assert media_id == "media-1"
    assert vence == EN_HORARIO_UTC + timedelta(days=30)


def test_state_and_queue_survive_reopening(tmp_path):
    ruta = tmp_path / "reinicio.db"
    primera = Store(ruta)
    primera.record_inbound(msg("r1", "info", chat=CHAT_A))
    primera.apply_batch(CHAT_A, ChatState(chat_id=CHAT_A, course_id="excel-basico"), ["r1"], "respuesta",
                        [OutboundText(CHAT_A, "pendiente", "r1")], [], [], EN_HORARIO_UTC)
    primera.close()
    segunda = Store(ruta)
    try:
        assert segunda.load_state(CHAT_A).course_id == "excel-basico"
        assert [i.payload["body"] for i in segunda.due_outbox("text", EN_HORARIO_UTC, limit=5)] == ["pendiente"]
    finally:
        segunda.close()
