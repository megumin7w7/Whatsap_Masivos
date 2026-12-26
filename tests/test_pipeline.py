"""Pipeline completo con reloj fijo dentro de horario y tiempos cortos: dedup, pausas, guardia de cifras, shadow,
apagado de emergencia, recuperación tras un corte y error interno."""

from __future__ import annotations

import asyncio
import time
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

from chatbot import rules
from chatbot.contracts import ChatState
from chatbot.pipeline import Pipeline
from chatbot.store import Store

from fakes import FakeUploader, ScriptedFile, ScriptedText, make_catalog, make_settings, msg

CHAT = "51999000001"
# Martes 2026-12-22 a las 10:30 de Lima: dentro del horario de atención. No depende de la hora real.
AHORA = datetime(2026, 12, 22, 10, 30, tzinfo=ZoneInfo("America/Lima")).astimezone(timezone.utc)


def _reloj() -> datetime:
    return AHORA


async def _esperar(condicion, limite_real: float = 3.0) -> None:
    inicio = time.monotonic()
    while not condicion():
        if time.monotonic() - inicio > limite_real:
            raise AssertionError("tiempo agotado esperando el pipeline")
        await asyncio.sleep(0.01)


def _pipeline(store, settings=None, sender=None, files=None, guard=None):
    sender = sender or ScriptedText()
    files = files or ScriptedFile()
    pipe = Pipeline(
        store, make_catalog(), settings or make_settings(), _reloj, sender, files, FakeUploader(), reply_guard=guard,
    )
    return pipe, sender, files


def _procesado(store) -> bool:
    return not store.unprocessed_inbound() and store.pending_count() == 0


def test_receive_deduplicates_and_processes_each_message_once(tmp_path):
    async def scenario():
        store = Store(tmp_path / "p.db")
        pipe, sender, files = _pipeline(store)
        await pipe.start()
        mensaje = msg("d1", "info del curso de excel basico", chat=CHAT, at=AHORA)
        primero = await pipe.receive(mensaje)
        segundo = await pipe.receive(mensaje)
        await _esperar(lambda: _procesado(store))
        await pipe.stop()
        return store, pipe, sender, files, primero, segundo

    store, pipe, sender, files, primero, segundo = asyncio.run(scenario())
    assert primero is True and segundo is False
    assert pipe.processed_counts["d1"] == 1
    assert len(sender.enviados) == 1 and "Excel básico" in sender.enviados[0].body
    assert [f.asset_key for f, _ in files.enviados] == ["brochure-excel"]
    store.close()


def test_paused_chat_records_message_and_sends_nothing(tmp_path):
    async def scenario():
        store = Store(tmp_path / "pausa.db")
        store.save_state(ChatState(chat_id=CHAT, bot_paused=True))
        pipe, sender, files = _pipeline(store)
        await pipe.start()
        await pipe.receive(msg("p1", "info del curso de excel basico", chat=CHAT))
        await _esperar(lambda: _procesado(store))
        await pipe.stop()
        return store, sender, files

    store, sender, files = asyncio.run(scenario())
    assert sender.enviados == [] and files.enviados == []
    fila = next(r for r in store.messages_rows() if r["external_id"] == "p1")
    assert fila["outcome"] == "silencio" and fila["processed_at"]
    store.close()


def test_reply_guard_drops_unverified_text_and_opens_handoff(tmp_path):
    def guardia(body, course):
        return ["cifra 350 no verificada"] if "S/ 350" in body else []

    async def scenario():
        store = Store(tmp_path / "guardia.db")
        pipe, sender, files = _pipeline(store, guard=guardia)
        await pipe.start()
        await pipe.receive(msg("g1", "info del curso de excel basico", chat=CHAT, at=AHORA))
        await _esperar(lambda: _procesado(store) and bool(files.enviados))
        await pipe.stop()
        return store, sender, files

    store, sender, files = asyncio.run(scenario())
    assert sender.enviados == []  # el texto con cifra no verificada no sale
    assert [f.asset_key for f, _ in files.enviados] == ["brochure-excel"]  # el archivo sí
    assert [c["reason"] for c in store.open_handoffs()] == ["cifra_no_verificada"]
    assert store.load_state(CHAT).handoff_open is True
    store.close()


def test_kill_switch_hands_every_chat_to_an_advisor_without_text(tmp_path):
    async def scenario():
        store = Store(tmp_path / "kill.db")
        pipe, sender, _ = _pipeline(store, settings=make_settings(kill_switch=True))
        await pipe.start()
        await pipe.receive(msg("k1", "hola", chat=CHAT))
        await _esperar(lambda: _procesado(store))
        await pipe.stop()
        return store, sender

    store, sender = asyncio.run(scenario())
    assert sender.intentos == 0
    assert store.outbox_rows() == []
    assert [c["reason"] for c in store.open_handoffs()] == ["apagado_emergencia"]
    store.close()


def test_shadow_mode_decides_and_stores_without_sending(tmp_path):
    async def scenario():
        store = Store(tmp_path / "sombra.db")
        pipe, sender, files = _pipeline(store, settings=make_settings(mode="shadow"))
        await pipe.start()
        await pipe.receive(msg("s1", "info del curso de excel basico", chat=CHAT, at=AHORA))
        await _esperar(lambda: not store.unprocessed_inbound())  # en shadow los ítems quedan pendientes a propósito
        await pipe.stop()
        return store, sender, files

    store, sender, files = asyncio.run(scenario())
    assert sender.intentos == 0 and files.enviados == []
    assert store.pending_count("text") == 1 and store.pending_count("file") == 1
    store.close()


def test_messages_left_unprocessed_by_a_crash_are_recovered_on_start(tmp_path):
    async def scenario():
        store = Store(tmp_path / "corte.db")
        store.record_inbound(msg("c1", "info del curso de excel basico", chat=CHAT, at=AHORA))  # guardado, sin procesar
        pipe, sender, _ = _pipeline(store)
        await pipe.start()
        await _esperar(lambda: _procesado(store))
        await pipe.stop()
        return store, sender

    store, sender = asyncio.run(scenario())
    assert len(sender.enviados) == 1
    assert store.unprocessed_inbound() == []
    store.close()


def test_stop_then_start_again_accepts_new_messages(tmp_path):
    async def scenario():
        store = Store(tmp_path / "reinicio-pipe.db")
        pipe, sender, _ = _pipeline(store)
        await pipe.start()
        await pipe.receive(msg("a1", "hola", chat=CHAT, at=AHORA))
        await _esperar(lambda: _procesado(store))
        await pipe.stop()
        await pipe.start()
        await pipe.receive(msg("a2", "gracias", chat=CHAT, at=AHORA))
        await _esperar(lambda: _procesado(store))
        await pipe.stop()
        return sender

    sender = asyncio.run(scenario())
    assert len(sender.enviados) == 2


def test_error_while_deciding_hands_off_and_marks_processed(tmp_path, monkeypatch):
    def roto(*args, **kwargs):
        raise RuntimeError("fallo simulado en las reglas")

    monkeypatch.setattr(rules, "decide", roto)

    async def scenario():
        store = Store(tmp_path / "error.db")
        pipe, sender, _ = _pipeline(store)
        await pipe.start()
        await pipe.receive(msg("e1", "hola", chat=CHAT))
        await _esperar(lambda: _procesado(store))
        await pipe.stop()
        return store, sender

    store, sender = asyncio.run(scenario())
    assert sender.enviados == []
    assert [c["reason"] for c in store.open_handoffs()] == ["error_interno"]
    assert store.unprocessed_inbound() == []
    store.close()
