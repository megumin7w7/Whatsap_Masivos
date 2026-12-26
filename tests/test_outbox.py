"""Cola de salida: reintentos con backoff, fallo definitivo con traspaso, orden por chat,
subida lenta sin retrasar textos, reinicio, modo shadow y apagado de emergencia."""

from __future__ import annotations

import asyncio
import time
from datetime import timedelta

from chatbot.contracts import ChatState, OutboundFile, OutboundText
from chatbot.outbox import OutboxRunner
from chatbot.store import Store, from_db

from fakes import EN_HORARIO_UTC, FakeUploader, ScriptedFile, ScriptedText, VirtualClock, make_settings

CHAT_A = "51999000001"
CHAT_B = "51999000002"


def _guardar(store, chat, textos=(), archivos=()):
    store.apply_batch(
        chat,
        ChatState(chat_id=chat),
        [],
        "respuesta",
        [OutboundText(chat, t, None) for t in textos],
        [OutboundFile(chat, a, "", None) for a in archivos],
        [],
        EN_HORARIO_UTC,
    )


async def _esperar(condicion, limite_real: float = 3.0) -> None:
    inicio = time.monotonic()
    while not condicion():
        if time.monotonic() - inicio > limite_real:
            raise AssertionError("tiempo agotado esperando la cola")
        await asyncio.sleep(0.005)


def _runner(store, sender, file_sender=None, uploader=None, settings=None, clock=None):
    clock = clock or VirtualClock()
    return OutboxRunner(
        store, sender, file_sender or ScriptedFile(), uploader or FakeUploader(), settings or make_settings(), clock.now,
        sleep=clock.sleep,
    ), clock


def test_retry_then_success_respects_backoff(tmp_path):
    async def scenario():
        store = Store(tmp_path / "r.db")
        _guardar(store, CHAT_A, ["hola"])
        sender = ScriptedText(["retry", "ok"])
        runner, _ = _runner(store, sender)
        await runner.start()
        await _esperar(lambda: store.pending_count() == 0)
        await runner.stop()
        return store, sender

    store, sender = asyncio.run(scenario())
    assert sender.intentos == 2
    assert [m.body for m in sender.enviados] == ["hola"]
    fila = store.outbox_rows()[0]
    assert fila["status"] == "sent" and fila["attempts"] == 2
    assert from_db(fila["sent_at"]) - from_db(fila["created_at"]) >= timedelta(seconds=1)
    store.close()


def test_exhausted_retries_fail_and_open_handoff(tmp_path):
    async def scenario():
        store = Store(tmp_path / "e.db")
        _guardar(store, CHAT_A, ["hola"])
        sender = ScriptedText(["retry"] * 5)
        runner, _ = _runner(store, sender, settings=make_settings(text_retry_max=5))
        await runner.start()
        await _esperar(lambda: store.pending_count() == 0)
        await runner.stop()
        return store, sender

    store, sender = asyncio.run(scenario())
    assert sender.intentos == 5 and sender.enviados == []
    assert store.outbox_rows()[0]["status"] == "failed"
    casos = store.open_handoffs()
    assert [c["reason"] for c in casos] == ["envio_fallido"]
    assert store.load_state(CHAT_A).handoff_open is True
    store.close()


def test_non_retryable_error_fails_at_once_and_opens_handoff(tmp_path):
    async def scenario():
        store = Store(tmp_path / "f.db")
        _guardar(store, CHAT_A, ["hola"])
        sender = ScriptedText(["fatal"])
        runner, _ = _runner(store, sender)
        await runner.start()
        await _esperar(lambda: store.pending_count() == 0)
        await runner.stop()
        return store, sender

    store, sender = asyncio.run(scenario())
    assert sender.intentos == 1
    assert store.outbox_rows()[0]["status"] == "failed"
    assert [c["reason"] for c in store.open_handoffs()] == ["envio_fallido"]
    store.close()


def test_same_chat_keeps_order_when_an_earlier_text_retries(tmp_path):
    async def scenario():
        store = Store(tmp_path / "o.db")
        _guardar(store, CHAT_A, ["uno", "dos", "tres"])
        sender = ScriptedText(["retry", "ok", "ok", "ok"])
        runner, _ = _runner(store, sender)
        await runner.start()
        await _esperar(lambda: store.pending_count() == 0)
        await runner.stop()
        return store, sender

    store, sender = asyncio.run(scenario())
    assert [m.body for m in sender.enviados] == ["uno", "dos", "tres"]
    store.close()


def test_slow_file_upload_does_not_delay_text_of_other_chat(tmp_path):
    async def scenario():
        store = Store(tmp_path / "s.db")
        _guardar(store, CHAT_A, archivos=["video-lento"])
        _guardar(store, CHAT_B, ["hola"])
        sender = ScriptedText()
        uploader = FakeUploader(delay_real=0.5, asset_lento="video-lento")
        runner, _ = _runner(store, sender, uploader=uploader)
        await runner.start()
        inicio = time.monotonic()
        await _esperar(lambda: bool(sender.enviados))
        latencia = time.monotonic() - inicio
        archivo_sigue_pendiente = store.pending_count("file") == 1
        await runner.stop()  # espera a que termine la subida
        return store, latencia, archivo_sigue_pendiente

    store, latencia, pendiente = asyncio.run(scenario())
    assert latencia < 0.3
    assert pendiente
    assert store.pending_count() == 0
    store.close()


def test_file_is_uploaded_then_sent_with_media_id(tmp_path):
    async def scenario():
        store = Store(tmp_path / "a.db")
        _guardar(store, CHAT_A, archivos=["brochure-excel"])
        file_sender = ScriptedFile()
        uploader = FakeUploader()
        runner, _ = _runner(store, ScriptedText(), file_sender=file_sender, uploader=uploader)
        await runner.start()
        await _esperar(lambda: store.pending_count() == 0)
        await runner.stop()
        return file_sender, uploader

    file_sender, uploader = asyncio.run(scenario())
    assert uploader.llamadas == ["brochure-excel"]
    assert [media for _, media in file_sender.enviados] == ["media-brochure-excel"]


def test_pending_items_are_sent_exactly_once_after_restart(tmp_path):
    ruta = tmp_path / "reinicio.db"
    primera = Store(ruta)
    _guardar(primera, CHAT_A, ["pendiente"])
    primera.close()

    async def scenario():
        segunda = Store(ruta)
        sender = ScriptedText()
        runner, _ = _runner(segunda, sender)
        await runner.start()
        await _esperar(lambda: segunda.pending_count() == 0)
        await runner.stop()
        return segunda, sender

    segunda, sender = asyncio.run(scenario())
    assert [m.body for m in sender.enviados] == ["pendiente"]
    assert sum(1 for r in segunda.outbox_rows() if r["status"] == "sent") == 1
    segunda.close()


def test_shadow_mode_and_kill_switch_never_send(tmp_path):
    async def scenario(ajustes):
        store = Store(tmp_path / f"m-{ajustes['mode']}-{ajustes['kill_switch']}.db")
        _guardar(store, CHAT_A, ["hola"], ["brochure-excel"])
        sender = ScriptedText()
        file_sender = ScriptedFile()
        runner, _ = _runner(store, sender, file_sender=file_sender, settings=make_settings(**ajustes))
        await runner.start()
        await asyncio.sleep(0.05)
        await runner.stop()
        return store, sender, file_sender

    for ajustes in ({"mode": "shadow", "kill_switch": False}, {"mode": "live", "kill_switch": True}):
        store, sender, file_sender = asyncio.run(scenario(ajustes))
        assert sender.intentos == 0 and file_sender.enviados == []
        assert store.pending_count() == 2
        store.close()
