"""Apagado global y remitentes protegidos (fase 5).

Apagado: existe el archivo runs/APAGADO, o CHATBOT_APAGADO tiene un valor que no sea de desactivado
("", 0, false, no, off; sin distinguir mayúsculas ni espacios). Fallo cerrado: un valor no reconocido activa el apagado.
Mientras está activo, ningún remitente real envía ni sube archivos. El envío espera; el ítem sigue
pendiente en outbox y nunca se marca como fallido. Al quitar el interruptor sale en su orden.

Limitación: OutboxRunner no tiene pausa propia, así que el apagado espera dentro del remitente.
Si el proceso se detiene con el apagado activo, hay que llamar Remitentes.cerrar() antes de
Pipeline.stop(); si no, el hilo de envío queda en espera hasta quitar el interruptor.

wrap_senders decide según settings.mode:
  live:   remitentes reales protegidos por el apagado.
  shadow: ShadowTextSender y ShadowFileSender (ver shadow.py). Nada llega a Meta.
  off:    remitentes que rechazan. El pipeline no los llama en este modo.
"""

from __future__ import annotations

import os
import threading
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from chatbot.config import Settings
from chatbot.contracts import FileSender, MediaUploader, OutboundFile, OutboundText, SendError, TextSender
from chatbot.ops.base import carpeta_runs
from chatbot.paths import ruta
from chatbot.store import Store

APAGADO_ARCHIVO = "APAGADO"
VARIABLE_APAGADO = "CHATBOT_APAGADO"
# Valores de CHATBOT_APAGADO que dejan el apagado INACTIVO (sin distinguir mayúsculas ni espacios alrededor).
# Cualquier otro valor lo deja ACTIVO: si no se entiende el valor, se apaga.
_DESACTIVADO = frozenset({"", "0", "false", "no", "off"})


class EnvioDetenido(BaseException):
    """Se lanza dentro de un remitente cuando el proceso se cierra con el apagado activo.

    Es BaseException a propósito: OutboxRunner solo reintenta Exception. Así el ítem queda
    pendiente y sin intentos contados.
    """


def apagado_activo(runs: str | Path, environ: Mapping[str, str] | None = None) -> bool:
    """True si el apagado está activo. Sin variable ni archivo, está inactivo.

    Fallo cerrado: CHATBOT_APAGADO con un valor fuera de _DESACTIVADO lo activa. Un archivo APAGADO en la carpeta
    de la base (runs) o en paths.ruta("runs", "APAGADO") lo activa sin importar la variable.
    """
    entorno = os.environ if environ is None else environ
    if entorno.get(VARIABLE_APAGADO, "").strip().lower() not in _DESACTIVADO:
        return True
    return (Path(runs) / APAGADO_ARCHIVO).exists() or ruta("runs", APAGADO_ARCHIVO).exists()


class Guardia:
    """Estado del apagado de un proceso: espera mientras está activo y permite cerrar."""

    def __init__(self, runs: str | Path, *, poll_seconds: float = 0.5, environ: Mapping[str, str] | None = None) -> None:
        self.runs = Path(runs)
        self._poll = poll_seconds
        self._environ = environ
        self._cerrada = threading.Event()

    def activo(self) -> bool:
        return apagado_activo(self.runs, self._environ)

    def esperar_si_apagado(self) -> None:
        """Bloquea el hilo de envío mientras el apagado esté activo. Lanza EnvioDetenido si se cierra."""
        while self.activo():
            if self._cerrada.wait(self._poll):
                raise EnvioDetenido("el proceso se cierra con el apagado activo; el envío queda pendiente")

    def cerrar(self) -> None:
        self._cerrada.set()

    def reabrir(self) -> None:
        self._cerrada.clear()


class _TextoProtegido:
    def __init__(self, real: TextSender, guardia: Guardia) -> None:
        self._real = real
        self._guardia = guardia

    def send_text(self, msg: OutboundText) -> str:
        self._guardia.esperar_si_apagado()
        return self._real.send_text(msg)


class _ArchivoProtegido:
    def __init__(self, real: FileSender, guardia: Guardia) -> None:
        self._real = real
        self._guardia = guardia

    def send_file(self, msg: OutboundFile, media_id: str) -> str:
        self._guardia.esperar_si_apagado()
        return self._real.send_file(msg, media_id)


class _SubidorProtegido:
    def __init__(self, real: MediaUploader, guardia: Guardia) -> None:
        self._real = real
        self._guardia = guardia

    def ensure_uploaded(self, asset_key: str) -> str:
        self._guardia.esperar_si_apagado()
        return self._real.ensure_uploaded(asset_key)


class _Rechazo:
    """Remitente de un modo que no envía. Si alguien lo llama, el ítem falla con un motivo claro."""

    def __init__(self, motivo: str) -> None:
        self._motivo = motivo

    def send_text(self, msg: OutboundText) -> str:
        raise SendError(self._motivo, retryable=False)

    def send_file(self, msg: OutboundFile, media_id: str) -> str:
        raise SendError(self._motivo, retryable=False)

    def ensure_uploaded(self, asset_key: str) -> str:
        raise SendError(self._motivo, retryable=False)


@dataclass
class Remitentes:
    """Remitentes listos para el Pipeline, según el modo. Se entregan junto con el apagado."""

    text_sender: Any
    file_sender: Any
    uploader: Any
    modo: str
    guardia: Guardia
    store: Store
    cola: Any = None  # ColaSombra en modo shadow; None en los demás

    def cerrar(self) -> None:
        """Cierra el apagado: los envíos en espera terminan con EnvioDetenido y quedan pendientes."""
        self.guardia.cerrar()

    def reabrir(self) -> None:
        """Vuelve a permitir la espera (tras un cierre y un nuevo arranque en el mismo proceso)."""
        self.guardia.reabrir()

    def capturador(self, clock: Any = None) -> Any:
        """CapturaSombra que pasa las respuestas del outbox a la cola de revisión. Solo en modo shadow."""
        from chatbot.ops.shadow import CapturaSombra  # import tardío: shadow importa este módulo

        if self.modo != "shadow" or self.cola is None:
            raise RuntimeError("la captura solo existe con mode=shadow")
        return CapturaSombra(self.store, self.cola, clock=clock)


def wrap_senders(
    text_sender: TextSender,
    file_sender: FileSender,
    store: Store,
    settings: Settings,
    uploader: MediaUploader | None = None,
    *,
    guardia: Guardia | None = None,
) -> Remitentes:
    """Devuelve los remitentes que debe recibir el Pipeline, según settings.mode."""
    from chatbot.ops.shadow import ColaSombra, ShadowFileSender, ShadowTextSender  # import tardío

    runs = carpeta_runs(settings.db_path)
    vigilancia = guardia or Guardia(runs)
    modo = settings.mode
    if modo == "live":
        subidor = _SubidorProtegido(uploader, vigilancia) if uploader is not None else _Rechazo("no hay subidor configurado")
        return Remitentes(
            _TextoProtegido(text_sender, vigilancia), _ArchivoProtegido(file_sender, vigilancia), subidor,
            modo, vigilancia, store,
        )
    if modo == "shadow":
        cola = ColaSombra(settings, text_sender=text_sender, file_sender=file_sender, uploader=uploader, guardia=vigilancia)
        return Remitentes(
            ShadowTextSender(cola), ShadowFileSender(cola), _Rechazo("modo sombra: no se sube nada a Meta"),
            modo, vigilancia, store, cola,
        )
    motivo = "modo off: no se envía nada"
    return Remitentes(_Rechazo(motivo), _Rechazo(motivo), _Rechazo(motivo), modo, vigilancia, store)
