"""H-08: el campo "to" de cada envío lleva "+" delante del número (formato internacional).

Sin el "+", Meta antepone el código de país del número del negocio. La documentación de send-messages
(https://developers.facebook.com/documentation/business-messaging/whatsapp/messages/send-messages) lo advierte
y da el ejemplo "(631) 555-1234" -> "+916315551234" ("Potentially wrong number").
"""

from __future__ import annotations

import json

import httpx

from chatbot.contracts import OutboundText
from chatbot.meta import client as client_mod
from chatbot.meta.client import MetaClient, MetaTextSender, destino_de, media_payload, text_payload
from chatbot.meta.config import MetaConfig

CONFIG = MetaConfig(
    app_secret="secreto-de-prueba",
    verify_token="verificar-de-prueba",
    access_token="acceso-de-prueba",
    phone_number_id="111111111111111",
)
URL_DOCUMENTACION = "https://developers.facebook.com/documentation/business-messaging/whatsapp/messages/send-messages"


def test_destino_de_pone_mas_a_un_numero_sin_signo():
    assert destino_de("51999000001") == "+51999000001"
    assert destino_de("+51999000001") == "+51999000001"  # ya trae el signo: no se duplica
    assert destino_de("  51999000001 ") == "+51999000001"


def test_texto_y_media_llevan_el_mas_en_to():
    assert text_payload("51999000001", "Hola")["to"] == "+51999000001"
    assert media_payload("51999000001", "document", "900000000000001", "Brochure")["to"] == "+51999000001"


def test_el_cliente_envia_el_mas_en_la_peticion_real():
    peticiones: list[httpx.Request] = []

    def manejador(request: httpx.Request) -> httpx.Response:
        peticiones.append(request)
        return httpx.Response(200, json={"messages": [{"id": "wamid.ENVIO_F2"}]})

    cliente = MetaClient(CONFIG, transport=httpx.MockTransport(manejador))
    assert MetaTextSender(cliente).send_text(OutboundText(chat_id="51999000001", body="Hola")) == "wamid.ENVIO_F2"
    assert json.loads(peticiones[0].content)["to"] == "+51999000001"


def test_el_modulo_cita_la_documentacion_canonica():
    assert URL_DOCUMENTACION in client_mod.__doc__
    assert "guides/send-messages" not in client_mod.__doc__  # la URL antigua redirige a la canónica
