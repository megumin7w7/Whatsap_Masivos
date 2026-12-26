"""Convierte el JSON de un webhook de Meta en mensajes del contrato (InboundMessage).

Formato de referencia: https://developers.facebook.com/docs/whatsapp/cloud-api/webhooks/components
- Los eventos de estado (statuses) de nuestros envíos se cuentan y se ignoran.
- Un mensaje con datos faltantes o inválidos se omite y se cuenta; no rompe el lote.
- Un tipo que no conocemos (interactive, unsupported, etc.) se entrega como MessageKind.OTHER.
  Sticker y reacción tienen tipo propio: se guardan y no reciben respuesta.
- Identificación (sección "User identifiers" de la misma referencia): "from_user_id" (BSUID) va siempre en
  los mensajes entrantes; "from" (teléfono) se omite si el usuario tiene nombre de usuario y no hay teléfono.
  Por eso: teléfono si está; si no, BSUID con motivo "sin_telefono"; si no hay ninguno, marcador con motivo
  "sin_identificador". Estos dos motivos se guardan con su caso para el asesor y el bot no les responde.
- Los mensajes de otro número de teléfono (si se pasa phone_number_id) se cuentan como ajenos.
- No se guardan nombres de perfil ni contenido en el log: solo conteos.
"""

from __future__ import annotations

import hashlib
import logging
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any

from chatbot.contracts import InboundMessage, MessageKind, Referral

logger = logging.getLogger(__name__)

OBJETO_WHATSAPP = "whatsapp_business_account"
MOTIVO_SIN_TELEFONO = "sin_telefono"
MOTIVO_SIN_IDENTIFICADOR = "sin_identificador"
_TIPOS = {
    "text": MessageKind.TEXT,
    "audio": MessageKind.AUDIO,
    "image": MessageKind.IMAGE,
    "video": MessageKind.VIDEO,
    "document": MessageKind.DOCUMENT,
    "sticker": MessageKind.STICKER,
    "reaction": MessageKind.REACTION,
}


@dataclass(frozen=True)
class ParseResult:
    messages: tuple[InboundMessage, ...] = ()
    statuses: int = 0  # eventos de estado de envíos salientes; se ignoran
    skipped: int = 0  # mensajes con datos faltantes o inválidos
    foreign: int = 0  # cambios de otro número de teléfono u otro objeto
    sin_telefono: int = 0  # mensajes identificados solo por BSUID (se guardan con caso)
    sin_identificador: int = 0  # mensajes sin teléfono ni BSUID (se guardan con caso)


def parse_webhook(payload: Any, *, phone_number_id: str | None = None) -> ParseResult:
    """Extrae los mensajes de un webhook. No lanza excepciones por datos mal formados."""
    if not isinstance(payload, dict):
        logger.warning("webhook: la raíz no es un objeto JSON; se omite")
        return ParseResult(skipped=1)
    if payload.get("object") != OBJETO_WHATSAPP:
        logger.info("webhook de otro objeto; se ignora")
        return ParseResult(foreign=1)

    messages: list[InboundMessage] = []
    statuses = skipped = foreign = 0
    for entry in _list(payload.get("entry")):
        for change in _list(_dict(entry).get("changes")):
            value = _dict(change).get("value")
            if not isinstance(value, dict):
                skipped += 1
                continue
            numero = _dict(value.get("metadata")).get("phone_number_id")
            if phone_number_id and numero is not None and str(numero) != phone_number_id:
                foreign += 1
                continue
            statuses += len(_list(value.get("statuses")))
            raw_messages = value.get("messages")
            if raw_messages is None:
                continue
            if not isinstance(raw_messages, list):
                skipped += 1
                continue
            for raw in raw_messages:
                try:
                    messages.append(_message(raw))
                except (ValueError, TypeError) as exc:
                    skipped += 1
                    logger.warning("mensaje omitido: %s", exc)
    sin_telefono = sum(1 for m in messages if m.motivo_caso == MOTIVO_SIN_TELEFONO)
    sin_identificador = sum(1 for m in messages if m.motivo_caso == MOTIVO_SIN_IDENTIFICADOR)
    return ParseResult(tuple(messages), statuses, skipped, foreign, sin_telefono, sin_identificador)


def _message(raw: Any) -> InboundMessage:
    if not isinstance(raw, dict):
        raise TypeError("el mensaje no es un objeto")
    external_id = _required_text(raw, "id")
    received_at = _timestamp(raw.get("timestamp"))
    chat_id, motivo = _identificador(raw, external_id)
    tipo = raw.get("type")
    kind = _TIPOS.get(tipo, MessageKind.OTHER) if isinstance(tipo, str) else MessageKind.OTHER

    text = ""
    media_id = None
    if kind is MessageKind.TEXT:
        text = _str(_dict(raw.get("text")).get("body"))
    elif kind is not MessageKind.OTHER:
        content = _dict(raw.get(tipo))
        media_id = _optional_text(content.get("id"))
        if kind not in (MessageKind.AUDIO, MessageKind.STICKER, MessageKind.REACTION):  # sin pie de foto
            text = _str(content.get("caption"))
    return InboundMessage(
        external_id=external_id,
        chat_id=chat_id,
        kind=kind,
        text=text,
        received_at=received_at,
        referral=_referral(raw.get("referral")),
        media_id=media_id,
        motivo_caso=motivo,
    )


def _identificador(raw: dict[str, Any], external_id: str) -> tuple[str, str | None]:
    """Quién escribió: teléfono ('from'); si Meta no lo entrega, el BSUID ('from_user_id'); si no hay ninguno,
    un marcador estable derivado del id del mensaje. Devuelve (chat_id, motivo_caso)."""
    telefono = _optional_text(raw.get("from"))
    if telefono is not None:
        return telefono, None
    bsuid = _optional_text(raw.get("from_user_id"))
    if bsuid is not None:
        return bsuid, MOTIVO_SIN_TELEFONO
    digest = hashlib.sha256(external_id.encode("utf-8")).hexdigest()[:16]
    return f"sin-identificador-{digest}", MOTIVO_SIN_IDENTIFICADOR


def _referral(raw: Any) -> Referral | None:
    if not isinstance(raw, dict):
        return None
    referral = Referral(
        source_url=_optional_text(raw.get("source_url")),
        headline=_optional_text(raw.get("headline")),
        ctwa_clid=_optional_text(raw.get("ctwa_clid")),
    )
    if referral.source_url is None and referral.headline is None and referral.ctwa_clid is None:
        return None
    return referral


def _timestamp(value: Any) -> datetime:
    if value is None or isinstance(value, bool):
        raise ValueError("falta 'timestamp'")
    try:
        segundos = int(str(value).strip())
        return datetime.fromtimestamp(segundos, tz=timezone.utc)
    except (ValueError, OverflowError, OSError) as exc:
        raise ValueError("'timestamp' no es una fecha válida") from exc


def _required_text(raw: dict[str, Any], key: str) -> str:
    value = raw.get(key)
    if isinstance(value, int) and not isinstance(value, bool):
        value = str(value)
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"falta '{key}'")
    return value.strip()


def _optional_text(value: Any) -> str | None:
    if isinstance(value, int) and not isinstance(value, bool):
        value = str(value)
    if isinstance(value, str) and value.strip():
        return value.strip()
    return None


def _str(value: Any) -> str:
    return value if isinstance(value, str) else ""


def _dict(value: Any) -> dict[str, Any]:
    return value if isinstance(value, dict) else {}


def _list(value: Any) -> list[Any]:
    return value if isinstance(value, list) else []
