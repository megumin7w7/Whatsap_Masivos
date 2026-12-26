"""Audio (fase 6): transcripción opcional de notas de voz.

Por defecto no hay transcriptor. NullTranscriber no transcribe: el cliente recibe
"Por ahora leo solo texto; ¿me lo escribes?". FasterWhisperTranscriber se importa al crearlo, no al
importar este módulo; si falta la librería, el error dice qué instalar.

faster-whisper no está en pyproject.toml. Instalarla solo en el equipo real y solo si Luis decide que el
audio entra en la versión 1 (ver docs/FASE4_6.md).
"""

from __future__ import annotations

import io
import logging
from dataclasses import dataclass, replace
from typing import Protocol

from chatbot.contracts import InboundMessage

logger = logging.getLogger(__name__)
RESPUESTA_SIN_TRANSCRIPCION = "Por ahora leo solo texto; ¿me lo escribes?"


class TranscripcionNoDisponible(RuntimeError):
    """No hay texto del audio. El mensaje de la excepción no se usa: se responde RESPUESTA_SIN_TRANSCRIPCION."""


class TranscriptorNoInstalado(RuntimeError):
    """Falta la librería de transcripción en este equipo."""


class Transcriber(Protocol):
    def transcribir(self, audio: bytes, mime: str = "audio/ogg") -> str: ...


class NullTranscriber:
    """Transcriptor por defecto: no transcribe nada."""

    def transcribir(self, audio: bytes, mime: str = "audio/ogg") -> str:
        raise TranscripcionNoDisponible("sin transcriptor configurado")


class FasterWhisperTranscriber:
    """Transcripción local con faster-whisper. Se carga el modelo al crear el objeto."""

    def __init__(self, modelo: str = "small", *, idioma: str = "es", dispositivo: str = "cpu", tipo_computo: str = "int8") -> None:
        try:
            from faster_whisper import WhisperModel  # import tardío: la librería es opcional
        except ImportError as exc:
            raise TranscriptorNoInstalado(
                "falta la librería faster-whisper; instálela en el equipo real con 'pip install faster-whisper', "
                "o use NullTranscriber"
            ) from exc
        self._idioma = idioma
        self._modelo = WhisperModel(modelo, device=dispositivo, compute_type=tipo_computo)

    def transcribir(self, audio: bytes, mime: str = "audio/ogg") -> str:
        segmentos, _ = self._modelo.transcribe(io.BytesIO(audio), language=self._idioma)
        return " ".join(segmento.text.strip() for segmento in segmentos).strip()


@dataclass(frozen=True)
class ResultadoAudio:
    texto: str  # "" si no hubo transcripción
    respuesta: str | None  # lo que se responde al cliente cuando no hay texto


def texto_de_audio(transcriptor: Transcriber, audio: bytes | None, mime: str = "audio/ogg") -> ResultadoAudio:
    """Transcribe un audio. Si no se puede, devuelve la respuesta para el cliente; nunca lanza."""
    if not audio:
        return ResultadoAudio("", RESPUESTA_SIN_TRANSCRIPCION)
    try:
        texto = transcriptor.transcribir(audio, mime).strip()
    except TranscripcionNoDisponible:
        return ResultadoAudio("", RESPUESTA_SIN_TRANSCRIPCION)
    except Exception:  # un fallo del modelo no debe tumbar el lote del chat
        logger.exception("falló la transcripción; se responde sin texto")
        return ResultadoAudio("", RESPUESTA_SIN_TRANSCRIPCION)
    if not texto:
        return ResultadoAudio("", RESPUESTA_SIN_TRANSCRIPCION)
    return ResultadoAudio(texto, None)


def aplicar_transcripcion(mensaje: InboundMessage, resultado: ResultadoAudio) -> InboundMessage:
    """Copia del mensaje con el texto transcrito. Sin texto, devuelve el mensaje igual."""
    return replace(mensaje, text=resultado.texto) if resultado.texto else mensaje
