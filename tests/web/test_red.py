"""El panel solo se abre desde la red del centro; el webhook sigue abierto para Meta."""

import asyncio

import httpx
import pytest
from fastapi.testclient import TestClient
from uvicorn.middleware.proxy_headers import ProxyHeadersMiddleware

from chatbot.web.app import create_app
from chatbot.web.red import REDES_POR_DEFECTO, redes_del_panel

from .ayudas import CONFIG, LOCAL, TOKEN_PANEL, TOKEN_VERIFICACION

BEARER = {"Authorization": f"Bearer {TOKEN_PANEL}"}
RUTAS = ("/panel/", "/panel/casos", "/panel/pausados", "/panel/cursos")


def pedir(bot, ip, ruta="/panel/casos", host="192.168.1.10:8000", cabeceras=None, redes=REDES_POR_DEFECTO):
    """Petición tal como llega en producción: con el middleware de proxies de uvicorn delante."""
    app = ProxyHeadersMiddleware(
        create_app(bot, CONFIG, panel_token=TOKEN_PANEL, redes_panel=redes), trusted_hosts="127.0.0.1,::1"
    )

    async def ir():
        transporte = httpx.ASGITransport(app=app, client=(ip, 50000))
        async with httpx.AsyncClient(transport=transporte, base_url=f"http://{host}") as http:
            return await http.get(ruta, headers={**BEARER, **(cabeceras or {})})

    return asyncio.run(ir())


@pytest.mark.parametrize("ip", ["127.0.0.1", "::1", "192.168.1.25", "10.0.0.8", "172.16.4.4", "::ffff:192.168.1.25"])
def test_desde_la_red_del_centro_abre(bot_grabador, ip):
    assert pedir(bot_grabador, ip).status_code == 200


@pytest.mark.parametrize("ip", ["8.8.8.8", "172.32.0.1", "192.0.2.2", "100.64.0.1", "2001:db8::1", "::ffff:8.8.8.8", "raro"])
@pytest.mark.parametrize("ruta", RUTAS)
def test_desde_internet_no_abre_ni_con_el_token(bot_grabador, ip, ruta):
    respuesta = pedir(bot_grabador, ip, ruta=ruta)
    assert respuesta.status_code == 403
    assert respuesta.json()["detail"] == "El panel solo se abre desde la red del centro."


@pytest.mark.parametrize(
    "cabeceras",
    [
        {"X-Forwarded-For": "8.8.8.8"},
        {"X-Forwarded-For": "192.168.1.25, 8.8.8.8"},
        {"X-Forwarded-For": "8.8.8.8, 192.168.1.25"},
        {"CF-Connecting-IP": "8.8.8.8"},
        {"X-Real-IP": "8.8.8.8"},
        {"Forwarded": "for=8.8.8.8;proto=https"},
        {"Forwarded": 'for="[2001:db8::1]:443"'},
        {"Forwarded": "proto=https"},
        {"X-Forwarded-For": "desconocida"},
    ],
)
def test_un_tunel_en_la_misma_pc_no_abre_el_panel(bot_grabador, cabeceras):
    """El túnel conecta desde 127.0.0.1, pero declara la IP pública del visitante."""
    assert pedir(bot_grabador, "127.0.0.1", cabeceras=cabeceras).status_code == 403


@pytest.mark.parametrize("host", ["bot.ejemplo.pe", "8.8.8.8", "192.168.1.10.ejemplo.pe", "algo.trycloudflare.com"])
def test_un_dominio_publico_no_abre_aunque_el_proxy_no_declare_ip(bot_grabador, host):
    assert pedir(bot_grabador, "127.0.0.1", host=host).status_code == 403


@pytest.mark.parametrize("host", ["localhost:8000", "pc-centro", "pc-centro.local:8000", "127.0.0.1", "[::1]:8000"])
def test_nombres_locales_abren(bot_grabador, host):
    assert pedir(bot_grabador, "127.0.0.1", host=host).status_code == 200


def test_un_proxy_dentro_de_la_red_puede_reenviar(bot_grabador):
    assert pedir(bot_grabador, "127.0.0.1", cabeceras={"X-Forwarded-For": "192.168.1.25"}).status_code == 200


def test_salud_desde_internet_no_sirve_para_probar_tokens(bot_grabador):
    fuera = pedir(bot_grabador, "127.0.0.1", ruta="/salud", cabeceras={"X-Forwarded-For": "8.8.8.8"})
    assert fuera.json() == {"estado": "ok"}
    assert "meta" in pedir(bot_grabador, "127.0.0.1", ruta="/salud").json()


def test_el_webhook_sigue_abierto_a_internet(bot_grabador):
    http = TestClient(create_app(bot_grabador, CONFIG), client=("8.8.8.8", 1), base_url="https://bot.ejemplo.pe")
    parametros = {"hub.mode": "subscribe", "hub.verify_token": TOKEN_VERIFICACION, "hub.challenge": "12345"}
    assert http.get("/webhook", params=parametros).text == "12345"


def test_por_defecto_create_app_ya_restringe(bot_grabador):
    app = create_app(bot_grabador, CONFIG, panel_token=TOKEN_PANEL)
    assert TestClient(app, client=("8.8.8.8", 1)).get("/panel/").status_code == 403
    assert TestClient(app, client=LOCAL).get("/panel/").status_code == 200


def test_chatbot_panel_redes_restringe_mas(bot_grabador):
    redes = redes_del_panel({"CHATBOT_PANEL_REDES": "192.168.1.0/24"})
    assert pedir(bot_grabador, "192.168.1.25", redes=redes).status_code == 200
    assert pedir(bot_grabador, "192.168.2.25", redes=redes).status_code == 403
    assert pedir(bot_grabador, "127.0.0.1", host="localhost", redes=redes).status_code == 200


@pytest.mark.parametrize("valor", ["0.0.0.0/0", "8.8.8.0/24", "::/0", "192.168.0.0/8", "*", "192.168.1.0/24,", "casa"])
def test_chatbot_panel_redes_no_acepta_redes_publicas_ni_texto_invalido(valor):
    with pytest.raises(ValueError, match="CHATBOT_PANEL_REDES"):
        redes_del_panel({"CHATBOT_PANEL_REDES": valor})
