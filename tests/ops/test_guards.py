"""Apagado global (fase 5): pausa sin marcar fallidos, reanudación, cierre con apagado activo y modos."""

from __future__ import annotations

import asyncio
import time
from pathlib import Path

import pytest

from chatbot.contracts import ChatState, OutboundText, SendError
from chatbot.ops.guards import APAGADO_ARCHIVO, Guardia, apagado_activo, wrap_senders
from chatbot.ops.shadow import ShadowTextSender
from chatbot.outbox import OutboxRunner
from chatbot.store import Store

from fakes import EN_HORARIO_UTC, FakeUploader, ScriptedFile, ScriptedText
from ops.ayudas import ajustes

CHAT = "51999000001"


class TextoConGancho(ScriptedText):
    """Envío falso que ejecuta un gancho después de cada envío (para apagar a mitad de cola)."""

    def __init__(self, gancho) -> None:
        super().__init__()
        self._gancho = gancho

    def send_text(self, msg: OutboundText) -> str:
        provider = super().send_text(msg)
        self._gancho(len(self.enviados))
        return provider


def _encolar_textos(store: Store, cantidad: int) -> list[str]:
    cuerpos = [f"mensaje {n}" for n in range(1, cantidad + 1)]
    store.apply_batch(
        CHAT,
        ChatState(chat_id=CHAT),
        [],
        "respuesta",
        [OutboundText(CHAT, cuerpo, None) for cuerpo in cuerpos],
        [],
        [],
        EN_HORARIO_UTC,
    )
    return cuerpos


async def _esperar(condicion, limite: float = 5.0) -> None:
    inicio = time.monotonic()
    while not condicion():
        if time.monotonic() - inicio > limite:
            raise AssertionError("tiempo agotado esperando la cola")
        await asyncio.sleep(0.01)


def _fallidos(store: Store) -> list[dict]:
    return [fila for fila in store.outbox_rows() if fila["status"] == "failed"]


def _runner(store: Store, rem, settings):
    return OutboxRunner(
        store, rem.text_sender, rem.file_sender, rem.uploader, settings, lambda: EN_HORARIO_UTC,
    )


def _guardia(tmp_path: Path) -> Guardia:
    return Guardia(tmp_path / "runs", poll_seconds=0.01)


def test_apagado_por_archivo_y_por_variable(tmp_path):
    runs = tmp_path / "runs"
    runs.mkdir()
    assert apagado_activo(runs, environ={}) is False
    (runs / APAGADO_ARCHIVO).write_text("", encoding="utf-8")
    assert apagado_activo(runs, environ={}) is True
    (runs / APAGADO_ARCHIVO).unlink()
    assert apagado_activo(runs, environ={"CHATBOT_APAGADO": "1"}) is True
    assert apagado_activo(runs, environ={"CHATBOT_APAGADO": "sí"}) is True
    assert apagado_activo(runs, environ={"CHATBOT_APAGADO": "0"}) is False
    assert apagado_activo(runs, environ={"CHATBOT_APAGADO": ""}) is False


def test_apagado_a_mitad_de_cola_deja_pendientes_y_reanuda(tmp_path):
    settings = ajustes(tmp_path, mode="live")
    store = Store(settings.db_path)
    cuerpos = _encolar_textos(store, 10)
    runs = tmp_path / "runs"

    def gancho(enviados: int) -> None:
        if enviados == 3:
            (runs / APAGADO_ARCHIVO).write_text("", encoding="utf-8")

    real = TextoConGancho(gancho)
    rem = wrap_senders(real, ScriptedFile(), store, settings, FakeUploader(), guardia=_guardia(tmp_path))

    async def escenario():
        runner = _runner(store, rem, settings)
        await runner.start()
        await _esperar(lambda: len(real.enviados) == 3)
        await asyncio.sleep(0.3)  # tiempo para que un envío indebido ocurriera
        pausado = (len(real.enviados), store.pending_count(), len(_fallidos(store)))
        (runs / APAGADO_ARCHIVO).unlink()
        await _esperar(lambda: store.pending_count() == 0)
        await runner.stop()
        return pausado

    pausado = asyncio.run(escenario())
    assert pausado == (3, 7, 0)  # tres enviados, siete pendientes, ninguno fallido
    assert [m.body for m in real.enviados] == cuerpos  # sin saltos ni repetidos, en orden
    assert all(fila["status"] == "sent" for fila in store.outbox_rows())
    store.close()


def test_apagado_por_variable_de_entorno_pausa_el_envio(tmp_path, monkeypatch):
    settings = ajustes(tmp_path, mode="live")
    store = Store(settings.db_path)
    _encolar_textos(store, 2)
    real = ScriptedText()
    guardia = _guardia(tmp_path)
    rem = wrap_senders(real, ScriptedFile(), store, settings, FakeUploader(), guardia=guardia)
    monkeypatch.setenv("CHATBOT_APAGADO", "1")

    async def escenario():
        runner = _runner(store, rem, settings)
        await runner.start()
        await asyncio.sleep(0.2)
        pausado = (len(real.enviados), store.pending_count())
        monkeypatch.delenv("CHATBOT_APAGADO")
        await _esperar(lambda: store.pending_count() == 0)
        await runner.stop()
        return pausado

    assert asyncio.run(escenario()) == (0, 2)
    assert len(real.enviados) == 2 and not _fallidos(store)
    store.close()


def test_cerrar_con_apagado_activo_no_cuelga_ni_falla_el_envio(tmp_path):
    settings = ajustes(tmp_path, mode="live")
    store = Store(settings.db_path)
    _encolar_textos(store, 4)
    (tmp_path / "runs").mkdir(parents=True, exist_ok=True)
    (tmp_path / "runs" / APAGADO_ARCHIVO).write_text("", encoding="utf-8")
    real = ScriptedText()
    rem = wrap_senders(real, ScriptedFile(), store, settings, FakeUploader(), guardia=_guardia(tmp_path))

    async def escenario():
        runner = _runner(store, rem, settings)
        await runner.start()
        await asyncio.sleep(0.1)
        rem.cerrar()  # el proceso se detiene con el apagado activo
        await asyncio.wait_for(runner.stop(), timeout=5)  # no debe colgarse

    asyncio.run(escenario())
    assert real.enviados == []
    assert store.pending_count() == 4
    assert not _fallidos(store)
    assert all(fila["attempts"] == 0 for fila in store.outbox_rows())  # no cuenta intentos
    store.close()


def test_reabrir_permite_volver_a_enviar_tras_el_cierre(tmp_path):
    settings = ajustes(tmp_path, mode="live")
    store = Store(settings.db_path)
    _encolar_textos(store, 1)
    real = ScriptedText()
    rem = wrap_senders(real, ScriptedFile(), store, settings, FakeUploader(), guardia=_guardia(tmp_path))
    rem.cerrar()
    rem.reabrir()

    async def escenario():
        runner = _runner(store, rem, settings)
        await runner.start()
        await _esperar(lambda: store.pending_count() == 0)
        await runner.stop()

    asyncio.run(escenario())
    assert len(real.enviados) == 1
    store.close()


def test_el_subidor_tambien_espera_con_apagado(tmp_path):
    settings = ajustes(tmp_path, mode="live")
    store = Store(settings.db_path)
    subidor = FakeUploader()
    rem = wrap_senders(ScriptedText(), ScriptedFile(), store, settings, subidor, guardia=_guardia(tmp_path))
    (tmp_path / "runs").mkdir(parents=True, exist_ok=True)
    (tmp_path / "runs" / APAGADO_ARCHIVO).write_text("", encoding="utf-8")
    import threading

    resultado: list[str] = []
    hilo = threading.Thread(target=lambda: resultado.append(rem.uploader.ensure_uploaded("brochure-excel")))
    hilo.start()
    time.sleep(0.2)
    assert subidor.llamadas == []  # no subió nada mientras el apagado está activo
    (tmp_path / "runs" / APAGADO_ARCHIVO).unlink()
    hilo.join(timeout=5)
    assert resultado == ["media-brochure-excel"]
    store.close()


def test_modo_segun_settings(tmp_path):
    real = ScriptedText()
    store = Store(ajustes(tmp_path).db_path)

    live = wrap_senders(real, ScriptedFile(), store, ajustes(tmp_path, mode="live"), FakeUploader())
    assert live.modo == "live" and live.cola is None
    live.text_sender.send_text(OutboundText(CHAT, "hola", None))
    assert len(real.enviados) == 1

    shadow = wrap_senders(real, ScriptedFile(), store, ajustes(tmp_path, mode="shadow"), FakeUploader())
    assert shadow.modo == "shadow" and shadow.cola is not None
    assert isinstance(shadow.text_sender, ShadowTextSender)
    assert shadow.text_sender.send_text(OutboundText(CHAT, "propuesta", None)).startswith("sombra-")
    assert len(real.enviados) == 1  # el modo sombra no envía

    off = wrap_senders(real, ScriptedFile(), store, ajustes(tmp_path, mode="off"), FakeUploader())
    assert off.modo == "off"
    with pytest.raises(SendError) as error:
        off.text_sender.send_text(OutboundText(CHAT, "hola", None))
    assert error.value.retryable is False
    assert len(real.enviados) == 1
    store.close()


def test_la_captura_solo_existe_en_shadow(tmp_path):
    store = Store(ajustes(tmp_path).db_path)
    rem = wrap_senders(ScriptedText(), ScriptedFile(), store, ajustes(tmp_path, mode="live"), FakeUploader())
    with pytest.raises(RuntimeError):
        rem.capturador()
    store.close()
