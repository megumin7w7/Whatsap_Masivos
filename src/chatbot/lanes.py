"""Carriles por chat: un worker asíncrono por chat_id.

Garantías:
- Los mensajes de un chat se procesan en orden, uno lote a la vez.
- Chats distintos corren en paralelo.
- Un lote se cierra cuando pasan debounce_seconds sin mensajes nuevos del chat,
  o cuando pasan max_hold_seconds desde su primer mensaje.
- Una excepción en el handler se registra y no mata al worker.
- stop() cierra la entrada, procesa lo pendiente y regresa.
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Awaitable, Callable
from typing import Any, Generic, TypeVar

from chatbot.ops.base import enmascarar

logger = logging.getLogger(__name__)
T = TypeVar("T")
_WAKE = object()  # señal interna para cerrar un carril


class LaneDispatcher(Generic[T]):
    def __init__(
        self,
        handler: Callable[[str, list[T]], Awaitable[None]],
        debounce_seconds: float,
        max_hold_seconds: float,
        idle_seconds: float = 60.0,
    ) -> None:
        self._handler = handler
        self._debounce = debounce_seconds
        self._max_hold = max_hold_seconds
        self._idle = idle_seconds
        self._queues: dict[str, asyncio.Queue[Any]] = {}
        self._tasks: dict[str, asyncio.Task[None]] = {}
        self._closing = False

    @property
    def active_lanes(self) -> int:
        return len(self._queues)

    async def submit(self, chat_id: str, item: T) -> None:
        if self._closing:
            raise RuntimeError("los carriles ya se cerraron; no aceptan mensajes")
        queue = self._queues.get(chat_id)
        if queue is None:
            queue = asyncio.Queue()
            self._queues[chat_id] = queue
            self._tasks[chat_id] = asyncio.create_task(self._run_lane(chat_id, queue), name=f"lane-{chat_id}")
        queue.put_nowait((asyncio.get_running_loop().time(), item))  # hora de llegada para el tope de espera

    async def stop(self) -> None:
        """Procesa todo lo pendiente sin esperar el debounce y regresa."""
        self._closing = True
        for queue in list(self._queues.values()):
            queue.put_nowait(_WAKE)
        tasks = list(self._tasks.values())
        if tasks:
            await asyncio.gather(*tasks, return_exceptions=True)

    def _forget(self, chat_id: str, queue: asyncio.Queue[Any]) -> None:
        if self._queues.get(chat_id) is queue:
            del self._queues[chat_id]
            self._tasks.pop(chat_id, None)

    async def _dispatch(self, chat_id: str, batch: list[T]) -> None:
        try:
            await self._handler(chat_id, batch)
        except Exception:
            logger.exception("error procesando un lote del carril %s; el carril sigue activo", enmascarar(str(chat_id)))

    @staticmethod
    def _drain_nowait(queue: asyncio.Queue[Any]) -> list[Any]:
        items: list[Any] = []
        while not queue.empty():
            item = queue.get_nowait()
            if item is not _WAKE:
                items.append(item[1])
        return items

    async def _run_lane(self, chat_id: str, queue: asyncio.Queue[Any]) -> None:
        loop = asyncio.get_running_loop()
        while True:
            try:
                primero = await asyncio.wait_for(queue.get(), timeout=self._idle)
            except TimeoutError:
                if queue.empty():
                    self._forget(chat_id, queue)  # carril inactivo: se libera
                    return
                continue

            if primero is _WAKE:
                rest = self._drain_nowait(queue)
                if rest:
                    await self._dispatch(chat_id, rest)
                self._forget(chat_id, queue)
                return

            abierto, item = primero  # el tope de espera cuenta desde la llegada del primer mensaje
            batch: list[Any] = [item]
            cerrando = False
            while True:
                left = self._max_hold - (loop.time() - abierto)
                if left <= 0:
                    break
                try:
                    nxt = await asyncio.wait_for(queue.get(), timeout=min(self._debounce, left))
                except TimeoutError:
                    break
                if nxt is _WAKE:
                    cerrando = True
                    break
                batch.append(nxt[1])

            await self._dispatch(chat_id, batch)
            if cerrando:
                rest = self._drain_nowait(queue)
                if rest:
                    await self._dispatch(chat_id, rest)
                self._forget(chat_id, queue)
                return
