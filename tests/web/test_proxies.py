"""Proxies confiables para X-Forwarded-For (RG-1, SUPUESTOS #71).

Sin declarar nada, el panel solo cree el X-Forwarded-For de un proxy en loopback. Un proxy en otra máquina
se declara con CHATBOT_PROXIES_CONFIABLES. La topología se prueba con el ProxyHeadersMiddleware de uvicorn,
que recibe el mismo texto que el arranque le pasa, y con ASGITransport: no se abre ningún socket.
"""

import asyncio
import ipaddress
import re

import httpx
import pytest
from uvicorn.middleware.proxy_headers import ProxyHeadersMiddleware

from chatbot.web.__main__ import proxies_confiables
from chatbot.web.app import create_app

from .ayudas import CONFIG, TOKEN_PANEL

MALO = "token-equivocado"
BUENO = TOKEN_PANEL
PUERTO = 50000  # ASGITransport lo copia en scope["client"]; el puerto no influye en la prueba


# --- parseo de CHATBOT_PROXIES_CONFIABLES ------------------------------------------------------


@pytest.mark.parametrize("valor", [None, "", "   "])
def test_sin_valor_vale_el_loopback_de_siempre(valor):
    assert proxies_confiables(valor) == ["127.0.0.1", "::1"]


def test_lista_personalizada_se_separa_y_se_limpia():
    assert proxies_confiables(" 192.0.2.2 , 198.51.100.7 ") == ["192.0.2.2", "198.51.100.7"]


def test_acepta_ipv6_y_la_guarda_en_forma_canonica():
    assert proxies_confiables("0:0:0:0:0:0:0:1,2001:DB8::10") == ["::1", "2001:db8::10"]


@pytest.mark.parametrize(
    ("valor", "fragmento"),
    [
        ("*", "no acepta '*'"),
        ("192.0.2.0/24", "no acepta redes"),
        ("2001:db8::/32", "no acepta redes"),
        ("proxy.ejemplo.pe", "no acepta nombres de host"),
        ("localhost", "no acepta nombres de host"),
        ("192.0.2.2,,10.0.0.1", "entrada vacía"),
        ("192.0.2.2,", "entrada vacía"),
        ("192.0.2.2 10.0.0.1", "no es una IP válida"),
        ("10.0.0", "no es una IP válida"),
        ("192.0.2.300", "no es una IP válida"),
    ],
)
def test_rechaza_comodin_redes_nombres_de_host_y_texto_invalido(valor, fragmento):
    with pytest.raises(ValueError, match=re.escape(fragmento)) as aviso:
        proxies_confiables(valor)
    assert str(aviso.value).startswith("CHATBOT_PROXIES_CONFIABLES")


# --- qué IP ve el panel detrás de un proxy -----------------------------------------------------


def _panel_tras_proxy(bot, valor: str | None) -> ProxyHeadersMiddleware:
    """El panel detrás del middleware de uvicorn, con la lista que el arranque le pasaría."""
    lista = ",".join(proxies_confiables(valor))
    todas = (ipaddress.ip_network("0.0.0.0/0"), ipaddress.ip_network("::/0"))  # aquí se prueba el límite, no la red
    app = create_app(bot, CONFIG, panel_token=TOKEN_PANEL, redes_panel=todas)
    return ProxyHeadersMiddleware(app, trusted_hosts=lista)


async def _peticiones(app, ip_conexion: str, pedidos: list[tuple[str, str]]) -> list[int]:
    """Una petición a /panel/casos por cada (token, IP del X-Forwarded-For). Devuelve los códigos de estado."""
    transporte = httpx.ASGITransport(app=app, client=(ip_conexion, PUERTO))
    codigos = []
    async with httpx.AsyncClient(transport=transporte, base_url="http://testserver") as http:
        for token, ip_cliente in pedidos:
            cabeceras = {"Authorization": f"Bearer {token}", "X-Forwarded-For": ip_cliente}
            codigos.append((await http.get("/panel/casos", headers=cabeceras)).status_code)
    return codigos


@pytest.mark.parametrize("ip_proxy", ["127.0.0.1", "::1"])
def test_proxy_de_loopback_da_a_cada_cliente_su_propio_contador(bot_grabador, ip_proxy):
    """Con la lista por defecto, un proxy en la misma máquina reenvía la IP real de cada cliente."""
    pedidos = [(MALO, "10.0.0.1")] * 11 + [(BUENO, "10.0.0.99")]
    codigos = asyncio.run(_peticiones(_panel_tras_proxy(bot_grabador, None), ip_proxy, pedidos))
    assert codigos == [401] * 10 + [429, 200]


def test_proxy_en_otra_maquina_sin_declarar_comparte_un_contador(bot_grabador):
    """RG-1: sin declarar el proxy, su X-Forwarded-For se ignora y todos los asesores cuentan como la IP del proxy."""
    pedidos = [(MALO, "10.0.0.1")] * 10 + [(BUENO, "10.0.0.99")]
    codigos = asyncio.run(_peticiones(_panel_tras_proxy(bot_grabador, None), "192.0.2.2", pedidos))
    assert codigos == [401] * 10 + [429]


@pytest.mark.parametrize("ip_proxy", ["192.0.2.2", "2001:db8::10"])
def test_proxy_declarado_en_la_lista_reenvia_la_ip_de_cada_cliente(bot_grabador, ip_proxy):
    """Con CHATBOT_PROXIES_CONFIABLES=<IP del proxy>, el proxy de otra máquina deja de contar como una sola IP."""
    pedidos = [(MALO, "10.0.0.1")] * 11 + [(BUENO, "10.0.0.99")]
    codigos = asyncio.run(_peticiones(_panel_tras_proxy(bot_grabador, ip_proxy), ip_proxy, pedidos))
    assert codigos == [401] * 10 + [429, 200]


def test_la_lista_no_confia_en_otros_proxies(bot_grabador):
    """Declarar un proxy no vuelve confiable a ninguna otra IP: su X-Forwarded-For sigue ignorándose."""
    pedidos = [(MALO, "10.0.0.1")] * 10 + [(BUENO, "10.0.0.99")]
    codigos = asyncio.run(_peticiones(_panel_tras_proxy(bot_grabador, "192.0.2.2"), "198.51.100.9", pedidos))
    assert codigos == [401] * 10 + [429]
