"""Arranque: python -m chatbot.web. Sin credenciales corre en modo simulado y lo deja escrito en el log."""

import logging
import os
import sys
import types

import pytest
import uvicorn
from fastapi.testclient import TestClient
from fakes import make_catalog

from chatbot.meta.client import MetaFileSender, MetaTextSender
from chatbot.meta.media import MediaRegistry
from chatbot.meta.simulado import SimulatedFileSender, SimulatedTextSender, SimulatedUploader
from chatbot.store import Store
from chatbot.web import __main__ as arranque

from .ayudas import LOCAL, BotDePrueba

CREDENCIALES = {
    "CHATBOT_META_APP_SECRET": "secreto-de-prueba",
    "CHATBOT_META_VERIFY_TOKEN": "verificar-de-prueba",
    "CHATBOT_META_ACCESS_TOKEN": "acceso-de-prueba",
    "CHATBOT_META_PHONE_NUMBER_ID": "111111111111111",
}


@pytest.fixture
def entorno_limpio(monkeypatch):
    for nombre in [n for n in os.environ if n.startswith("CHATBOT_")]:
        monkeypatch.delenv(nombre, raising=False)
    return monkeypatch


@pytest.fixture
def bot_falso(monkeypatch):
    """Sustituye chatbot.bot.build_bot por una función que guarda sus argumentos."""
    capturado: dict = {}

    def build_bot(settings=None, *, text_sender=None, file_sender=None, uploader=None):
        bot = BotDePrueba(Store(":memory:"), make_catalog())
        capturado.update(
            settings=settings, text_sender=text_sender, file_sender=file_sender, uploader=uploader, bot=bot
        )
        return bot

    modulo = types.ModuleType("chatbot.bot")
    modulo.build_bot = build_bot
    monkeypatch.setitem(sys.modules, "chatbot.bot", modulo)
    return capturado


@pytest.fixture
def uvicorn_falso(monkeypatch):
    llamadas: list[tuple] = []
    monkeypatch.setattr(uvicorn, "run", lambda app, **kwargs: llamadas.append((app, kwargs)))
    return llamadas


def test_sin_credenciales_arranca_en_modo_simulado(entorno_limpio, bot_falso, uvicorn_falso, caplog):
    entorno_limpio.setenv("CHATBOT_PANEL_TOKEN", "token-de-prueba")
    with caplog.at_level(logging.INFO):
        assert arranque.main([]) == 0
    assert isinstance(bot_falso["text_sender"], SimulatedTextSender)
    assert isinstance(bot_falso["file_sender"], SimulatedFileSender)
    assert isinstance(bot_falso["uploader"], SimulatedUploader)
    assert "SIMULADO" in caplog.text
    app, kwargs = uvicorn_falso[0]
    assert kwargs["host"] == "127.0.0.1" and kwargs["port"] == 8000
    cliente = TestClient(app, client=LOCAL)
    # Cambio H-10: sin token, /salud ya no revela el modo. Con el token del panel sigue mostrándolo.
    assert cliente.get("/salud").json() == {"estado": "ok"}
    assert cliente.get("/salud", headers={"Authorization": "Bearer token-de-prueba"}).json()["meta"] == "simulado"


def test_con_credenciales_usa_los_emisores_de_meta(entorno_limpio, bot_falso, uvicorn_falso, tmp_path, caplog):
    for nombre, valor in CREDENCIALES.items():
        entorno_limpio.setenv(nombre, valor)
    entorno_limpio.setenv("CHATBOT_META_MATERIALES_DIR", str(tmp_path))
    entorno_limpio.setenv("CHATBOT_MODE", "live")
    with caplog.at_level(logging.INFO):
        assert arranque.main([]) == 0
    assert isinstance(bot_falso["text_sender"], MetaTextSender)
    assert isinstance(bot_falso["file_sender"], MetaFileSender)
    assert "SIMULADO" not in caplog.text
    assert "modo real" in caplog.text
    # El registro de archivos quedó conectado al mismo store del bot.
    registro = bot_falso["uploader"].registro
    assert isinstance(registro, MediaRegistry)
    assert registro._store is bot_falso["bot"].store  # noqa: SLF001


def test_panel_abierto_con_token_y_cerrado_sin_el(entorno_limpio, bot_falso, uvicorn_falso):
    entorno_limpio.setenv("CHATBOT_PANEL_TOKEN", "token-de-prueba")
    arranque.main([])
    app = uvicorn_falso[0][0]
    assert TestClient(app, client=LOCAL).get("/panel/").status_code == 200


def test_panel_cerrado_sin_token_y_aviso(entorno_limpio, bot_falso, uvicorn_falso, caplog):
    with caplog.at_level(logging.WARNING):
        arranque.main([])
    app = uvicorn_falso[0][0]
    assert TestClient(app, client=LOCAL).get("/panel/").status_code == 403
    assert "panel de asesores cerrado" in caplog.text


def test_modo_shadow_avisa_que_no_envia(entorno_limpio, bot_falso, uvicorn_falso, caplog):
    with caplog.at_level(logging.WARNING):
        arranque.main([])
    assert "no envía mensajes" in caplog.text


def test_host_y_puerto_se_leen_del_entorno(entorno_limpio, bot_falso, uvicorn_falso):
    entorno_limpio.setenv("CHATBOT_WEB_HOST", "0.0.0.0")
    entorno_limpio.setenv("CHATBOT_WEB_PORT", "8080")
    arranque.main([])
    assert uvicorn_falso[0][1]["host"] == "0.0.0.0"
    assert uvicorn_falso[0][1]["port"] == 8080


def test_proxies_confiables_llegan_a_uvicorn(entorno_limpio, bot_falso, uvicorn_falso):
    entorno_limpio.setenv("CHATBOT_PANEL_TOKEN", "token-de-prueba")
    entorno_limpio.setenv("CHATBOT_PROXIES_CONFIABLES", "192.0.2.2, 2001:db8::10")
    assert arranque.main([]) == 0
    kwargs = uvicorn_falso[0][1]
    assert kwargs["proxy_headers"] is True
    assert kwargs["forwarded_allow_ips"] == "192.0.2.2,2001:db8::10"
    assert kwargs["access_log"] is False


def test_sin_la_variable_uvicorn_confia_solo_en_el_loopback(entorno_limpio, bot_falso, uvicorn_falso):
    arranque.main([])
    assert uvicorn_falso[0][1]["forwarded_allow_ips"] == "127.0.0.1,::1"


def test_proxies_invalidos_impiden_arrancar(entorno_limpio, bot_falso, uvicorn_falso, caplog):
    entorno_limpio.setenv("CHATBOT_PROXIES_CONFIABLES", "*")
    with caplog.at_level(logging.ERROR):
        assert arranque.main([]) == 2
    assert uvicorn_falso == [], "no se levanta ningún servidor"
    assert bot_falso == {}, "el bot ni siquiera se construye"
    assert "CHATBOT_PROXIES_CONFIABLES" in caplog.text


def test_una_red_publica_para_el_panel_impide_arrancar(entorno_limpio, bot_falso, uvicorn_falso, caplog):
    entorno_limpio.setenv("CHATBOT_PANEL_REDES", "0.0.0.0/0")
    with caplog.at_level(logging.ERROR):
        assert arranque.main([]) == 2
    assert uvicorn_falso == []
    assert "CHATBOT_PANEL_REDES" in caplog.text


def test_el_panel_edita_el_catalogo_y_la_carpeta_que_usa_el_bot(entorno_limpio, bot_falso, uvicorn_falso, tmp_path):
    catalogo = tmp_path / "otro.json"
    catalogo.write_text('{"cursos": []}', encoding="utf-8")
    entorno_limpio.setenv("CHATBOT_CATALOG_PATH", str(catalogo))
    entorno_limpio.setenv("CHATBOT_PANEL_TOKEN", "token-de-prueba")
    assert arranque.main([]) == 0
    http = TestClient(uvicorn_falso[0][0], client=LOCAL, headers={"Authorization": "Bearer token-de-prueba"})
    assert http.get("/panel/cursos").json() == {"cursos": []}
    assert http.post("/panel/cursos", json={"id": "x", "nombre": "X"}).status_code == 201
    assert '"id": "x"' in catalogo.read_text(encoding="utf-8")
