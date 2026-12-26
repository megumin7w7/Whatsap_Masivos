"""Pipeline de la fase 1: recibir, deduplicar, agrupar por chat, decidir, guardar y enviar.

Flujo de un mensaje:
  receive() -> store.record_inbound (dedup; si el bot no puede responder por sí solo, el caso se abre
               en la misma transacción y el mensaje queda procesado)
  -> LaneDispatcher (lote por chat) -> _handle: load_state -> rules.decide -> guardia de cifras
  -> store.apply_batch (estado, cola, casos y marca de procesado). Si falla, reintenta; si sigue fallando,
     los mensajes quedan 'fallido' y el chat pasa a un asesor con el caso error_interno
  -> OutboxRunner envía textos y archivos.

Modos (settings.mode): off solo registra; shadow decide y guarda sin enviar; live envía.
kill_switch: no se envía nada y cada chat pasa a un asesor (sin texto).
Los registros no llevan texto del cliente y el chat se enmascara (chatbot.ops.base.enmascarar).
"""

from __future__ import annotations

import asyncio
import logging
from collections import Counter
from collections.abc import Awaitable, Callable, Sequence
from dataclasses import replace
from datetime import datetime
from typing import Any

from chatbot import rules
from chatbot.catalog import Catalog
from chatbot.config import Frases, Settings
from chatbot.contracts import (
    ChatState,
    CourseSheet,
    Decision,
    Fallback,
    FileSender,
    Handoff,
    InboundMessage,
    MediaUploader,
    OutboundFile,
    OutboundText,
    TextSender,
)
from chatbot.lanes import LaneDispatcher
from chatbot.ops.base import enmascarar
from chatbot.outbox import OutboxRunner
from chatbot.store import Store

logger = logging.getLogger(__name__)
ReplyGuard = Callable[[str, CourseSheet | None], list[str]]
REINTENTOS_LOTE = 3  # reintentos de guardar un lote, además del primer intento
PAUSAS_REINTENTO = (0.2, 0.5, 1.0)  # segundos de espera antes de cada reintento
RESUMEN_SIN_RESPUESTA = {
    "sin_telefono": "Cliente sin teléfono visible: Meta solo entrega su identificador de usuario. El bot no le responde.",
    "sin_identificador": "Mensaje sin teléfono ni identificador de usuario. El bot no puede responderle.",
}


class Pipeline:
    def __init__(
        self,
        store: Store,
        catalog: Catalog,
        settings: Settings,
        clock: Callable[[], datetime],
        text_sender: TextSender,
        file_sender: FileSender,
        uploader: MediaUploader,
        fallback: Fallback | None = None,
        reply_guard: ReplyGuard | None = None,
        sleep: Callable[[float], Awaitable[Any]] | None = None,
        frases: Frases | None = None,
    ) -> None:
        self._store = store
        self._catalog = catalog
        self._settings = settings
        self._clock = clock
        self._fallback = fallback
        self._guard = reply_guard
        self._frases = frases
        self._sleep: Callable[[float], Awaitable[Any]] = sleep if sleep is not None else asyncio.sleep
        self._lanes = self._make_lanes()
        self._outbox = OutboxRunner(
            store, text_sender, file_sender, uploader, settings, clock,
            sleep=self._sleep,
        )
        # Cuántas veces se procesó cada external_id: se cuenta solo cuando el lote quedó guardado.
        self.processed_counts: Counter[str] = Counter()
        self.encolados: Counter[str] = Counter()  # textos y archivos que el pipeline dejó en la cola ("text" / "file")
        self.duplicates_rejected = 0
        self.batches_handled = 0
        self._started = False
        self._stopped = False

    def _make_lanes(self) -> LaneDispatcher[InboundMessage]:
        return LaneDispatcher(self._handle, self._settings.debounce_seconds, self._settings.max_hold_seconds)

    async def start(self) -> None:
        if self._started:
            return
        if self._stopped:
            self._lanes = self._make_lanes()
        self._started = True
        self._stopped = False
        await self._outbox.start()
        if self._settings.mode != "off":
            # Mensajes guardados pero no procesados (pendientes o fallidos) se retoman. Los que son muy viejos
            # caducan en _handle (rules.mensajes_caducados) y no se responden.
            for msg in self._store.unprocessed_inbound():
                await self._lanes.submit(msg.chat_id, msg)

    async def receive(self, msg: InboundMessage) -> bool:
        """True si el mensaje es nuevo; False si es duplicado (no se procesa de nuevo)."""
        if self._stopped:
            raise RuntimeError("el pipeline está detenido")
        caso = Handoff(msg.chat_id, msg.motivo_caso, _resumen_sin_respuesta(msg)) if msg.motivo_caso else None
        if not self._store.record_inbound(msg, caso=caso, now=self._clock()):
            self.duplicates_rejected += 1
            return False
        if caso is not None:  # el bot no le responde: el mensaje ya quedó procesado junto con su caso
            self.processed_counts[msg.external_id] += 1
            return True
        if self._settings.mode != "off":
            await self._lanes.submit(msg.chat_id, msg)
        return True

    async def stop(self) -> None:
        """Procesa los lotes pendientes, envía lo que está listo y regresa."""
        self._stopped = True
        await self._lanes.stop()
        await self._outbox.stop()
        self._started = False

    async def _handle(self, chat_id: str, batch: list[InboundMessage]) -> None:
        self.batches_handled += 1
        ahora = self._clock()
        ids = [msg.external_id for msg in batch]
        try:
            state = self._store.load_state(chat_id)
        except Exception:
            logger.exception("no se pudo leer el estado del chat %s", enmascarar(chat_id))
            self._marcar_fallo(chat_id, ids, ahora)
            return
        decision = self._decidir(chat_id, state, batch, ahora)

        estado = decision.state
        curso = self._catalog.approved_by_id(estado.course_id)
        textos, archivos, casos = self._separar(chat_id, decision.actions, curso)
        if casos:
            estado.handoff_open = True
            resultado = "handoff"
        elif textos or archivos:
            resultado = "respuesta"
        else:
            resultado = "silencio"
        caducados = [msg.external_id for msg in rules.mensajes_caducados(batch, ahora, self._settings)]
        guardado = await self._guardar(chat_id, estado, ids, resultado, textos, archivos, casos, ahora, caducados)
        if guardado:
            self.encolados["text"] += len(textos)
            self.encolados["file"] += len(archivos)
            for eid in ids:
                self.processed_counts[eid] += 1

    def _decidir(self, chat_id: str, state: ChatState, batch: list[InboundMessage], ahora: datetime) -> Decision:
        try:
            # ASSUMPTION (SUPUESTOS #36): kill_switch no envía nada y cada chat pasa a un asesor (sin texto).
            if self._settings.kill_switch:
                return self._kill_switch_decision(state, batch)
            return rules.decide(batch, state, self._catalog, ahora, self._settings, self._fallback, frases=self._frases)
        except Exception:
            logger.exception("error al decidir el lote del chat %s; pasa a asesor", enmascarar(chat_id))
            caso = Handoff(chat_id, "error_interno", "Error al procesar mensajes; revisar el chat.")
            return Decision((caso,), replace(state, handoff_open=True))

    def _separar(
        self, chat_id: str, acciones: Sequence[Any], curso: CourseSheet | None
    ) -> tuple[list[OutboundText], list[OutboundFile], list[Handoff]]:
        """Separa las acciones y aplica la guardia de cifras a los textos. Un texto descartado pasa a asesor."""
        textos: list[OutboundText] = []
        archivos: list[OutboundFile] = []
        casos: list[Handoff] = []
        for accion in acciones:
            if isinstance(accion, OutboundText):
                if self._guard is not None:
                    violaciones = self._guard(accion.body, curso)
                    if violaciones:
                        # Sin texto ni cifras en el registro: el aviso completo queda en el caso para el asesor.
                        logger.warning(
                            "respuesta descartada por la guardia de cifras en el chat %s (%d aviso(s))",
                            enmascarar(chat_id), len(violaciones),
                        )
                        casos.append(
                            Handoff(chat_id, "cifra_no_verificada", "Respuesta descartada: " + "; ".join(violaciones))
                        )
                        continue
                textos.append(accion)
            elif isinstance(accion, OutboundFile):
                archivos.append(accion)
            else:
                casos.append(accion)
        return textos, archivos, casos

    async def _guardar(
        self,
        chat_id: str,
        estado: ChatState,
        ids: list[str],
        resultado: str,
        textos: list[OutboundText],
        archivos: list[OutboundFile],
        casos: list[Handoff],
        ahora: datetime,
        caducados: list[str],
    ) -> bool:
        """Guarda el lote en una transacción. Reintenta con pausas cortas. True si quedó guardado."""
        for intento in range(REINTENTOS_LOTE + 1):
            try:
                self._store.apply_batch(
                    chat_id, estado, ids, resultado, textos, archivos, casos, ahora, caducados=caducados
                )
                return True
            except Exception:
                logger.exception(
                    "no se pudo guardar el lote del chat %s (intento %d de %d)",
                    enmascarar(chat_id), intento + 1, REINTENTOS_LOTE + 1,
                )
                if intento < REINTENTOS_LOTE:
                    await self._sleep(PAUSAS_REINTENTO[intento])
        self._marcar_fallo(chat_id, ids, ahora)
        return False

    def _marcar_fallo(self, chat_id: str, ids: list[str], ahora: datetime) -> None:
        """El lote no se guardó: sus mensajes quedan 'fallido' (se retoman al reiniciar) y el chat pasa a un asesor."""
        logger.error("lote del chat %s sin guardar tras los reintentos; se abre un caso para el asesor", enmascarar(chat_id))
        try:
            self._store.marcar_fallidos(ids)
        except Exception:
            logger.exception("no se pudo marcar como fallidos los mensajes del chat %s", enmascarar(chat_id))
        try:
            self._store.open_handoff(chat_id, "error_interno", "Error al guardar mensajes; revisar el chat.", ahora)
        except Exception:
            logger.exception("no se pudo abrir el caso del chat %s", enmascarar(chat_id))

    def _kill_switch_decision(self, state: ChatState, batch: list[InboundMessage]) -> Decision:
        st = replace(state, handoff_open=True)
        st.last_inbound_at = max(msg.received_at for msg in batch)
        caso = Handoff(state.chat_id, "apagado_emergencia", "Bot apagado; el chat pasa a un asesor.")
        return Decision((caso,), st)


def _resumen_sin_respuesta(msg: InboundMessage) -> str:
    base = RESUMEN_SIN_RESPUESTA.get(msg.motivo_caso or "", "Mensaje que el bot no responde.")
    extracto = (msg.text or "").strip()[:200]
    return f"{base} Mensaje: {extracto}" if extracto else base
