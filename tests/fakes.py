"""Ayudas compartidas por las pruebas de la fase 1: catálogo de prueba, mensajes, reloj virtual y envíos falsos."""

from __future__ import annotations

import asyncio
import threading
from datetime import datetime, timedelta, timezone
from typing import Any

from chatbot.catalog import Catalog
from chatbot.config import Settings
from chatbot.contracts import InboundMessage, MessageKind, OutboundFile, OutboundText, Referral, SendError

# Lunes 2026-12-21 a las 10:00 de Lima (15:00 UTC) para empezar dentro de horario.
UTC = timezone.utc
EN_HORARIO_UTC = datetime(2026, 12, 21, 15, 0, tzinfo=UTC)

FICHA = {
    "precio": "S/ 350",
    "inicio": "15 de enero de 2027",
    "horario": "lunes a viernes de 19:00 a 21:00",
    "modalidad": "presencial",
    "duracion": "8 semanas",
    "certificado": "certificado del centro",
    "requisitos": "ninguno",
}

CATALOGO_PRUEBA: dict[str, Any] = {
    "_nota": "datos de prueba, no reales",
    "cursos": [
        {
            "id": "excel-basico",
            "nombre": "Excel básico",
            "alias": ["excel basico", "curso de excel"],
            "ficha": dict(FICHA),
            "promociones": [
                {"texto": "10% de descuento", "vence": "2026-12-31"},
                {"texto": "Promo vencida", "vence": "2026-12-20"},
                {"texto": "Promo sin fecha", "vence": None},
            ],
            "archivos": {"brochure": "brochure-excel", "video": "video-excel"},
            "aprobado": True,
        },
        {
            "id": "gestion-proyectos",
            "nombre": "Gestión de proyectos",
            "alias": ["gestion de proyectos"],
            "ficha": dict(FICHA, precio="S/ 500"),
            "promociones": [],
            "archivos": {"brochure": "brochure-gestion"},
            "aprobado": True,
        },
        {
            "id": "python",
            "nombre": "Python (no aprobado)",
            "alias": ["python", "programacion python"],
            "ficha": {k: "por definir" for k in FICHA},
            "promociones": [],
            "archivos": {"brochure": "brochure-python"},
            "aprobado": False,
        },
    ],
}


def make_catalog(data: dict[str, Any] | None = None) -> Catalog:
    return Catalog.from_dict(data if data is not None else CATALOGO_PRUEBA, origen="prueba")


def make_settings(**overrides: Any) -> Settings:
    base: dict[str, Any] = dict(debounce_seconds=0.05, max_hold_seconds=0.2, mode="live")
    base.update(overrides)
    return Settings(**base)


def msg(
    ext: str,
    texto: str = "",
    *,
    chat: str = "51999000001",
    kind: MessageKind = MessageKind.TEXT,
    at: datetime = EN_HORARIO_UTC,
    headline: str | None = None,
) -> InboundMessage:
    ref = Referral(headline=headline) if headline else None
    return InboundMessage(external_id=ext, chat_id=chat, kind=kind, text=texto, received_at=at, referral=ref)


class VirtualClock:
    """Reloj controlado por la prueba. sleep() avanza el tiempo sin esperar en tiempo real."""

    def __init__(self, inicio: datetime = EN_HORARIO_UTC) -> None:
        self.ahora = inicio

    def now(self) -> datetime:
        return self.ahora

    def advance(self, segundos: float) -> None:
        self.ahora = self.ahora + timedelta(seconds=segundos)

    async def sleep(self, segundos: float) -> None:
        self.advance(segundos)
        await asyncio.sleep(0)


class ScriptedText:
    """Envío de texto falso. `plan` indica por intento: 'ok', 'retry' o 'fatal'."""

    def __init__(self, plan: list[str] | None = None) -> None:
        self.plan = list(plan or [])
        self.enviados: list[OutboundText] = []
        self.intentos = 0
        self._lock = threading.Lock()

    def send_text(self, msg: OutboundText) -> str:
        with self._lock:
            self.intentos += 1
            accion = self.plan.pop(0) if self.plan else "ok"
            if accion == "retry":
                raise SendError("red caída (simulado)", retryable=True)
            if accion == "fatal":
                raise SendError("número inválido (simulado)", retryable=False)
            self.enviados.append(msg)
            return f"wa-{len(self.enviados)}"


class ScriptedFile:
    def __init__(self) -> None:
        self.enviados: list[tuple[OutboundFile, str]] = []
        self._lock = threading.Lock()

    def send_file(self, msg: OutboundFile, media_id: str) -> str:
        with self._lock:
            self.enviados.append((msg, media_id))
            return f"wa-f-{len(self.enviados)}"


class FakeUploader:
    def __init__(self, delay_real: float = 0.0, asset_lento: str | None = None) -> None:
        self.delay_real = delay_real
        self.asset_lento = asset_lento
        self.llamadas: list[str] = []
        self._lock = threading.Lock()

    def ensure_uploaded(self, asset_key: str) -> str:
        with self._lock:
            self.llamadas.append(asset_key)
        if self.delay_real and asset_key == self.asset_lento:
            import time

            time.sleep(self.delay_real)
        return f"media-{asset_key}"


class FallbackStub:
    """Fallback de prueba: responde solo si el texto contiene 'horario de atencion'."""

    def __init__(self, body: str | None = "Atendemos de lunes a sábado.") -> None:
        self.body = body
        self.llamadas: list[tuple[str, Any]] = []

    def answer(self, text: str, course: Any) -> Any:
        from chatbot.contracts import FallbackAnswer

        self.llamadas.append((text, course))
        if self.body is None:
            return None
        return FallbackAnswer(body=self.body, intent="horario", confidence=0.9, source="intent")
