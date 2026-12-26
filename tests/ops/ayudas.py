"""Ayudas de las pruebas de ops: siembra de la base del bot con la API pública del Store."""

from __future__ import annotations

from datetime import datetime
from pathlib import Path

from chatbot.config import Settings
from chatbot.contracts import ChatState, Handoff, InboundMessage, MessageKind, OutboundFile, OutboundText
from chatbot.store import Store

from fakes import EN_HORARIO_UTC, make_settings, msg

# Lunes 2026-12-21 a las 10:00 de Lima (dentro de horario).
LUNES_10_LIMA: datetime = EN_HORARIO_UTC


def ajustes(tmp_path: Path, **overrides: object) -> Settings:
    """Settings con la base en tmp_path/runs/chatbot.db (así runs/ también queda en tmp_path)."""
    base: dict[str, object] = dict(db_path=str(tmp_path / "runs" / "chatbot.db"), mode="shadow")
    base.update(overrides)
    return make_settings(**base)


def recibir(
    store: Store,
    ext: str,
    chat: str,
    texto: str = "",
    *,
    at: datetime = LUNES_10_LIMA,
    headline: str | None = None,
    kind: MessageKind = MessageKind.TEXT,
) -> InboundMessage:
    """Guarda un mensaje entrante sin procesarlo (processed_at queda vacío)."""
    mensaje = msg(ext, texto, chat=chat, kind=kind, at=at, headline=headline)
    store.record_inbound(mensaje)
    return mensaje


def lote(
    store: Store,
    chat: str,
    mensajes: list[InboundMessage],
    *,
    ahora: datetime,
    outcome: str,
    textos: tuple[str, ...] = (),
    archivos: tuple[str, ...] = (),
    casos: tuple[Handoff, ...] = (),
    curso: str | None = None,
    pausado: bool = False,
) -> None:
    """Procesa un lote como lo haría el pipeline: estado, salidas, casos y marca de procesado."""
    responder_a = mensajes[-1].external_id if mensajes else None
    store.apply_batch(
        chat,
        ChatState(chat_id=chat, course_id=curso, bot_paused=pausado),
        [m.external_id for m in mensajes],
        outcome,
        [OutboundText(chat, texto, responder_a) for texto in textos],
        [OutboundFile(chat, archivo, "", responder_a) for archivo in archivos],
        list(casos),
        ahora,
    )
