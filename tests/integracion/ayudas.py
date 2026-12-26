"""Ayudas de las pruebas de integración: recibir mensajes y correr escenarios asíncronos."""

from __future__ import annotations

import asyncio
from collections.abc import Callable
from typing import Any

from chatbot.bot import Bot
from chatbot.contracts import InboundMessage
from fakes import msg

CHAT = "51999000001"


async def recibir(bot: Bot, ext: str, texto: str, *, chat: str = CHAT, titular: str | None = None) -> InboundMessage:
    """Recibe un mensaje y espera a que el bot lo decida y su salida quede vacía."""
    mensaje = msg(ext, texto, chat=chat, headline=titular, at=bot.reloj())
    assert await bot.receive(mensaje), f"el mensaje {ext} debería ser nuevo"
    assert await bot.esperar([ext], timeout=10.0), f"el bot no terminó de procesar {ext}"
    return mensaje


def correr(escenario: Callable[[], Any]) -> Any:
    return asyncio.run(escenario())
