"""Carriles por chat: orden, concurrencia entre chats, debounce, tope de espera, errores y drenado."""

from __future__ import annotations

import asyncio
import time

from chatbot.lanes import LaneDispatcher


def test_per_chat_order_and_no_loss_across_batches():
    async def scenario():
        recibidos: list[tuple[str, list[int]]] = []

        async def handler(chat, batch):
            recibidos.append((chat, batch))
            await asyncio.sleep(0.01)

        lanes = LaneDispatcher(handler, debounce_seconds=0.02, max_hold_seconds=0.05)
        for i in range(12):
            await lanes.submit("A", i)
            if i % 4 == 3:
                await asyncio.sleep(0.03)  # fuerza lotes distintos
        await lanes.stop()
        return recibidos

    recibidos = asyncio.run(scenario())
    assert all(chat == "A" for chat, _ in recibidos)
    assert len(recibidos) >= 2
    assert [x for _, lote in recibidos for x in lote] == list(range(12))


def test_different_chats_run_concurrently():
    async def scenario():
        evento_b = asyncio.Event()
        orden: list[str] = []

        async def handler(chat, batch):
            if chat == "A":
                orden.append("A-inicia")
                await asyncio.wait_for(evento_b.wait(), timeout=2)  # solo termina si B corre mientras A espera
                orden.append("A-termina")
            else:
                orden.append("B")
                evento_b.set()

        lanes = LaneDispatcher(handler, debounce_seconds=0.01, max_hold_seconds=0.05)
        await lanes.submit("A", 1)
        await lanes.submit("B", 1)
        await lanes.stop()
        return orden

    orden = asyncio.run(scenario())
    assert orden.index("B") < orden.index("A-termina")


def test_debounce_groups_close_messages_and_separates_late_ones():
    async def scenario():
        lotes: list[list[int]] = []

        async def handler(chat, batch):
            lotes.append(batch)

        lanes = LaneDispatcher(handler, debounce_seconds=0.08, max_hold_seconds=1.0)
        await lanes.submit("A", 1)
        await asyncio.sleep(0.01)
        await lanes.submit("A", 2)
        await asyncio.sleep(0.3)  # silencio mayor que el debounce
        await lanes.submit("A", 3)
        await asyncio.sleep(0.3)
        await lanes.stop()
        return lotes

    assert asyncio.run(scenario()) == [[1, 2], [3]]


def test_max_hold_closes_batch_even_when_messages_keep_coming():
    async def scenario():
        lotes: list[list[int]] = []

        async def handler(chat, batch):
            lotes.append(batch)

        lanes = LaneDispatcher(handler, debounce_seconds=0.2, max_hold_seconds=0.1)
        for i in range(10):
            await lanes.submit("A", i)
            await asyncio.sleep(0.03)
        await lanes.stop()
        return lotes

    lotes = asyncio.run(scenario())
    assert len(lotes) >= 2  # sin tope, todo sería un solo lote
    assert [x for lote in lotes for x in lote] == list(range(10))


def test_handler_exception_is_logged_and_worker_keeps_going(caplog):
    async def scenario():
        procesados: list[list[int]] = []

        async def handler(chat, batch):
            if batch == [1]:
                raise RuntimeError("fallo simulado")
            procesados.append(batch)

        lanes = LaneDispatcher(handler, debounce_seconds=0.02, max_hold_seconds=0.1)
        await lanes.submit("A", 1)
        await asyncio.sleep(0.1)
        await lanes.submit("A", 2)
        await lanes.stop()
        return procesados

    assert asyncio.run(scenario()) == [[2]]
    assert "fallo simulado" in caplog.text or any("carril" in r.getMessage() for r in caplog.records)


def test_stop_drains_pending_without_waiting_for_debounce():
    async def scenario():
        lotes: list[list[int]] = []

        async def handler(chat, batch):
            lotes.append(batch)

        lanes = LaneDispatcher(handler, debounce_seconds=30.0, max_hold_seconds=60.0)
        for i in range(3):
            await lanes.submit("A", i)
        inicio = time.monotonic()
        await lanes.stop()
        return lotes, time.monotonic() - inicio

    lotes, duracion = asyncio.run(scenario())
    assert [x for lote in lotes for x in lote] == [0, 1, 2]
    assert duracion < 2.0


def test_idle_lane_is_released_and_recreated():
    async def scenario():
        lotes: list[list[int]] = []

        async def handler(chat, batch):
            lotes.append(batch)

        lanes = LaneDispatcher(handler, debounce_seconds=0.01, max_hold_seconds=0.05, idle_seconds=0.05)
        await lanes.submit("A", 1)
        await asyncio.sleep(0.2)
        liberado = lanes.active_lanes == 0
        await lanes.submit("A", 2)
        await asyncio.sleep(0.1)
        await lanes.stop()
        return liberado, lotes

    liberado, lotes = asyncio.run(scenario())
    assert liberado
    assert lotes == [[1], [2]]


def test_submit_after_stop_is_rejected():
    async def scenario():
        async def handler(chat, batch):
            return None

        lanes = LaneDispatcher(handler, debounce_seconds=0.01, max_hold_seconds=0.05)
        await lanes.stop()
        try:
            await lanes.submit("A", 1)
        except RuntimeError:
            return True
        return False

    assert asyncio.run(scenario()) is True


def test_max_hold_counts_from_arrival_not_from_dequeue():
    async def scenario():
        lotes: list[list[int]] = []

        async def handler(chat, batch):
            lotes.append(batch)
            if batch == [1]:
                await asyncio.sleep(0.3)  # el carril está ocupado; 2 y 3 llegan mientras tanto

        lanes = LaneDispatcher(handler, debounce_seconds=0.05, max_hold_seconds=0.1)
        await lanes.submit("A", 1)
        await asyncio.sleep(0.05)
        await lanes.submit("A", 2)
        await asyncio.sleep(0.05)
        await lanes.submit("A", 3)
        await lanes.stop()
        return lotes

    # Si el tope contara desde que el carril desencola, 2 y 3 irían juntos. Cuenta desde su llegada.
    assert asyncio.run(scenario()) == [[1], [2], [3]]
