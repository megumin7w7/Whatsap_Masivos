"""F1 · H-05, H-10 y H-17 (panel de asesores y /salud).

- H-05: el asesor ve los mensajes del cliente desde que tomó el chat (GET /panel/pausados y
  GET /panel/chats/{id}/mensajes). Antes: no había vista de mensajes entrantes (probe S3).
- H-10: 10 intentos fallidos desde una IP dan 429 durante un minuto, también con el token correcto.
  /salud sin token responde solo {"estado": "ok"}. Antes: 500 intentos, todos 401, y /salud con modo y pendientes
  (probe C10).
- H-17: un texto del asesor con cifras pide confirmación (422 con codigo cifras_sin_confirmar) y solo se encola
  confirmado. Antes: "El precio es S/ 999." se encolaba sin aviso (probe S2 y S4 de la auditoría).
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient

from chatbot.contracts import ChatState
from chatbot.store import Store
from chatbot.web.app import create_app
from chatbot.web.panel import LimitadorIntentos, trae_cifras
from fakes import make_catalog, msg
from web.ayudas import CONFIG, LOCAL, TOKEN_PANEL, BotDePrueba

CHAT = "51999000001"
AHORA = datetime(2026, 12, 22, 15, 30, tzinfo=timezone.utc)  # martes 10:30 de Lima
AUTORIZADO = {"Authorization": f"Bearer {TOKEN_PANEL}"}
EQUIVOCADO = {"Authorization": "Bearer token-equivocado"}


def _cliente(store: Store, *, reloj=None, token: str = TOKEN_PANEL) -> TestClient:
    bot = BotDePrueba(store, make_catalog())
    return TestClient(create_app(bot, CONFIG, panel_token=token, clock=reloj or (lambda: AHORA)), client=LOCAL)


def _tomado(store: Store) -> None:
    store.save_state(ChatState(chat_id=CHAT, bot_paused=True, pausado_desde=AHORA, last_inbound_at=AHORA))


# --- H-05: mensajes del cliente durante la pausa -------------------------------------------------


def test_el_panel_muestra_los_mensajes_del_cliente_desde_que_se_tomo_el_chat():
    store = Store(":memory:")
    cliente = _cliente(store)
    assert cliente.post(f"/panel/chats/{CHAT}/tomar", headers=AUTORIZADO).status_code == 200
    store.record_inbound(msg("antes", "mensaje antes de tomar", chat=CHAT, at=AHORA - timedelta(minutes=10)))
    store.record_inbound(msg("durante", "cuanto cuesta?", chat=CHAT, at=AHORA + timedelta(minutes=5)))

    pausados = cliente.get("/panel/pausados", headers=AUTORIZADO).json()["chats"]
    assert pausados == [{"chat_id": CHAT, "pausado_desde": AHORA.isoformat(), "mensajes_desde_pausa": 1}]

    detalle = cliente.get(f"/panel/chats/{CHAT}/mensajes", headers=AUTORIZADO).json()
    assert detalle["tomado"] is True
    assert [(m["id"], m["tipo"], m["texto"]) for m in detalle["mensajes"]] == [("durante", "text", "cuanto cuesta?")]
    store.close()


def test_un_chat_no_tomado_no_muestra_mensajes_en_el_panel():
    store = Store(":memory:")
    store.record_inbound(msg("libre", "hola", chat=CHAT, at=AHORA))
    cliente = _cliente(store)
    detalle = cliente.get(f"/panel/chats/{CHAT}/mensajes", headers=AUTORIZADO).json()
    assert detalle == {"chat_id": CHAT, "tomado": False, "mensajes": []}
    assert cliente.get("/panel/pausados", headers=AUTORIZADO).json() == {"chats": []}
    store.close()


# --- H-10: fuerza bruta y /salud -----------------------------------------------------------------


def test_diez_intentos_fallidos_bloquean_la_ip_con_429_tambien_con_el_token_correcto():
    cliente = _cliente(Store(":memory:"))
    for _ in range(10):
        assert cliente.get("/panel/casos", headers=EQUIVOCADO).status_code == 401
    bloqueado = cliente.get("/panel/casos", headers=EQUIVOCADO)
    assert bloqueado.status_code == 429
    assert int(bloqueado.headers["Retry-After"]) >= 1
    assert cliente.get("/panel/casos", headers=AUTORIZADO).status_code == 429


def test_un_acceso_correcto_borra_los_fallos_previos():
    cliente = _cliente(Store(":memory:"))
    for _ in range(9):
        cliente.get("/panel/casos", headers=EQUIVOCADO)
    assert cliente.get("/panel/casos", headers=AUTORIZADO).status_code == 200
    for _ in range(9):
        cliente.get("/panel/casos", headers=EQUIVOCADO)
    assert cliente.get("/panel/casos", headers=AUTORIZADO).status_code == 200, "9 fallos tras un acceso correcto aún no bloquean"


def test_salud_con_token_equivocado_tambien_cuenta_como_intento_fallido():
    cliente = _cliente(Store(":memory:"))
    for _ in range(10):
        assert cliente.get("/salud", headers=EQUIVOCADO).json() == {"estado": "ok"}
    assert cliente.get("/panel/casos", headers=AUTORIZADO).status_code == 429


def test_salud_sin_token_solo_confirma_que_responde():
    cliente = _cliente(Store(":memory:"))
    assert cliente.get("/salud").json() == {"estado": "ok"}
    completo = cliente.get("/salud", headers=AUTORIZADO).json()
    assert set(completo) == {"estado", "meta", "salidas_pendientes"}


def test_el_limitador_libera_la_ip_cuando_vence_la_ventana():
    instante = {"t": 1000.0}
    limitador = LimitadorIntentos(maximo=3, ventana=60.0, reloj=lambda: instante["t"])
    for _ in range(3):
        limitador.registrar_fallo("10.0.0.1")
    assert limitador.espera_segundos("10.0.0.1") == pytest.approx(60.0)
    instante["t"] += 30
    assert limitador.espera_segundos("10.0.0.1") == pytest.approx(30.0)
    instante["t"] += 31
    assert limitador.espera_segundos("10.0.0.1") == 0.0
    assert limitador.espera_segundos("10.0.0.2") == 0.0, "las IP son independientes"


def test_panel_sin_token_configurado_queda_cerrado():
    cliente = _cliente(Store(":memory:"), token="")
    assert cliente.get("/panel/casos", headers=AUTORIZADO).status_code == 403


# --- H-17: texto del asesor con cifras -----------------------------------------------------------


def test_texto_con_cifras_pide_confirmacion_y_no_se_encola_sin_ella():
    store = Store(":memory:")
    _tomado(store)
    cliente = _cliente(store)
    respuesta = cliente.post(
        f"/panel/chats/{CHAT}/mensaje", json={"texto": "El precio es S/ 999."}, headers=AUTORIZADO
    )
    assert respuesta.status_code == 422
    assert respuesta.json()["detail"]["codigo"] == "cifras_sin_confirmar"
    assert store.outbox_rows() == []
    store.close()


def test_texto_con_cifras_confirmado_se_encola():
    store = Store(":memory:")
    _tomado(store)
    cliente = _cliente(store)
    respuesta = cliente.post(
        f"/panel/chats/{CHAT}/mensaje",
        json={"texto": "El precio es S/ 999.", "confirmar_cifras": True},
        headers=AUTORIZADO,
    )
    assert respuesta.status_code == 200
    (fila,) = store.outbox_rows()
    assert fila["kind"] == "text" and '"body": "El precio es S/ 999."' in fila["payload_json"]
    store.close()


def test_texto_sin_cifras_se_encola_sin_confirmacion():
    store = Store(":memory:")
    _tomado(store)
    cliente = _cliente(store)
    respuesta = cliente.post(
        f"/panel/chats/{CHAT}/mensaje", json={"texto": "Un asesor te escribe en breve."}, headers=AUTORIZADO
    )
    assert respuesta.status_code == 200
    assert len(store.outbox_rows()) == 1
    store.close()


@pytest.mark.parametrize(
    "texto, tiene_cifras",
    [
        ("S/ 999", True),
        ("novecientos soles", True),
        ("son cinco días", True),
        ("Hola, con gusto te ayudo", False),
        ("uno de nuestros asesores", False),
    ],
)
def test_trae_cifras_detecta_digitos_y_palabras_de_numero(texto, tiene_cifras):
    assert trae_cifras(texto) is tiene_cifras
