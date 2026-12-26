"""Emisores simulados para el modo sin credenciales de Meta. No hacen ninguna llamada de red.

El bot sigue decidiendo y encolando; solo cambia el último paso. Cada envío queda contado y
el log dice que nada salió a Meta. No se registra el número del cliente ni el texto.
"""

from __future__ import annotations

import logging
import threading

from chatbot.contracts import OutboundFile, OutboundText

logger = logging.getLogger(__name__)


class SimulatedTextSender:
    """Implementa TextSender sin enviar nada."""

    def __init__(self) -> None:
        self.enviados = 0
        self._lock = threading.Lock()

    def send_text(self, msg: OutboundText) -> str:
        with self._lock:
            self.enviados += 1
            numero = self.enviados
        logger.info("modo simulado: texto no enviado (%d caracteres)", len(msg.body))
        return f"sim-texto-{numero}"


class SimulatedFileSender:
    """Implementa FileSender sin enviar nada."""

    def __init__(self) -> None:
        self.enviados = 0
        self._lock = threading.Lock()

    def send_file(self, msg: OutboundFile, media_id: str) -> str:
        with self._lock:
            self.enviados += 1
            numero = self.enviados
        logger.info("modo simulado: archivo %s no enviado", msg.asset_key)
        return f"sim-archivo-{numero}"


class SimulatedUploader:
    """Implementa MediaUploader sin subir nada."""

    def ensure_uploaded(self, asset_key: str) -> str:
        logger.info("modo simulado: archivo %s no subido", asset_key)
        return f"sim-media-{asset_key}"
