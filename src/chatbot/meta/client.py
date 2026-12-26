"""Cliente de la Cloud API de WhatsApp (Graph API) con httpx. Solo usa la API pública de Meta.

Endpoints:
  POST {raiz}/{phone_number_id}/messages   texto, documento o video
  POST {raiz}/{phone_number_id}/media      subida de un archivo (multipart/form-data)
Documentación:
  https://developers.facebook.com/documentation/business-messaging/whatsapp/messages/send-messages
  https://developers.facebook.com/docs/whatsapp/cloud-api/reference/media

Clasificación de errores (SendError.retryable):
- HTTP 429, HTTP 5xx, respuestas sin el id esperado, tiempos agotados y errores de red: reintentable.
- Otros 4xx: definitivos, salvo los códigos de límite de tasa que Meta documenta como de reintento
  (4, 80007, 130429, 131056). Ver https://developers.facebook.com/docs/whatsapp/cloud-api/support/error-codes
- 131047 (más de 24 horas desde la última respuesta del cliente): definitivo, con motivo "fuera_de_ventana"
  para que el caso de asesor lo registre. Solo una plantilla aprobada por Meta puede responder (fila 44).
El token de acceso va en el encabezado Authorization y nunca aparece en los mensajes de error.
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from pathlib import Path
from typing import Any

import httpx

from chatbot.contracts import OutboundFile, OutboundText, SendError
from chatbot.meta.config import MetaConfig

logger = logging.getLogger(__name__)

TIEMPO_DE_ESPERA_SEGUNDOS = 20.0
CODIGOS_DE_REINTENTO = frozenset({4, 80007, 130429, 131056})
CODIGO_FUERA_DE_VENTANA = 131047  # más de 24 horas desde la última respuesta del cliente (SUPUESTOS #62)
MOTIVO_FUERA_DE_VENTANA = "fuera_de_ventana"
TIPOS_DE_ARCHIVO = ("document", "video")


class MetaClient:
    """Llamadas HTTP a la Cloud API. Requiere las cuatro credenciales (modo real)."""

    def __init__(
        self,
        config: MetaConfig,
        *,
        transport: httpx.BaseTransport | None = None,
        timeout: float = TIEMPO_DE_ESPERA_SEGUNDOS,
    ) -> None:
        if config.modo != "real":
            raise RuntimeError("MetaClient necesita las cuatro credenciales; faltan: " + ", ".join(config.faltantes()))
        self._config = config
        self._http = httpx.Client(
            headers={"Authorization": f"Bearer {config.access_token}"},
            timeout=timeout,
            transport=transport,
        )

    def close(self) -> None:
        self._http.close()

    def send(self, payload: dict[str, Any]) -> str:
        """Envía un mensaje ya armado y devuelve el id del mensaje saliente."""
        datos = self._request("POST", self._url("messages"), json=payload)
        return _message_id(datos)

    def upload(self, path: Path, mime_type: str) -> str:
        """Sube un archivo y devuelve su id de media (vence a los 30 días)."""
        try:
            contenido = path.read_bytes()
        except OSError as exc:
            raise SendError(f"no se pudo leer el archivo {path.name}", retryable=False) from exc
        datos = self._request(
            "POST",
            self._url("media"),
            data={"messaging_product": "whatsapp"},
            files={"file": (path.name, contenido, mime_type)},
        )
        media_id = datos.get("id")
        if not isinstance(media_id, str) or not media_id:
            raise SendError("Meta aceptó la subida sin id de archivo", retryable=True)
        return media_id

    def _url(self, sufijo: str) -> str:
        return f"{self._config.raiz_graph}/{self._config.phone_number_id}/{sufijo}"

    def _request(self, metodo: str, url: str, **kwargs: Any) -> dict[str, Any]:
        try:
            respuesta = self._http.request(metodo, url, **kwargs)
        except httpx.TimeoutException as exc:
            raise SendError(f"Meta no respondió a tiempo ({type(exc).__name__})", retryable=True) from exc
        except httpx.HTTPError as exc:
            raise SendError(f"error de red con Meta ({type(exc).__name__})", retryable=True) from exc
        return _interpret(respuesta)


class MetaTextSender:
    """Implementa TextSender: envía un texto y devuelve el id del mensaje saliente."""

    def __init__(self, client: MetaClient) -> None:
        self._client = client

    def send_text(self, msg: OutboundText) -> str:
        return self._client.send(text_payload(msg.chat_id, msg.body))


class MetaFileSender:
    """Implementa FileSender: envía un archivo ya subido como documento o video.

    kind_of(asset_key) dice si la clave es "document" o "video" (lo resuelve MediaRegistry).
    """

    def __init__(self, client: MetaClient, kind_of: Callable[[str], str]) -> None:
        self._client = client
        self._kind_of = kind_of

    def send_file(self, msg: OutboundFile, media_id: str) -> str:
        tipo = self._kind_of(msg.asset_key)
        if tipo not in TIPOS_DE_ARCHIVO:
            raise SendError(f"tipo de archivo no soportado: {tipo!r}", retryable=False)
        return self._client.send(media_payload(msg.chat_id, tipo, media_id, msg.caption))


def destino_de(chat_id: str) -> str:
    """Destino de Meta: número internacional con "+" (H-08).

    Sin el "+", Meta antepone a ese número el código de país del número del negocio y el mensaje puede
    llegar a otro país. La documentación de send-messages da el ejemplo "(631) 555-1234", que sin "+" se
    convierte en "+916315551234" ("Potentially wrong number").
    """
    numero = chat_id.strip()
    return "+" + numero if numero.isdigit() else numero


def text_payload(destino: str, cuerpo: str) -> dict[str, Any]:
    return {
        "messaging_product": "whatsapp",
        "recipient_type": "individual",
        "to": destino_de(destino),
        "type": "text",
        "text": {"body": cuerpo},
    }


def media_payload(destino: str, tipo: str, media_id: str, pie: str = "") -> dict[str, Any]:
    contenido: dict[str, str] = {"id": media_id}
    if pie:
        contenido["caption"] = pie
    return {
        "messaging_product": "whatsapp",
        "recipient_type": "individual",
        "to": destino_de(destino),
        "type": tipo,
        tipo: contenido,
    }


def _interpret(respuesta: httpx.Response) -> dict[str, Any]:
    codigo = respuesta.status_code
    if 200 <= codigo < 300:
        try:
            datos = respuesta.json()
        except ValueError as exc:
            raise SendError("Meta respondió sin JSON válido", retryable=True) from exc
        if not isinstance(datos, dict):
            raise SendError("Meta respondió con una forma inesperada", retryable=True)
        return datos
    if codigo == 429 or codigo >= 500:
        raise SendError(f"Meta respondió HTTP {codigo}; se reintenta", retryable=True)
    if 400 <= codigo < 500:
        codigo_meta, detalle = _graph_error(respuesta)
        etiqueta = str(codigo_meta) if codigo_meta is not None else "desconocido"
        if codigo_meta == CODIGO_FUERA_DE_VENTANA:
            raise SendError(
                f"Meta rechazó la petición (HTTP {codigo}, código {etiqueta}): fuera de la ventana de 24 horas; "
                f"solo una plantilla aprobada puede responder. {detalle}",
                retryable=False,
                motivo=MOTIVO_FUERA_DE_VENTANA,
            )
        raise SendError(
            f"Meta rechazó la petición (HTTP {codigo}, código {etiqueta}): {detalle}",
            retryable=codigo_meta in CODIGOS_DE_REINTENTO,
        )
    raise SendError(f"Meta respondió HTTP {codigo}", retryable=True)


def _graph_error(respuesta: httpx.Response) -> tuple[int | None, str]:
    try:
        cuerpo = respuesta.json()
    except ValueError:
        return None, "sin detalle"
    error = cuerpo.get("error") if isinstance(cuerpo, dict) else None
    if not isinstance(error, dict):
        return None, "sin detalle"
    codigo = error.get("code")
    codigo = codigo if isinstance(codigo, int) and not isinstance(codigo, bool) else None
    mensaje = error.get("message")
    detalle = mensaje[:200] if isinstance(mensaje, str) and mensaje else "sin mensaje"
    traza = error.get("fbtrace_id")
    if isinstance(traza, str) and traza:
        detalle += f" (fbtrace_id {traza[:40]})"
    return codigo, detalle


def _message_id(datos: dict[str, Any]) -> str:
    mensajes = datos.get("messages")
    if isinstance(mensajes, list) and mensajes and isinstance(mensajes[0], dict):
        identificador = mensajes[0].get("id")
        if isinstance(identificador, str) and identificador:
            return identificador
    raise SendError("Meta aceptó el envío sin id de mensaje", retryable=True)
