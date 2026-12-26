"""Audio (fase 6): sin transcriptor, el cliente recibe la respuesta acordada; un fallo nunca tumba el lote."""

from __future__ import annotations

import logging
import sys
import types
from types import SimpleNamespace

import pytest

from chatbot.contracts import MessageKind
from chatbot.ops.audio import (
    RESPUESTA_SIN_TRANSCRIPCION,
    FasterWhisperTranscriber,
    NullTranscriber,
    ResultadoAudio,
    TranscripcionNoDisponible,
    TranscriptorNoInstalado,
    aplicar_transcripcion,
    texto_de_audio,
)

from fakes import msg
from ops.ayudas import LUNES_10_LIMA


class _TranscriptorFalso:
    def __init__(self, resultado: str = "", error: Exception | None = None):
        self.resultado = resultado
        self.error = error
        self.recibidos: list[tuple[bytes, str]] = []

    def transcribir(self, audio_bytes: bytes, mime: str = "audio/ogg") -> str:
        self.recibidos.append((audio_bytes, mime))
        if self.error is not None:
            raise self.error
        return self.resultado


def test_sin_transcriptor_responde_que_solo_se_lee_texto():
    assert RESPUESTA_SIN_TRANSCRIPCION == "Por ahora leo solo texto; ¿me lo escribes?"
    assert texto_de_audio(NullTranscriber(), b"\x00\x01") == ResultadoAudio("", RESPUESTA_SIN_TRANSCRIPCION)
    with pytest.raises(TranscripcionNoDisponible):
        NullTranscriber().transcribir(b"\x00")


def test_sin_audio_no_se_intenta_transcribir():
    transcriptor = _TranscriptorFalso(resultado="hola")
    assert texto_de_audio(transcriptor, None) == ResultadoAudio("", RESPUESTA_SIN_TRANSCRIPCION)
    assert texto_de_audio(transcriptor, b"") == ResultadoAudio("", RESPUESTA_SIN_TRANSCRIPCION)
    assert transcriptor.recibidos == []


def test_transcripcion_con_texto_se_limpia_y_se_usa():
    transcriptor = _TranscriptorFalso(resultado="  quiero info del curso  ")
    assert texto_de_audio(transcriptor, b"ogg-bytes", "audio/ogg") == ResultadoAudio("quiero info del curso", None)
    assert transcriptor.recibidos == [(b"ogg-bytes", "audio/ogg")]


def test_transcripcion_vacia_pide_que_lo_escriban():
    assert texto_de_audio(_TranscriptorFalso(resultado="   "), b"x") == ResultadoAudio("", RESPUESTA_SIN_TRANSCRIPCION)


def test_un_fallo_del_modelo_no_tumba_el_lote(caplog):
    transcriptor = _TranscriptorFalso(error=RuntimeError("modelo corrupto"))
    with caplog.at_level(logging.ERROR):
        resultado = texto_de_audio(transcriptor, b"x")
    assert resultado == ResultadoAudio("", RESPUESTA_SIN_TRANSCRIPCION)
    assert "falló la transcripción" in caplog.text


def test_sin_la_libreria_el_error_dice_que_instalar(monkeypatch):
    monkeypatch.setitem(sys.modules, "faster_whisper", None)  # simula que el paquete no está instalado
    with pytest.raises(TranscriptorNoInstalado, match="faster-whisper"):
        FasterWhisperTranscriber()


def test_faster_whisper_con_un_modelo_de_prueba(monkeypatch):
    class _ModeloFalso:
        def __init__(self, modelo, device, compute_type):
            self.configuracion = (modelo, device, compute_type)

        def transcribe(self, archivo, language):
            assert language == "es"
            assert archivo.read() == b"ogg"
            return [SimpleNamespace(text=" quiero "), SimpleNamespace(text="info ")], None

    libreria = types.ModuleType("faster_whisper")
    libreria.WhisperModel = _ModeloFalso
    monkeypatch.setitem(sys.modules, "faster_whisper", libreria)

    transcriptor = FasterWhisperTranscriber("tiny")
    assert transcriptor.transcribir(b"ogg") == "quiero info"
    assert texto_de_audio(transcriptor, b"ogg") == ResultadoAudio("quiero info", None)


def test_aplicar_la_transcripcion_solo_cambia_el_texto():
    mensaje = msg("e1", "", chat="51999000001", kind=MessageKind.AUDIO, at=LUNES_10_LIMA)
    nuevo = aplicar_transcripcion(mensaje, ResultadoAudio("hola", None))
    assert nuevo.text == "hola"
    assert nuevo.external_id == "e1" and nuevo.kind is MessageKind.AUDIO and nuevo.chat_id == mensaje.chat_id
    assert aplicar_transcripcion(mensaje, ResultadoAudio("", RESPUESTA_SIN_TRANSCRIPCION)) is mensaje
