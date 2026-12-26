"""Ventana de 24 horas (código 131047 de Meta): no se reintenta y el caso de asesor lleva el motivo.

Todo corre con httpx.MockTransport: ninguna prueba sale a la red.
"""

from __future__ import annotations

import httpx
import pytest

from chatbot.bot import RemitenteSimulado, SubidorSimulado, build_bot
from chatbot.contracts import OutboundText, SendError
from chatbot.meta.client import MetaClient, MetaTextSender
from chatbot.meta.config import MetaConfig
from fakes import EN_HORARIO_UTC
from integracion.ayudas import correr, recibir

CONFIG = MetaConfig(
    app_secret="secreto-de-prueba",
    verify_token="verificar-de-prueba",
    access_token="acceso-de-prueba",
    phone_number_id="111111111111111",
)


def _error_de_meta(codigo: int) -> httpx.Response:
    cuerpo = {"error": {"message": f"(#{codigo}) error de prueba", "type": "OAuthException", "code": codigo, "fbtrace_id": "TRAZA_DE_PRUEBA"}}
    return httpx.Response(400, json=cuerpo)


def test_131047_es_definitivo_y_lleva_el_motivo_fuera_de_ventana():
    peticiones: list[httpx.Request] = []

    def transporte(peticion: httpx.Request) -> httpx.Response:
        peticiones.append(peticion)
        return _error_de_meta(131047)

    cliente = MetaClient(CONFIG, transport=httpx.MockTransport(transporte))
    with pytest.raises(SendError) as error:
        MetaTextSender(cliente).send_text(OutboundText(chat_id="51999000001", body="hola"))
    assert error.value.retryable is False
    assert error.value.motivo == "fuera_de_ventana"
    assert "131047" in str(error.value)
    assert len(peticiones) == 1


def test_otros_errores_definitivos_no_llevan_motivo():
    cliente = MetaClient(CONFIG, transport=httpx.MockTransport(lambda _: _error_de_meta(100)))
    with pytest.raises(SendError) as error:
        MetaTextSender(cliente).send_text(OutboundText(chat_id="51999000001", body="hola"))
    assert error.value.retryable is False
    assert error.value.motivo == ""


@pytest.mark.parametrize(
    "codigo, motivo_del_caso",
    [(131047, "fuera_de_ventana"), (100, "envio_fallido")],
)
def test_el_caso_de_asesor_registra_el_motivo_y_no_reintenta(ajustes_archivo, entorno_meta, codigo, motivo_del_caso):
    peticiones: list[httpx.Request] = []

    def transporte(peticion: httpx.Request) -> httpx.Response:
        peticiones.append(peticion)
        return _error_de_meta(codigo)

    cliente = MetaClient(CONFIG, transport=httpx.MockTransport(transporte))
    bot = build_bot(
        ajustes_archivo(mode="live"),
        text_sender=MetaTextSender(cliente),
        file_sender=RemitenteSimulado(None),  # un saludo es solo texto: el remitente de archivos no se usa
        uploader=SubidorSimulado(),
    )
    bot.reloj.fijar(EN_HORARIO_UTC)

    async def escenario():
        await bot.start()
        try:
            await recibir(bot, "v1", "hola")
        finally:
            await bot.stop()

    try:
        correr(escenario)
        assert [caso["reason"] for caso in bot.store.handoff_rows()] == [motivo_del_caso]
        fila = bot.store.outbox_rows()[0]
        assert fila["status"] == "failed"
        assert str(codigo) in fila["last_error"]
        assert len(peticiones) == 1, "un error definitivo no se reintenta"
        assert all(p.url.path.endswith("/messages") for p in peticiones)
    finally:
        bot.close()
