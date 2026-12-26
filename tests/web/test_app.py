"""Webhook de Meta y salud: verificación, firma, parseo, respuestas 200/403/413/500."""

import logging

import pytest
from fastapi.testclient import TestClient

from chatbot.meta.config import MetaConfig
from chatbot.web import app as app_mod
from chatbot.web.app import create_app

from .ayudas import (
    LOCAL,
    CONFIG,
    CONFIG_SIMULADO,
    PHONE_NUMBER_ID,
    SECRETO,
    TOKEN_PANEL,
    TOKEN_VERIFICACION,
    BotDePrueba,
    cabeceras_firmadas,
    cargar_bytes,
)


def cliente_de(bot, config=CONFIG, **kwargs) -> TestClient:
    return TestClient(create_app(bot, config, **kwargs), client=LOCAL)


# --- verificación inicial (GET /webhook) -------------------------------------------------


def test_verificacion_devuelve_el_challenge_como_texto_plano(bot_grabador):
    respuesta = cliente_de(bot_grabador).get(
        "/webhook",
        params={"hub.mode": "subscribe", "hub.verify_token": TOKEN_VERIFICACION, "hub.challenge": "1158201444"},
    )
    assert respuesta.status_code == 200
    assert respuesta.text == "1158201444"
    assert respuesta.headers["content-type"].startswith("text/plain")


@pytest.mark.parametrize(
    "parametros",
    [
        {"hub.mode": "subscribe", "hub.verify_token": "token-equivocado", "hub.challenge": "1"},
        {"hub.mode": "unsubscribe", "hub.verify_token": TOKEN_VERIFICACION, "hub.challenge": "1"},
        {"hub.mode": "subscribe", "hub.verify_token": TOKEN_VERIFICACION},  # sin challenge
        {"hub.verify_token": TOKEN_VERIFICACION, "hub.challenge": "1"},  # sin modo
    ],
)
def test_verificacion_incorrecta_responde_403(bot_grabador, parametros):
    assert cliente_de(bot_grabador).get("/webhook", params=parametros).status_code == 403


def test_verificacion_sin_token_configurado_nunca_pasa(bot_grabador):
    sin_token = MetaConfig(app_secret=SECRETO, verify_token="", access_token="a", phone_number_id="1")
    respuesta = cliente_de(bot_grabador, sin_token).get(
        "/webhook", params={"hub.mode": "subscribe", "hub.verify_token": "", "hub.challenge": "1"}
    )
    assert respuesta.status_code == 403


# --- mensajes (POST /webhook) ------------------------------------------------------------


def test_post_firmado_registra_el_mensaje_y_responde_200(bot_grabador):
    cuerpo = cargar_bytes("webhook_texto_anuncio.json")
    respuesta = cliente_de(bot_grabador).post("/webhook", content=cuerpo, headers=cabeceras_firmadas(cuerpo))
    assert respuesta.status_code == 200
    assert [m.external_id for m in bot_grabador.recibidos] == ["wamid.EJEMPLO_TEXTO_ANUNCIO_1"]
    assert bot_grabador.recibidos[0].referral.headline == "Curso de Excel básico"


def test_multimedia_y_tipos_desconocidos_llegan_al_bot(bot_grabador):
    for nombre, esperados in [("webhook_multimedia.json", 4), ("webhook_tipos_mixtos.json", 3)]:
        cuerpo = cargar_bytes(nombre)
        bot_grabador.recibidos.clear()
        respuesta = cliente_de(bot_grabador).post("/webhook", content=cuerpo, headers=cabeceras_firmadas(cuerpo))
        assert respuesta.status_code == 200
        assert len(bot_grabador.recibidos) == esperados


def test_eventos_de_estado_no_llegan_al_bot(bot_grabador):
    cuerpo = cargar_bytes("webhook_estados.json")
    respuesta = cliente_de(bot_grabador).post("/webhook", content=cuerpo, headers=cabeceras_firmadas(cuerpo))
    assert respuesta.status_code == 200
    assert bot_grabador.recibidos == []


def test_firma_alterada_responde_403_y_no_registra_nada(bot_grabador):
    cuerpo = cargar_bytes("webhook_texto_anuncio.json")
    cabeceras = cabeceras_firmadas(cuerpo)
    alterado = cuerpo.replace(b"quiero info", b"quiero comprar")
    respuesta = cliente_de(bot_grabador).post("/webhook", content=alterado, headers=cabeceras)
    assert respuesta.status_code == 403
    assert bot_grabador.recibidos == []


def test_firma_con_otro_secreto_responde_403(bot_grabador):
    cuerpo = cargar_bytes("webhook_texto_anuncio.json")
    respuesta = cliente_de(bot_grabador).post(
        "/webhook", content=cuerpo, headers=cabeceras_firmadas(cuerpo, secreto="otro-secreto")
    )
    assert respuesta.status_code == 403
    assert bot_grabador.recibidos == []


def test_sin_firma_responde_403_si_hay_secreto(bot_grabador):
    cuerpo = cargar_bytes("webhook_texto_anuncio.json")
    respuesta = cliente_de(bot_grabador).post("/webhook", content=cuerpo, headers={"Content-Type": "application/json"})
    assert respuesta.status_code == 403
    assert bot_grabador.recibidos == []


def test_sin_app_secret_no_verifica_la_firma_y_avisa(bot_grabador, caplog):
    """Cambio H-11: sin App Secret el webhook responde 503 salvo con permitir_sin_firma (pruebas locales).
    Antes esta prueba no pasaba el permiso y esperaba 200. Sin permiso: tests/auditoria/f1_h11_h12_webhook_logs.py."""
    sin_secreto = MetaConfig(verify_token=TOKEN_VERIFICACION, access_token="a", phone_number_id=PHONE_NUMBER_ID)
    cuerpo = cargar_bytes("webhook_texto_anuncio.json")
    with caplog.at_level(logging.WARNING, logger="chatbot.web.app"):
        respuesta = cliente_de(bot_grabador, sin_secreto, permitir_sin_firma=True).post("/webhook", content=cuerpo)
    assert respuesta.status_code == 200
    assert len(bot_grabador.recibidos) == 1
    assert "APP_SECRET" in caplog.text


def test_json_invalido_con_firma_valida_responde_200_sin_registrar(bot_grabador, caplog):
    cuerpo = b'{"object": "whatsapp_business_account", "entry": ['
    with caplog.at_level(logging.ERROR, logger="chatbot.web.app"):
        respuesta = cliente_de(bot_grabador).post("/webhook", content=cuerpo, headers=cabeceras_firmadas(cuerpo))
    assert respuesta.status_code == 200
    assert bot_grabador.recibidos == []
    assert "JSON inválido" in caplog.text


def test_otro_objeto_responde_200_sin_registrar(bot_grabador):
    cuerpo = cargar_bytes("webhook_otro_objeto.json")
    respuesta = cliente_de(bot_grabador).post("/webhook", content=cuerpo, headers=cabeceras_firmadas(cuerpo))
    assert respuesta.status_code == 200
    assert bot_grabador.recibidos == []


def test_mensaje_de_otro_numero_se_ignora(bot_grabador):
    cuerpo = cargar_bytes("webhook_otro_numero.json")
    respuesta = cliente_de(bot_grabador).post("/webhook", content=cuerpo, headers=cabeceras_firmadas(cuerpo))
    assert respuesta.status_code == 200
    assert bot_grabador.recibidos == []


def test_error_al_registrar_responde_500_para_que_meta_reintente(bot_grabador):
    bot_grabador.fallar = True
    cuerpo = cargar_bytes("webhook_texto_anuncio.json")
    respuesta = cliente_de(bot_grabador).post("/webhook", content=cuerpo, headers=cabeceras_firmadas(cuerpo))
    assert respuesta.status_code == 500


def test_cuerpo_demasiado_grande_responde_413(bot_grabador, monkeypatch):
    monkeypatch.setattr(app_mod, "TAMANO_MAXIMO_CUERPO", 10)
    cuerpo = cargar_bytes("webhook_texto_anuncio.json")
    respuesta = cliente_de(bot_grabador, CONFIG_SIMULADO).post("/webhook", content=cuerpo)
    assert respuesta.status_code == 413
    assert bot_grabador.recibidos == []


# --- ciclo de vida y salud -----------------------------------------------------------------


def test_el_arranque_inicia_el_bot_y_el_cierre_lo_detiene(bot_grabador):
    with cliente_de(bot_grabador):
        assert bot_grabador.iniciado is True
    assert bot_grabador.iniciado is False


def test_salud_muestra_estado_modo_y_salidas_pendientes(bot_grabador):
    """Cambio H-10: antes /salud daba modo y pendientes sin autenticar. Ahora, solo con el token del panel."""
    autorizado = {"Authorization": f"Bearer {TOKEN_PANEL}"}
    respuesta = cliente_de(bot_grabador, CONFIG_SIMULADO, panel_token=TOKEN_PANEL).get("/salud", headers=autorizado)
    assert respuesta.status_code == 200
    assert respuesta.json() == {"estado": "ok", "meta": "simulado", "salidas_pendientes": 0}
    real = cliente_de(bot_grabador, CONFIG, panel_token=TOKEN_PANEL)
    assert real.get("/salud", headers=autorizado).json()["meta"] == "real"
    assert real.get("/salud").json() == {"estado": "ok"}, "sin token, /salud no revela el modo"


def test_bot_de_prueba_tiene_la_forma_acordada(bot_grabador):
    assert isinstance(bot_grabador, BotDePrueba)
    assert hasattr(bot_grabador, "store") and hasattr(bot_grabador, "catalog")
