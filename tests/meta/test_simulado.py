"""Emisores simulados: cuentan envíos, devuelven ids y no tocan la red."""

import socket

from chatbot.contracts import OutboundFile, OutboundText
from chatbot.meta.simulado import SimulatedFileSender, SimulatedTextSender, SimulatedUploader


def test_texto_simulado_cuenta_y_devuelve_ids_distintos(monkeypatch):
    def prohibido(*args, **kwargs):
        raise AssertionError("el modo simulado no debe abrir conexiones")

    monkeypatch.setattr(socket, "create_connection", prohibido)
    sender = SimulatedTextSender()
    primero = sender.send_text(OutboundText(chat_id="51999000001", body="Hola"))
    segundo = sender.send_text(OutboundText(chat_id="51999000001", body="Adiós"))
    assert primero != segundo
    assert sender.enviados == 2


def test_archivo_y_subida_simulados():
    uploader = SimulatedUploader()
    media_id = uploader.ensure_uploaded("brochure-excel")
    assert media_id == "sim-media-brochure-excel"
    sender = SimulatedFileSender()
    id_saliente = sender.send_file(OutboundFile(chat_id="51999000001", asset_key="brochure-excel"), media_id)
    assert id_saliente.startswith("sim-archivo-")
    assert sender.enviados == 1
