"""F1 · H-01, H-11 y H-12 (webhook y arranque del servidor).

- H-01: un cliente que Meta identifica solo por nombre de usuario (sin `from` ni `wa_id`, con `from_user_id`)
  se guarda con su caso para el asesor, y Meta recibe 200. Antes: 200 y 0 filas (probe S4a).
- H-11: sin App Secret el webhook responde 503 y no registra nada. Antes: 200 y 1 fila (probe C9b).
  Solo CHATBOT_PERMITIR_WEBHOOK_SIN_FIRMA=1 (pruebas locales) lo acepta, con aviso al arrancar.
- H-12: el servidor arranca con el log de acceso de uvicorn apagado, porque su query string lleva
  hub.verify_token. Antes: sin access_log=False (probe C13b).
"""

from __future__ import annotations

import json
import logging
import os
from datetime import datetime, timezone

import pytest
import uvicorn
from fastapi.testclient import TestClient

from chatbot.meta.parse import MOTIVO_SIN_IDENTIFICADOR, MOTIVO_SIN_TELEFONO, parse_webhook
from chatbot.pipeline import Pipeline
from chatbot.store import Store
from chatbot.web import __main__ as arranque
from chatbot.web.app import ENV_PERMITIR_SIN_FIRMA, create_app, permitir_sin_firma_desde_entorno
from fakes import FakeUploader, ScriptedFile, ScriptedText, make_catalog, make_settings
from web.ayudas import CONFIG, CONFIG_SIMULADO, BotDePrueba, cabeceras_firmadas, cargar_bytes, cargar_json

BSUID = "US.13491208655302741918"
AHORA = datetime(2026, 12, 22, 15, 30, tzinfo=timezone.utc)  # martes 10:30 de Lima, dentro de horario


def _webhook(external_id: str = "wamid.F1_WEBHOOK_1", *, sin_identificador: bool = False) -> bytes:
    """Webhook de un usuario con nombre de usuario y sin teléfono visible: sin `from` ni `wa_id`, con
    `from_user_id` y `contacts.user_id` (componentes de webhooks de Meta)."""
    cuerpo = cargar_json("webhook_texto_anuncio.json")
    valor = cuerpo["entry"][0]["changes"][0]["value"]
    valor["contacts"] = [{"profile": {"name": "Cliente de ejemplo"}, "user_id": BSUID}]
    mensaje = valor["messages"][0]
    mensaje["id"] = external_id
    del mensaje["from"]
    if not sin_identificador:
        mensaje["from_user_id"] = BSUID
    return json.dumps(cuerpo).encode("utf-8")


def _bot(store: Store) -> BotDePrueba:
    """Bot con el pipeline real en modo off: solo registra y abre casos. No envía nada ni arranca colas."""
    pipeline = Pipeline(
        store, make_catalog(), make_settings(mode="off"), lambda: AHORA, ScriptedText(), ScriptedFile(), FakeUploader()
    )
    return BotDePrueba(store, make_catalog(), pipeline)


# --- H-01: cliente sin teléfono ------------------------------------------------------------------


def test_parser_marca_el_cliente_sin_telefono_y_conserva_su_bsuid():
    resultado = parse_webhook(json.loads(_webhook()), phone_number_id="111111111111111")
    assert [m.chat_id for m in resultado.messages] == [BSUID]
    assert [m.motivo_caso for m in resultado.messages] == [MOTIVO_SIN_TELEFONO]
    assert (resultado.sin_telefono, resultado.sin_identificador, resultado.skipped) == (1, 0, 0)
    normal = parse_webhook(cargar_json("webhook_texto_anuncio.json"), phone_number_id="111111111111111")
    assert normal.messages[0].motivo_caso is None
    assert normal.sin_telefono == 0


def test_cliente_sin_telefono_se_guarda_con_su_caso_y_meta_recibe_200():
    store = Store(":memory:")
    cliente = TestClient(create_app(_bot(store), CONFIG))
    cuerpo = _webhook()
    respuesta = cliente.post("/webhook", content=cuerpo, headers=cabeceras_firmadas(cuerpo))
    assert respuesta.status_code == 200
    (fila,) = store.messages_rows()
    assert (fila["external_id"], fila["chat_id"]) == ("wamid.F1_WEBHOOK_1", BSUID)
    assert (fila["estado"], fila["outcome"]) == ("procesado", "handoff")
    assert [(c["chat_id"], c["reason"]) for c in store.open_handoffs()] == [(BSUID, MOTIVO_SIN_TELEFONO)]
    assert store.outbox_rows() == [], "el bot no le responde: no hay texto en la cola"
    assert store.unprocessed_inbound() == []
    store.close()


def test_reintento_de_meta_no_duplica_el_mensaje_ni_el_caso():
    store = Store(":memory:")
    cliente = TestClient(create_app(_bot(store), CONFIG))
    cuerpo = _webhook()
    cabeceras = cabeceras_firmadas(cuerpo)
    assert cliente.post("/webhook", content=cuerpo, headers=cabeceras).status_code == 200
    assert cliente.post("/webhook", content=cuerpo, headers=cabeceras).status_code == 200
    assert len(store.messages_rows()) == 1
    assert len(store.open_handoffs()) == 1
    store.close()


def test_mensaje_sin_telefono_ni_bsuid_se_guarda_y_se_cuenta_en_el_log(caplog):
    store = Store(":memory:")
    cliente = TestClient(create_app(_bot(store), CONFIG))
    cuerpo = _webhook(sin_identificador=True)
    with caplog.at_level(logging.INFO, logger="chatbot.web.app"):
        respuesta = cliente.post("/webhook", content=cuerpo, headers=cabeceras_firmadas(cuerpo))
    assert respuesta.status_code == 200
    (fila,) = store.messages_rows()
    assert fila["chat_id"].startswith("sin-identificador-")
    assert len(fila["chat_id"]) == len("sin-identificador-") + 16
    assert [(c["chat_id"], c["reason"]) for c in store.open_handoffs()] == [
        (fila["chat_id"], MOTIVO_SIN_IDENTIFICADOR)
    ]
    assert "1 sin identificador" in caplog.text
    store.close()


# --- H-11: webhook sin App Secret ----------------------------------------------------------------


def test_sin_app_secret_el_webhook_responde_503_y_no_registra_nada():
    store = Store(":memory:")
    cliente = TestClient(create_app(_bot(store), CONFIG_SIMULADO, permitir_sin_firma=False))
    cuerpo = cargar_bytes("webhook_texto_anuncio.json")
    assert cliente.post("/webhook", content=cuerpo).status_code == 503
    assert cliente.post("/webhook", content=b"{no es json").status_code == 503, "sin secreto no se procesa nada"
    assert store.messages_rows() == []
    store.close()


def test_con_app_secret_el_permiso_no_desactiva_la_verificacion_de_firma(monkeypatch):
    monkeypatch.setenv(ENV_PERMITIR_SIN_FIRMA, "1")
    store = Store(":memory:")
    cliente = TestClient(create_app(_bot(store), CONFIG))
    cuerpo = cargar_bytes("webhook_texto_anuncio.json")
    assert cliente.post("/webhook", content=cuerpo).status_code == 403
    assert store.messages_rows() == []
    store.close()


def test_permiso_por_entorno_acepta_sin_firma_con_aviso_al_arrancar(monkeypatch, caplog):
    monkeypatch.setenv(ENV_PERMITIR_SIN_FIRMA, "1")
    store = Store(":memory:")
    with caplog.at_level(logging.WARNING, logger="chatbot.web.app"):
        cliente = TestClient(create_app(_bot(store), CONFIG_SIMULADO))
    assert "SIN firma" in caplog.text
    assert "CHATBOT_META_APP_SECRET" in caplog.text
    cuerpo = cargar_bytes("webhook_texto_anuncio.json")
    assert cliente.post("/webhook", content=cuerpo).status_code == 200
    assert len(store.messages_rows()) == 1
    store.close()


@pytest.mark.parametrize("valor, permitido", [("1", True), ("true", True), ("si", True), ("0", False), ("no", False), ("", False)])
def test_solo_valores_afirmativos_activan_el_permiso(valor, permitido):
    assert permitir_sin_firma_desde_entorno({ENV_PERMITIR_SIN_FIRMA: valor}) is permitido


def test_sin_app_secret_el_aviso_de_arranque_dice_que_responde_503(caplog):
    with caplog.at_level(logging.WARNING, logger="chatbot.web.app"):
        create_app(_bot(Store(":memory:")), CONFIG_SIMULADO, permitir_sin_firma=False)
    assert "responde 503" in caplog.text


# --- H-12: registros y log de acceso -------------------------------------------------------------


def test_uvicorn_arranca_con_el_log_de_acceso_apagado(tmp_path, monkeypatch):
    for nombre in [n for n in os.environ if n.startswith("CHATBOT_")]:
        monkeypatch.delenv(nombre, raising=False)
    modelos = tmp_path / "modelos"
    modelos.mkdir()
    monkeypatch.setenv("CHATBOT_DB_PATH", str(tmp_path / "runs" / "chatbot.db"))
    monkeypatch.setenv("CHATBOT_MODELS_DIR", str(modelos))
    capturado: dict = {}
    monkeypatch.setattr(uvicorn, "run", lambda app, **kwargs: capturado.update(kwargs))
    assert arranque.main([]) == 0
    assert capturado["access_log"] is False, "el acceso registraría la query string con hub.verify_token"


def test_los_registros_de_la_app_no_llevan_el_token_de_verificacion(caplog):
    """Solo se miran los registros de chatbot.*. El cliente de pruebas (httpx) imprime la URL completa en su
    propio registro; eso no ocurre en producción, donde uvicorn no registra el acceso (ver el test de arriba)."""
    store = Store(":memory:")
    cliente = TestClient(create_app(_bot(store), CONFIG))
    token_equivocado = "token-que-no-debe-salir-en-el-log"
    with caplog.at_level(logging.DEBUG):
        respuesta = cliente.get(
            "/webhook",
            params={"hub.mode": "subscribe", "hub.verify_token": token_equivocado, "hub.challenge": "1"},
        )
    assert respuesta.status_code == 403
    registros_de_la_app = [r.getMessage() for r in caplog.records if r.name.startswith("chatbot")]
    assert registros_de_la_app, "la app sí registra el rechazo"
    assert not any(token_equivocado in texto for texto in registros_de_la_app)
    store.close()
