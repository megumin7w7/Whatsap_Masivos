"""F1 · H-02, H-03, H-05, H-12 y H-14 (pipeline y store), y migración de messages.estado.

- H-02: un fallo al guardar un lote se reintenta. Si no se recupera, el mensaje queda 'fallido' (no
  'procesado'), se abre un caso error_interno y esperar() no lo da por bueno. Si falla el anuncio, se revierte
  también el mensaje, para que el reintento de Meta no lo descarte como duplicado.
  Antes: probes S4c (processed_at nulo, 0 respuestas) y S4d (500 y luego 200 sin procesar).
- H-03: al arrancar en live, los mensajes de más de 30 minutos caducan sin saludo ni respuesta. Antes: probe S5.
- H-05: un mensaje que llega durante la pausa queda guardado y visible para el asesor. Antes: probe S3.
- H-12: los registros del pipeline no llevan el chat completo ni el texto. Antes: probe C13.
- H-14: stickers y reacciones no reciben respuesta (el tipo no soportado está en test_f1_reglas.py).
- messages.estado: una base anterior gana la columna sin perder datos, y el segundo arranque no cambia nada.
"""

from __future__ import annotations

import asyncio
import logging
import sqlite3
import time
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest

from chatbot.bot import Bot
from chatbot.contracts import ChatState, MessageKind
from chatbot.pipeline import Pipeline
from chatbot.store import Store, to_db
from fakes import FakeUploader, ScriptedFile, ScriptedText, make_catalog, make_settings, msg

CHAT = "51999000001"
AHORA = datetime(2026, 12, 22, 15, 30, tzinfo=timezone.utc)  # martes 10:30 de Lima, dentro de horario


def _reloj() -> datetime:
    return AHORA


async def _sin_espera(_segundos: float) -> None:
    await asyncio.sleep(0)  # no espera tiempo real, pero cede el control al bucle (si no, el bucle de la cola no termina)


async def _esperar(condicion, limite_real: float = 3.0) -> None:
    inicio = time.monotonic()
    while not condicion():
        if time.monotonic() - inicio > limite_real:
            raise AssertionError("tiempo agotado esperando el pipeline")
        await asyncio.sleep(0.01)


def _pipeline(store, *, settings=None, guard=None):
    text, files = ScriptedText(), ScriptedFile()
    pipe = Pipeline(
        store, make_catalog(), settings or make_settings(), _reloj, text, files, FakeUploader(),
        reply_guard=guard, sleep=_sin_espera,
    )
    return pipe, text, files


# --- H-02: fallos al guardar ----------------------------------------------------------------------


def test_fallo_transitorio_al_guardar_se_reintenta_y_el_mensaje_se_procesa_una_vez():
    async def escenario():
        store = Store(":memory:")
        original = store.apply_batch
        fallos_pendientes = [1]

        def apply_batch_inestable(*args, **kwargs):
            if fallos_pendientes[0] > 0:
                fallos_pendientes[0] -= 1
                raise sqlite3.OperationalError("database is locked (simulado)")
            return original(*args, **kwargs)

        store.apply_batch = apply_batch_inestable
        pipe, text, _ = _pipeline(store)
        await pipe.start()
        await pipe.receive(msg("h2a", "info del curso de excel basico", chat=CHAT, at=AHORA))
        await _esperar(lambda: pipe.processed_counts["h2a"] == 1 and len(text.enviados) == 1)
        await pipe.stop()
        return store, pipe, text

    store, pipe, text = asyncio.run(escenario())
    assert pipe.processed_counts["h2a"] == 1
    assert len(text.enviados) == 1
    assert [f["estado"] for f in store.messages_rows()] == ["procesado"]
    store.close()


def test_fallo_permanente_deja_el_mensaje_fallido_con_caso_y_no_lo_da_por_procesado():
    async def escenario():
        store = Store(":memory:")

        def apply_batch_roto(*args, **kwargs):
            raise sqlite3.OperationalError("disco lleno (simulado)")

        store.apply_batch = apply_batch_roto
        pipe, text, _ = _pipeline(store)
        await pipe.start()
        await pipe.receive(msg("h2b", "info del curso de excel basico", chat=CHAT, at=AHORA))
        await _esperar(lambda: any(f["estado"] == "fallido" for f in store.messages_rows()))
        await pipe.stop()
        return store, pipe, text

    store, pipe, text = asyncio.run(escenario())
    (fila,) = store.messages_rows()
    assert fila["estado"] == "fallido"
    assert fila["processed_at"] is None
    assert [c["reason"] for c in store.open_handoffs()] == ["error_interno"]
    assert pipe.processed_counts["h2b"] == 0, "un lote no guardado no cuenta como procesado"
    assert text.enviados == []
    assert [m.external_id for m in store.unprocessed_inbound()] == ["h2b"], "se retoma al reiniciar"
    store.close()


def test_esperar_no_da_por_bueno_un_mensaje_fallido_y_si_uno_procesado():
    store = Store(":memory:")
    store.record_inbound(msg("h2c", "hola", chat=CHAT, at=AHORA))
    store.record_inbound(msg("h2d", "hola", chat=CHAT, at=AHORA))
    store.marcar_fallidos(["h2c"])
    store.apply_batch(CHAT, ChatState(chat_id=CHAT), ["h2d"], "silencio", [], [], [], AHORA)
    bot = SimpleNamespace(store=store, _captura=None)
    assert asyncio.run(Bot.esperar(bot, ["h2c"], timeout=0.2)) is False
    assert asyncio.run(Bot.esperar(bot, ["h2d"], timeout=0.2)) is True
    store.close()


def test_error_al_guardar_el_anuncio_revierte_el_mensaje_y_el_reintento_lo_guarda(monkeypatch):
    original = Store._insertar_referido_tx
    fallos_pendientes = [1]

    def referido_inestable(self, *args, **kwargs):
        if fallos_pendientes[0] > 0:
            fallos_pendientes[0] -= 1
            raise sqlite3.OperationalError("database is locked (simulado)")
        return original(self, *args, **kwargs)

    monkeypatch.setattr(Store, "_insertar_referido_tx", referido_inestable)
    store = Store(":memory:")
    mensaje = msg("h2e", "quiero info", chat=CHAT, at=AHORA, headline="Curso de Excel básico")
    with pytest.raises(sqlite3.OperationalError):
        store.record_inbound(mensaje)
    assert store.messages_rows() == [] and store.referral_rows() == [], "el fallo no deja nada a medias"
    assert store.record_inbound(mensaje) is True, "el reintento de Meta no se descarta como duplicado"
    assert [f["external_id"] for f in store.messages_rows()] == ["h2e"]
    assert len(store.referral_rows()) == 1
    store.close()


def test_mensaje_reciente_al_arrancar_si_se_responde():
    async def escenario():
        store = Store(":memory:")
        store.record_inbound(msg("h3-r", "info del curso de excel basico", chat=CHAT, at=AHORA - timedelta(minutes=10)))
        pipe, text, _ = _pipeline(store)
        await pipe.start()
        await _esperar(lambda: pipe.processed_counts["h3-r"] == 1 and len(text.enviados) == 1)
        await pipe.stop()
        return store, text

    store, text = asyncio.run(escenario())
    assert "Excel básico" in text.enviados[0].body
    assert [f["estado"] for f in store.messages_rows()] == ["procesado"]
    store.close()


# --- H-03: mensajes viejos al arrancar en live ---------------------------------------------------


def test_al_arrancar_en_live_los_mensajes_viejos_caducan_sin_saludo_ni_respuesta():
    async def escenario():
        store = Store(":memory:")
        hace_tres_dias = AHORA - timedelta(days=3)
        for i in range(3):
            store.record_inbound(
                msg(f"h3-{i}", "info del curso de excel basico", chat=CHAT, at=hace_tres_dias + timedelta(minutes=i))
            )
        pipe, text, files = _pipeline(store)
        await pipe.start()
        await _esperar(lambda: all(pipe.processed_counts[f"h3-{i}"] == 1 for i in range(3)))
        await pipe.stop()
        return store, text, files

    store, text, files = asyncio.run(escenario())
    assert text.enviados == [] and files.enviados == []
    assert [f["estado"] for f in store.messages_rows()] == ["caducado"] * 3
    assert [c["reason"] for c in store.open_handoffs()] == ["mensaje_antiguo"]
    store.close()


# --- H-05: mensajes durante la pausa -------------------------------------------------------------


def test_mensaje_durante_la_pausa_queda_guardado_visible_y_sin_respuesta():
    inicio_pausa = AHORA - timedelta(minutes=5)

    async def escenario():
        store = Store(":memory:")
        store.save_state(ChatState(chat_id=CHAT, bot_paused=True, pausado_desde=inicio_pausa))
        pipe, text, _ = _pipeline(store)
        await pipe.start()
        await pipe.receive(msg("h5", "cuanto cuesta el curso?", chat=CHAT, at=AHORA))
        await _esperar(lambda: pipe.processed_counts["h5"] == 1)
        await pipe.stop()
        return store, text

    store, text = asyncio.run(escenario())
    assert text.enviados == []
    assert store.open_handoffs() == [], "la pausa no abre un caso nuevo: el asesor ya lo tiene"
    assert [f["external_id"] for f in store.mensajes_desde(CHAT, inicio_pausa)] == ["h5"]
    assert store.contar_mensajes_desde(CHAT, inicio_pausa) == 1
    (fila,) = store.messages_rows()
    assert fila["estado"] == "procesado" and fila["outcome"] == "silencio"
    store.close()


# --- H-12: registros del pipeline ----------------------------------------------------------------


def test_los_registros_del_pipeline_no_llevan_el_chat_completo_ni_el_texto(caplog):
    def guardia_que_descarta(texto, curso):
        return ["Monto secreto 987 no coincide con la ficha"]

    async def escenario():
        store = Store(":memory:")
        pipe, text, _ = _pipeline(store, guard=guardia_que_descarta)
        await pipe.start()
        await pipe.receive(msg("h12", "info del curso de excel basico", chat="51999000111", at=AHORA))
        await _esperar(lambda: pipe.processed_counts["h12"] == 1)
        await pipe.stop()
        return store, text

    with caplog.at_level(logging.DEBUG):
        store, text = asyncio.run(escenario())
    assert text.enviados == [], "la guardia descartó el texto"
    assert [c["reason"] for c in store.open_handoffs()] == ["cifra_no_verificada"]
    assert "51999000111" not in caplog.text
    assert "***0111" in caplog.text
    assert "secreto" not in caplog.text and "987" not in caplog.text and "S/ 350" not in caplog.text
    store.close()


# --- H-14: stickers y reacciones -----------------------------------------------------------------


def test_sticker_no_recibe_respuesta_y_queda_procesado():
    async def escenario():
        store = Store(":memory:")
        pipe, text, files = _pipeline(store)
        await pipe.start()
        await pipe.receive(msg("h14", "", chat=CHAT, kind=MessageKind.STICKER, at=AHORA))
        await _esperar(lambda: pipe.processed_counts["h14"] == 1)
        await pipe.stop()
        return store, text, files

    store, text, files = asyncio.run(escenario())
    assert text.enviados == [] and files.enviados == []
    (fila,) = store.messages_rows()
    assert fila["estado"] == "procesado" and fila["outcome"] == "silencio"
    assert store.open_handoffs() == []
    store.close()


# --- messages.estado: migración -----------------------------------------------------------------


def test_migracion_agrega_estado_sin_perder_mensajes_y_se_puede_repetir(tmp_path):
    ruta = tmp_path / "anterior.db"
    conexion = sqlite3.connect(ruta)
    conexion.executescript(
        """
        CREATE TABLE messages (
            external_id TEXT PRIMARY KEY,
            chat_id TEXT NOT NULL,
            kind TEXT NOT NULL,
            text TEXT NOT NULL DEFAULT '',
            received_at TEXT NOT NULL,
            referral_headline TEXT,
            processed_at TEXT,
            outcome TEXT
        );
        """
    )
    conexion.execute(
        "INSERT INTO messages (external_id, chat_id, kind, text, received_at, processed_at, outcome) "
        "VALUES ('viejo-procesado', ?, 'text', 'hola', ?, ?, 'respuesta')",
        (CHAT, to_db(AHORA), to_db(AHORA)),
    )
    conexion.execute(
        "INSERT INTO messages (external_id, chat_id, kind, text, received_at) "
        "VALUES ('viejo-pendiente', ?, 'text', 'hola', ?)",
        (CHAT, to_db(AHORA)),
    )
    conexion.commit()
    conexion.close()

    for _ in range(2):  # el segundo arranque no debe fallar ni cambiar nada
        store = Store(ruta)
        estados = {f["external_id"]: f["estado"] for f in store.messages_rows()}
        assert estados == {"viejo-procesado": "procesado", "viejo-pendiente": "pendiente"}
        assert [m.external_id for m in store.unprocessed_inbound()] == ["viejo-pendiente"]
        store.close()
