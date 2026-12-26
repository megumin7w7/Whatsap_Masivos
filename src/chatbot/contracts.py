"""Contratos compartidos entre módulos.

Este archivo es la fuente de verdad de los tipos que cruzan módulos
(webhook, reglas, colas, entendimiento, panel). Cambiar un nombre público
aquí obliga a revisar todos los módulos. Agregar un campo nuevo solo con
valor por defecto.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum
from typing import Mapping, Protocol, Union


class MessageKind(str, Enum):
    TEXT = "text"
    AUDIO = "audio"
    IMAGE = "image"
    VIDEO = "video"
    DOCUMENT = "document"
    STICKER = "sticker"  # se guarda; no recibe respuesta
    REACTION = "reaction"  # se guarda; no recibe respuesta
    OTHER = "other"  # cualquier otro tipo que la API entrega; recibe una frase de "solo texto"


@dataclass(frozen=True)
class Referral:
    """Datos del anuncio (Click-to-WhatsApp) cuando el cliente llegó desde uno."""

    source_url: str | None = None
    headline: str | None = None
    ctwa_clid: str | None = None


@dataclass(frozen=True)
class InboundMessage:
    """Mensaje que llega del cliente."""

    external_id: str  # id del mensaje en Meta; clave de deduplicación
    # Teléfono del cliente sin '+', por ejemplo "51999999999". Si Meta no lo entrega, el BSUID del usuario
    # (con motivo_caso="sin_telefono"); si no hay ningún identificador, un marcador (motivo "sin_identificador").
    chat_id: str
    kind: MessageKind
    text: str  # texto o pie de foto; "" si no hay
    received_at: datetime  # con zona horaria (aware)
    referral: Referral | None = None
    media_id: str | None = None  # id de archivo en Meta, si el mensaje trae uno
    # Caso que se abre al guardar el mensaje porque el bot no le responde por sí solo: "sin_telefono" o
    # "sin_identificador". None = flujo normal (el bot decide).
    motivo_caso: str | None = None


@dataclass(frozen=True)
class OutboundText:
    chat_id: str
    body: str
    reply_to: str | None = None  # external_id del mensaje que origina la respuesta


@dataclass(frozen=True)
class OutboundFile:
    chat_id: str
    asset_key: str  # archivo aprobado del catálogo, por ejemplo "brochure-curso-a"
    caption: str = ""
    reply_to: str | None = None


@dataclass(frozen=True)
class Handoff:
    """Caso que pasa a un asesor humano."""

    chat_id: str
    reason: str  # "pidio_asesor" | "reclamo" | "sin_respuesta" | "cifra_no_verificada" | "envio_fallido" | "fuera_de_ventana" | ...
    summary: str  # resumen corto para el asesor


Action = Union[OutboundText, OutboundFile, Handoff]


@dataclass(frozen=True)
class Promotion:
    text: str
    expires_on: str | None  # "YYYY-MM-DD" en hora de Lima; None = sin vencimiento


@dataclass(frozen=True)
class CourseSheet:
    """Ficha de un curso. Solo las fichas con approved=True se usan para responder."""

    course_id: str
    name: str
    aliases: tuple[str, ...]
    facts: Mapping[str, str]  # precio, inicio, horario, modalidad, duracion, certificado, requisitos
    promotions: tuple[Promotion, ...] = ()
    assets: Mapping[str, str] = field(default_factory=dict)  # rol -> asset_key, p. ej. {"brochure": "..."}
    approved: bool = False


@dataclass
class ChatState:
    """Estado de una conversación. Se guarda entre mensajes."""

    chat_id: str
    course_id: str | None = None
    handoff_open: bool = False  # hay un caso abierto con un asesor
    bot_paused: bool = False  # un asesor tomó el chat; el bot calla
    unknown_count: int = 0  # respuestas "no entendí" seguidas
    last_inbound_at: datetime | None = None
    awaiting_course: bool = False  # el bot pidió elegir curso (lista numerada) y espera la respuesta (agregado en fase 1)
    pausado_desde: datetime | None = None  # cuándo el asesor tomó el chat; los mensajes posteriores se muestran en el panel


@dataclass(frozen=True)
class Decision:
    actions: tuple[Action, ...]
    state: ChatState


@dataclass(frozen=True)
class FallbackAnswer:
    body: str
    intent: str
    confidence: float
    source: str  # "intent" | "faq" | "llm"


class Fallback(Protocol):
    """Lo que se consulta cuando las reglas no bastan (fase 2)."""

    def answer(self, text: str, course: CourseSheet | None) -> FallbackAnswer | None: ...


class SendError(Exception):
    """Error al enviar. retryable=True significa que vale la pena reintentar.

    motivo nombra la causa para el caso de asesor (por ejemplo "fuera_de_ventana"). Vacío = "envio_fallido".
    """

    def __init__(self, message: str, *, retryable: bool, motivo: str = "") -> None:
        super().__init__(message)
        self.retryable = retryable
        self.motivo = motivo


class TextSender(Protocol):
    def send_text(self, msg: OutboundText) -> str:
        """Envía un texto y devuelve el id del mensaje saliente."""
        ...


class MediaUploader(Protocol):
    def ensure_uploaded(self, asset_key: str) -> str:
        """Devuelve un media_id vigente para el archivo; sube de nuevo si venció."""
        ...


class FileSender(Protocol):
    def send_file(self, msg: OutboundFile, media_id: str) -> str:
        """Envía un archivo ya subido y devuelve el id del mensaje saliente."""
        ...


Clock = Callable[[], datetime]  # siempre aware (UTC); las reglas convierten a America/Lima
