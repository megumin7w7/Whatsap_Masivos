"""Cola de salida: un consumidor de textos y un pool de consumidores de archivos.

- Textos: un solo consumidor, FIFO global. Nunca espera a un archivo.
- Archivos: settings.file_workers consumidores. Llaman a uploader.ensure_uploaded y
  luego a file_sender.send_file.
- Dentro de un mismo chat sale primero el pendiente más antiguo (orden por chat).
- Errores retryable: backoff exponencial (base 1 s, tope 60 s, máximo text_retry_max intentos).
- Error no retryable o intentos agotados: status failed y Handoff "envio_fallido". Si el error trae un
  motivo (SendError.motivo, por ejemplo "fuera_de_ventana"), ese motivo es la razón del caso.
- Los ítems viven en SQLite: tras un reinicio los pendientes se envían.
- Las llamadas síncronas de envío corren en un hilo (asyncio.to_thread), así una subida
  lenta no bloquea el bucle ni a los demás chats.
- mode != live o kill_switch: no se envía nada; los ítems quedan pendientes.
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Awaitable, Callable
from datetime import datetime, timedelta
from typing import Any

from chatbot.config import Settings
from chatbot.contracts import FileSender, MediaUploader, OutboundFile, OutboundText, SendError, TextSender
from chatbot.store import OutboxItem, Store

logger = logging.getLogger(__name__)
Sleep = Callable[[float], Awaitable[Any]]
_EXPLICACION_POR_MOTIVO = {
    "fuera_de_ventana": "pasaron más de 24 horas desde el último mensaje del cliente; solo una plantilla aprobada por Meta puede responder",
}


# PENDIENTE (SUPUESTOS #8 y #34): textos y archivos son colas separadas; un texto no espera a un archivo anterior del mismo chat.
class OutboxRunner:
    def __init__(
        self,
        store: Store,
        text_sender: TextSender,
        file_sender: FileSender,
        uploader: MediaUploader,
        settings: Settings,
        clock: Callable[[], datetime],
        sleep: Sleep = asyncio.sleep,
        *,
        base_backoff_seconds: float = 1.0,
        backoff_cap_seconds: float = 60.0,
        poll_seconds: float = 0.05,
    ) -> None:
        self._store = store
        self._text_sender = text_sender
        self._file_sender = file_sender
        self._uploader = uploader
        self._settings = settings
        self._clock = clock
        self._sleep = sleep
        self._base = base_backoff_seconds
        self._cap = backoff_cap_seconds
        self._poll = poll_seconds
        self._inflight: set[int] = set()
        self._stopping = False
        self._tasks: list[asyncio.Task[None]] = []

    def can_send(self) -> bool:
        # ASSUMPTION (SUPUESTOS #36): solo mode live envía; shadow decide y guarda; off solo registra mensajes.
        return self._settings.mode == "live" and not self._settings.kill_switch

    async def start(self) -> None:
        if self._tasks:
            return
        self._stopping = False
        self._tasks.append(asyncio.create_task(self._loop("text"), name="outbox-text"))
        for n in range(self._settings.file_workers):
            self._tasks.append(asyncio.create_task(self._loop("file"), name=f"outbox-file-{n}"))

    async def stop(self) -> None:
        """Termina lo que está en curso y lo que ya está listo; no espera reintentos futuros."""
        self._stopping = True
        if self._tasks:
            await asyncio.gather(*self._tasks, return_exceptions=True)
        self._tasks = []

    def _claim(self, kind: str) -> OutboxItem | None:
        if not self.can_send():
            return None
        rows = self._store.due_outbox(kind, self._clock(), exclude_ids=tuple(self._inflight), limit=1)
        if not rows:
            return None
        self._inflight.add(rows[0].id)
        return rows[0]

    async def _loop(self, kind: str) -> None:
        while True:
            item = self._claim(kind)
            if item is None:
                if self._stopping:
                    return
                await self._sleep(self._poll)
                continue
            try:
                if kind == "text":
                    await self._send_text(item)
                else:
                    await self._send_file(item)
            finally:
                self._inflight.discard(item.id)

    # ASSUMPTION (SUPUESTOS #39): entrega al menos una vez (textos y archivos); si el proceso cae entre el envío y mark_sent, el ítem puede repetirse.
    async def _send_text(self, item: OutboxItem) -> None:
        self._store.mark_attempt(item.id, self._clock())
        msg = OutboundText(chat_id=item.chat_id, body=str(item.payload["body"]), reply_to=item.reply_to)
        try:
            provider_id = await asyncio.to_thread(self._text_sender.send_text, msg)
        except SendError as exc:
            self._after_error(item, "texto", str(exc), exc.retryable, exc.motivo)
        except Exception as exc:  # error inesperado: se trata como transitorio
            logger.exception("error inesperado al enviar texto %s", item.id)
            self._after_error(item, "texto", f"{type(exc).__name__}: {exc}", True)
        else:
            self._store.mark_sent(item.id, str(provider_id), self._clock())

    async def _send_file(self, item: OutboxItem) -> None:
        self._store.mark_attempt(item.id, self._clock())
        asset = str(item.payload["asset_key"])
        msg = OutboundFile(
            chat_id=item.chat_id,
            asset_key=asset,
            caption=str(item.payload.get("caption", "")),
            reply_to=item.reply_to,
        )
        try:
            media_id = await asyncio.to_thread(self._uploader.ensure_uploaded, asset)
            provider_id = await asyncio.to_thread(self._file_sender.send_file, msg, media_id)
        except SendError as exc:
            self._after_error(item, "archivo", str(exc), exc.retryable, exc.motivo)
        except Exception as exc:
            logger.exception("error inesperado al enviar archivo %s", item.id)
            self._after_error(item, "archivo", f"{type(exc).__name__}: {exc}", True)
        else:
            self._store.mark_sent(item.id, str(provider_id), self._clock())

    def _after_error(self, item: OutboxItem, etiqueta: str, error: str, retryable: bool, motivo: str = "") -> None:
        ahora = self._clock()
        intento = item.attempts + 1
        if retryable and intento < self._settings.text_retry_max:
            espera = min(self._base * (2 ** (intento - 1)), self._cap)
            self._store.mark_retry(item.id, error, ahora + timedelta(seconds=espera))
            return
        self._store.mark_failed(item.id, error)
        if motivo:
            explicacion = _EXPLICACION_POR_MOTIVO.get(motivo, motivo)
            resumen = f"No se pudo enviar un {etiqueta}: {explicacion}. Último error: {error}"
        else:
            resumen = f"No se pudo enviar un {etiqueta} tras {intento} intento(s). Último error: {error}"
        self._store.open_handoff(item.chat_id, motivo or "envio_fallido", resumen, ahora)
