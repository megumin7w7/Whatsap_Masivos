"""Ayudas compartidas por las pruebas web.

chatbot.bot lo escribe otro agente. Mientras no exista, BotDePrueba cumple la misma forma que el
bot real: atributos store, catalog y pipeline, y los métodos async start, stop y receive.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from chatbot.catalog import Catalog
from chatbot.contracts import InboundMessage
from chatbot.meta.config import MetaConfig
from chatbot.meta.signature import expected_signature
from chatbot.store import Store

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures" / "meta"
SECRETO = "secreto-de-prueba"
TOKEN_VERIFICACION = "verificar-de-prueba"
TOKEN_PANEL = "panel-de-prueba"
PHONE_NUMBER_ID = "111111111111111"
CONFIG = MetaConfig(
    app_secret=SECRETO,
    verify_token=TOKEN_VERIFICACION,
    access_token="acceso-de-prueba",
    phone_number_id=PHONE_NUMBER_ID,
)
CONFIG_SIMULADO = MetaConfig()
LOCAL = ("127.0.0.1", 50000)  # el panel solo responde a la red del centro (chatbot.web.red)


def cargar_bytes(nombre: str) -> bytes:
    return (FIXTURES / nombre).read_bytes()


def cargar_json(nombre: str) -> Any:
    return json.loads(cargar_bytes(nombre))


def cabeceras_firmadas(cuerpo: bytes, secreto: str = SECRETO) -> dict[str, str]:
    return {
        "Content-Type": "application/json",
        "X-Hub-Signature-256": expected_signature(secreto, cuerpo),
    }


class BotDePrueba:
    """Bot de prueba con la forma de chatbot.bot.Bot. Sin pipeline, solo registra lo recibido."""

    def __init__(self, store: Store, catalog: Catalog, pipeline: Any = None) -> None:
        self.store = store
        self.catalog = catalog
        self.pipeline = pipeline
        self.recibidos: list[InboundMessage] = []
        self.fallar = False
        self.iniciado = False

    async def start(self) -> None:
        self.iniciado = True
        if self.pipeline is not None:
            await self.pipeline.start()

    async def stop(self) -> None:
        if self.pipeline is not None:
            await self.pipeline.stop()
        self.iniciado = False

    async def receive(self, msg: InboundMessage) -> bool:
        if self.fallar:
            raise RuntimeError("fallo simulado al registrar el mensaje")
        self.recibidos.append(msg)
        if self.pipeline is not None:
            return await self.pipeline.receive(msg)
        return True
