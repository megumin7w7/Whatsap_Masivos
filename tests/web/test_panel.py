"""Panel de asesores: acceso con token, casos, tomar y devolver, texto manual y ventana de 24 horas."""

from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient

from chatbot.contracts import ChatState
from chatbot.meta.config import MetaConfig
from chatbot.web.app import create_app

from .ayudas import CONFIG, LOCAL, TOKEN_PANEL, BotDePrueba

AHORA = datetime(2026, 12, 21, 15, 0, tzinfo=timezone.utc)
CHAT = "51999000005"
BEARER = {"Authorization": f"Bearer {TOKEN_PANEL}"}


def cliente(bot: BotDePrueba, token: str = TOKEN_PANEL, config: MetaConfig = CONFIG) -> TestClient:
    return TestClient(create_app(bot, config, panel_token=token, clock=lambda: AHORA), client=LOCAL)


def crear_caso(bot: BotDePrueba, ultimo_cliente: datetime | None = AHORA, chat: str = CHAT) -> None:
    bot.store.save_state(ChatState(chat_id=chat, course_id="excel-basico", last_inbound_at=ultimo_cliente))
    bot.store.open_handoff(chat, "pidio_asesor", "Cliente pidió hablar con un asesor. Pregunta por el precio.", AHORA)


# --- acceso ------------------------------------------------------------------------------


def test_sin_token_configurado_el_panel_queda_cerrado(bot_grabador):
    http = cliente(bot_grabador, token="")
    assert http.get("/panel/").status_code == 403
    assert http.get("/panel/casos", headers=BEARER).status_code == 403
    assert http.post("/panel/chats/51999000005/tomar", headers=BEARER).status_code == 403


@pytest.mark.parametrize(
    "cabecera",
    [{}, {"Authorization": "Basic abc"}, {"Authorization": "Bearer token-equivocado"}, {"Authorization": TOKEN_PANEL}],
)
def test_sin_token_de_portador_correcto_responde_401(bot_grabador, cabecera):
    http = cliente(bot_grabador)
    respuesta = http.get("/panel/casos", headers=cabecera)
    assert respuesta.status_code == 401
    assert respuesta.headers["www-authenticate"] == "Bearer"


def test_pagina_del_panel_no_carga_recursos_externos(bot_grabador):
    respuesta = cliente(bot_grabador).get("/panel/")
    assert respuesta.status_code == 200
    assert respuesta.headers["content-type"].startswith("text/html")
    cuerpo = respuesta.text
    assert "http://" not in cuerpo and "https://" not in cuerpo
    assert "<script src" not in cuerpo and "<link" not in cuerpo
    # Los datos del cliente se escriben como texto, nunca como HTML.
    assert "textContent" in cuerpo
    assert "innerHTML" not in cuerpo


# --- casos -------------------------------------------------------------------------------


def test_lista_los_casos_abiertos_con_su_resumen(bot_grabador):
    crear_caso(bot_grabador)
    respuesta = cliente(bot_grabador).get("/panel/casos", headers=BEARER)
    assert respuesta.status_code == 200
    casos = respuesta.json()["casos"]
    assert len(casos) == 1
    assert casos[0]["chat_id"] == CHAT
    assert casos[0]["motivo"] == "pidio_asesor"
    assert casos[0]["resumen"] == "Cliente pidió hablar con un asesor. Pregunta por el precio."
    assert casos[0]["curso"] == "excel-basico"
    assert casos[0]["tomado"] is False


def test_tomar_pausa_el_bot_y_se_refleja_en_la_lista(bot_grabador):
    crear_caso(bot_grabador)
    http = cliente(bot_grabador)
    respuesta = http.post(f"/panel/chats/{CHAT}/tomar", headers=BEARER)
    assert respuesta.status_code == 200
    assert respuesta.json() == {"chat_id": CHAT, "bot_pausado": True}
    assert bot_grabador.store.load_state(CHAT).bot_paused is True
    assert http.get("/panel/casos", headers=BEARER).json()["casos"][0]["tomado"] is True


def test_devolver_cierra_el_caso_y_el_bot_vuelve_a_responder(bot_grabador):
    crear_caso(bot_grabador)
    http = cliente(bot_grabador)
    http.post(f"/panel/chats/{CHAT}/tomar", headers=BEARER)
    respuesta = http.post(f"/panel/chats/{CHAT}/devolver", headers=BEARER)
    assert respuesta.status_code == 200
    assert respuesta.json() == {"chat_id": CHAT, "bot_pausado": False, "casos_cerrados": 1}
    estado = bot_grabador.store.load_state(CHAT)
    assert (estado.bot_paused, estado.handoff_open) == (False, False)
    assert bot_grabador.store.open_handoffs() == []
    assert bot_grabador.store.handoff_rows()[0]["status"] == "closed"
    assert http.get("/panel/casos", headers=BEARER).json() == {"casos": []}


def test_chat_con_id_invalido_responde_422(bot_grabador):
    respuesta = cliente(bot_grabador).post("/panel/chats/abc/tomar", headers=BEARER)
    assert respuesta.status_code == 422


# --- texto manual del asesor -------------------------------------------------------------


def test_escribir_exige_que_el_chat_este_tomado(bot_grabador):
    crear_caso(bot_grabador)
    respuesta = cliente(bot_grabador).post(
        f"/panel/chats/{CHAT}/mensaje", json={"texto": "Hola"}, headers=BEARER
    )
    assert respuesta.status_code == 409
    assert "Tome el chat" in respuesta.json()["detail"]
    assert bot_grabador.store.outbox_rows() == []


def test_texto_del_asesor_entra_a_la_cola_de_salida(bot_grabador):
    crear_caso(bot_grabador)
    http = cliente(bot_grabador)
    http.post(f"/panel/chats/{CHAT}/tomar", headers=BEARER)
    respuesta = http.post(
        f"/panel/chats/{CHAT}/mensaje", json={"texto": "Hola, le escribe el asesor."}, headers=BEARER
    )
    assert respuesta.status_code == 200
    assert respuesta.json() == {"chat_id": CHAT, "estado": "encolado"}
    filas = bot_grabador.store.outbox_rows()
    assert len(filas) == 1
    assert filas[0]["kind"] == "text"
    assert filas[0]["chat_id"] == CHAT
    assert filas[0]["status"] == "pending"
    assert '"body": "Hola, le escribe el asesor."' in filas[0]["payload_json"]


def test_fuera_de_24_horas_no_se_encola(bot_grabador):
    crear_caso(bot_grabador, ultimo_cliente=AHORA - timedelta(hours=25))
    http = cliente(bot_grabador)
    http.post(f"/panel/chats/{CHAT}/tomar", headers=BEARER)
    respuesta = http.post(f"/panel/chats/{CHAT}/mensaje", json={"texto": "Hola"}, headers=BEARER)
    assert respuesta.status_code == 409
    assert "24 horas" in respuesta.json()["detail"]
    assert bot_grabador.store.outbox_rows() == []


def test_sin_mensajes_del_cliente_no_se_encola(bot_grabador):
    crear_caso(bot_grabador, ultimo_cliente=None)
    http = cliente(bot_grabador)
    http.post(f"/panel/chats/{CHAT}/tomar", headers=BEARER)
    assert http.post(f"/panel/chats/{CHAT}/mensaje", json={"texto": "Hola"}, headers=BEARER).status_code == 409


def test_dentro_de_24_horas_si_se_encola(bot_grabador):
    crear_caso(bot_grabador, ultimo_cliente=AHORA - timedelta(hours=23, minutes=59))
    http = cliente(bot_grabador)
    http.post(f"/panel/chats/{CHAT}/tomar", headers=BEARER)
    assert http.post(f"/panel/chats/{CHAT}/mensaje", json={"texto": "Hola"}, headers=BEARER).status_code == 200


@pytest.mark.parametrize("texto", ["", "   ", "x" * 1001])
def test_texto_vacio_o_demasiado_largo_responde_422(bot_grabador, texto):
    crear_caso(bot_grabador)
    http = cliente(bot_grabador)
    http.post(f"/panel/chats/{CHAT}/tomar", headers=BEARER)
    respuesta = http.post(f"/panel/chats/{CHAT}/mensaje", json={"texto": texto}, headers=BEARER)
    assert respuesta.status_code == 422
    assert bot_grabador.store.outbox_rows() == []
