"""Servidor en producción (fase 3b) con el bot real: firma obligatoria, arranque cerrado por defecto y salud.

Sin red: el bot usa remitentes simulados y las credenciales son de prueba.
"""

from __future__ import annotations

import os

import pytest
import uvicorn
from fastapi.testclient import TestClient

from chatbot.bot import RemitenteSimulado, SubidorSimulado, build_bot
from chatbot.web import __main__ as arranque
from chatbot.web.app import create_app
from fakes import EN_HORARIO_UTC, make_settings

from .ayudas import CONFIG, LOCAL, TOKEN_PANEL, TOKEN_VERIFICACION, cabeceras_firmadas, cargar_bytes

CREDENCIALES = {
    "CHATBOT_META_APP_SECRET": "secreto-de-prueba",
    "CHATBOT_META_VERIFY_TOKEN": TOKEN_VERIFICACION,
    "CHATBOT_META_ACCESS_TOKEN": "acceso-de-prueba",
    "CHATBOT_META_PHONE_NUMBER_ID": "111111111111111",
}


@pytest.fixture(autouse=True)
def entorno_limpio(monkeypatch):
    """Ninguna variable CHATBOT_* del equipo afecta a estas pruebas."""
    for nombre in [n for n in os.environ if n.startswith("CHATBOT_")]:
        monkeypatch.delenv(nombre, raising=False)
    return monkeypatch


@pytest.fixture(scope="module")
def modelos(tmp_path_factory):
    return tmp_path_factory.mktemp("modelos-web")


@pytest.fixture
def uvicorn_capturado(monkeypatch):
    """Sustituye uvicorn.run: guarda la aplicación que el arranque construyó y no abre ningún puerto."""
    apps: list = []
    monkeypatch.setattr(uvicorn, "run", lambda app, **kwargs: apps.append(app))
    return apps


def _apuntar_a_carpeta(entorno, tmp_path, modelos) -> None:
    entorno.setenv("CHATBOT_DB_PATH", str(tmp_path / "runs" / "chatbot.db"))
    entorno.setenv("CHATBOT_MODELS_DIR", str(modelos))


@pytest.fixture
def bot_real(tmp_path, modelos):
    """Bot real con base en archivo y modo shadow. Sus remitentes registran y no salen a ningún lado."""
    envio = RemitenteSimulado(None)
    cfg = make_settings(db_path=str(tmp_path / "runs" / "chatbot.db"), models_dir=str(modelos), mode="shadow")
    bot = build_bot(cfg, text_sender=envio, file_sender=envio, uploader=SubidorSimulado())
    bot.reloj.fijar(EN_HORARIO_UTC)
    yield bot, envio
    bot.close()


def test_webhook_sin_firma_o_con_firma_mala_no_procesa_nada(bot_real):
    bot, envio = bot_real
    cuerpo = cargar_bytes("webhook_texto_anuncio.json")
    with TestClient(create_app(bot, CONFIG)) as http:
        sin_firma = http.post("/webhook", content=cuerpo, headers={"Content-Type": "application/json"})
        firma_mala = http.post("/webhook", content=cuerpo, headers=cabeceras_firmadas(cuerpo, secreto="otro-secreto"))
        assert sin_firma.status_code == 403
        assert firma_mala.status_code == 403
        assert bot.store.messages_rows() == [], "con firma inválida no se guarda ningún mensaje"
        assert bot.store.outbox_rows() == []

        firma_buena = http.post("/webhook", content=cuerpo, headers=cabeceras_firmadas(cuerpo))
        assert firma_buena.status_code == 200
    assert [m["external_id"] for m in bot.store.messages_rows()] == ["wamid.EJEMPLO_TEXTO_ANUNCIO_1"]
    assert envio.textos == [] and envio.archivos == [], "en shadow el mensaje se decide, pero nada sale"


def test_arranque_sin_credenciales_responde_salud_panel_y_verificacion(tmp_path, modelos, uvicorn_capturado, entorno_limpio):
    _apuntar_a_carpeta(entorno_limpio, tmp_path, modelos)
    entorno_limpio.setenv("CHATBOT_META_VERIFY_TOKEN", TOKEN_VERIFICACION)
    assert arranque.main([]) == 0
    app = uvicorn_capturado[0]
    with TestClient(app, client=LOCAL) as http:
        salud = http.get("/salud")
        assert salud.status_code == 200
        # Cambio H-10: sin token, /salud solo confirma que responde. El modo simulado lo cubre test_main.py.
        assert salud.json() == {"estado": "ok"}
        assert http.get("/panel/").status_code == 403, "sin CHATBOT_PANEL_TOKEN el panel responde 403"
        reto = http.get(
            "/webhook",
            params={"hub.mode": "subscribe", "hub.verify_token": TOKEN_VERIFICACION, "hub.challenge": "424242"},
        )
        assert reto.status_code == 200
        assert reto.text == "424242"


@pytest.mark.parametrize("entorno", [{}, {"CHATBOT_META_APP_SECRET": "secreto-de-prueba"}])
def test_live_con_credenciales_incompletas_no_arranca(tmp_path, modelos, uvicorn_capturado, entorno_limpio, entorno):
    _apuntar_a_carpeta(entorno_limpio, tmp_path, modelos)
    entorno_limpio.setenv("CHATBOT_MODE", "live")
    for nombre, valor in entorno.items():
        entorno_limpio.setenv(nombre, valor)
    assert arranque.main([]) == 2, "sin las credenciales completas el servidor no arranca"
    assert uvicorn_capturado == [], "no se levanta ningún servidor"
    assert not (tmp_path / "runs" / "chatbot.db").exists()


def test_live_con_credenciales_completas_arranca_y_exige_firma(tmp_path, modelos, uvicorn_capturado, entorno_limpio):
    _apuntar_a_carpeta(entorno_limpio, tmp_path, modelos)
    entorno_limpio.setenv("CHATBOT_MODE", "live")
    entorno_limpio.setenv("CHATBOT_META_MATERIALES_DIR", str(tmp_path / "materiales"))
    for nombre, valor in CREDENCIALES.items():
        entorno_limpio.setenv(nombre, valor)
    entorno_limpio.setenv("CHATBOT_PANEL_TOKEN", TOKEN_PANEL)
    assert arranque.main([]) == 0
    with TestClient(uvicorn_capturado[0], client=LOCAL) as http:
        # Cambio H-10: sin token, /salud no revela el modo. Con el token del panel, el modo real.
        assert http.get("/salud").json() == {"estado": "ok"}
        autorizado = http.get("/salud", headers={"Authorization": f"Bearer {TOKEN_PANEL}"})
        assert autorizado.json()["meta"] == "real"
        # Sin firma no se procesa nada. No se manda ningún mensaje válido: no debe salir nada a Meta en pruebas.
        sin_firma = http.post("/webhook", content=cargar_bytes("webhook_texto_anuncio.json"), headers={"Content-Type": "application/json"})
        assert sin_firma.status_code == 403
