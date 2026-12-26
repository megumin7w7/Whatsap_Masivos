"""Cliente de la Cloud API: JSON exacto de cada envío, subida multipart y clasificación de errores.

Todo corre con httpx.MockTransport: ninguna prueba sale a la red.
"""

import json
from pathlib import Path

import httpx
import pytest

from chatbot.contracts import OutboundFile, OutboundText, SendError
from chatbot.meta.client import (
    MetaClient,
    MetaFileSender,
    MetaTextSender,
    media_payload,
    text_payload,
)
from chatbot.meta.config import MetaConfig

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures" / "meta"
RAIZ = "https://graph.facebook.com/v26.0/111111111111111"
CONFIG = MetaConfig(
    app_secret="secreto-de-prueba",
    verify_token="verificar-de-prueba",
    access_token="acceso-de-prueba",
    phone_number_id="111111111111111",
)


def cargar(nombre: str) -> dict:
    return json.loads((FIXTURES / nombre).read_text(encoding="utf-8"))


class ServidorFalso:
    """Graph falso: devuelve la siguiente respuesta de la lista (o 200 por defecto) y guarda cada petición."""

    def __init__(self, respuestas: list | None = None) -> None:
        self.respuestas = list(respuestas or [])
        self.peticiones: list[httpx.Request] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.peticiones.append(request)
        if not self.respuestas:
            return httpx.Response(200, json=cargar("respuesta_envio_texto.json"))
        siguiente = self.respuestas.pop(0)
        if isinstance(siguiente, Exception):
            raise siguiente
        return siguiente


def cliente_con(respuestas: list | None = None) -> tuple[MetaClient, ServidorFalso]:
    servidor = ServidorFalso(respuestas)
    return MetaClient(CONFIG, transport=httpx.MockTransport(servidor)), servidor


def test_envio_de_texto_json_exacto_url_y_cabecera():
    cliente, servidor = cliente_con()
    id_saliente = MetaTextSender(cliente).send_text(OutboundText(chat_id="51999000001", body="Hola"))
    assert id_saliente == "wamid.EJEMPLO_ENVIO_1"
    peticion = servidor.peticiones[0]
    assert peticion.method == "POST"
    assert str(peticion.url) == f"{RAIZ}/messages"
    assert peticion.headers["Authorization"] == "Bearer acceso-de-prueba"
    assert json.loads(peticion.content) == {
        "messaging_product": "whatsapp",
        "recipient_type": "individual",
        "to": "+51999000001",  # H-08: con "+" para que Meta no le anteponga el código de país del negocio
        "type": "text",
        "text": {"body": "Hola"},
    }


def test_documento_con_pie_y_sin_pie():
    cliente, servidor = cliente_con()
    sender = MetaFileSender(cliente, kind_of=lambda clave: "document")
    sender.send_file(OutboundFile(chat_id="51999000001", asset_key="brochure-excel", caption="Brochure"), "900000000000001")
    sender.send_file(OutboundFile(chat_id="51999000001", asset_key="brochure-excel"), "900000000000001")
    con_pie, sin_pie = (json.loads(p.content) for p in servidor.peticiones)
    assert con_pie == {
        "messaging_product": "whatsapp",
        "recipient_type": "individual",
        "to": "+51999000001",
        "type": "document",
        "document": {"id": "900000000000001", "caption": "Brochure"},
    }
    assert sin_pie["document"] == {"id": "900000000000001"}


def test_video_usa_el_tipo_video():
    cliente, servidor = cliente_con()
    MetaFileSender(cliente, kind_of=lambda clave: "video").send_file(
        OutboundFile(chat_id="51999000001", asset_key="video-excel", caption="Video"), "900000000000002"
    )
    cuerpo = json.loads(servidor.peticiones[0].content)
    assert cuerpo["type"] == "video"
    assert cuerpo["video"] == {"id": "900000000000002", "caption": "Video"}
    assert "document" not in cuerpo


def test_tipo_de_archivo_no_soportado_es_definitivo_y_no_llama_a_meta():
    cliente, servidor = cliente_con()
    with pytest.raises(SendError) as error:
        MetaFileSender(cliente, kind_of=lambda clave: "image").send_file(
            OutboundFile(chat_id="51999000001", asset_key="foto"), "900000000000003"
        )
    assert error.value.retryable is False
    assert servidor.peticiones == []


def test_subida_multipart_con_tipo_mime_y_messaging_product(tmp_path: Path):
    archivo = tmp_path / "brochure-excel.pdf"
    archivo.write_bytes(b"%PDF-1.4 contenido de ejemplo")
    cliente, servidor = cliente_con([httpx.Response(200, json=cargar("respuesta_subida_media.json"))])
    media_id = cliente.upload(archivo, "application/pdf")
    assert media_id == "900000000000001"
    peticion = servidor.peticiones[0]
    assert str(peticion.url) == f"{RAIZ}/media"
    assert peticion.headers["content-type"].startswith("multipart/form-data")
    cuerpo = peticion.content
    assert b'name="messaging_product"' in cuerpo and b"whatsapp" in cuerpo
    assert b'name="file"; filename="brochure-excel.pdf"' in cuerpo
    assert b"Content-Type: application/pdf" in cuerpo
    assert b"%PDF-1.4 contenido de ejemplo" in cuerpo


def test_subida_sin_id_es_reintentable(tmp_path: Path):
    archivo = tmp_path / "a.pdf"
    archivo.write_bytes(b"x")
    cliente, _ = cliente_con([httpx.Response(200, json={"otra_cosa": True})])
    with pytest.raises(SendError) as error:
        cliente.upload(archivo, "application/pdf")
    assert error.value.retryable is True


def test_archivo_que_no_se_puede_leer_es_definitivo(tmp_path: Path):
    cliente, servidor = cliente_con()
    with pytest.raises(SendError) as error:
        cliente.upload(tmp_path / "no-existe.pdf", "application/pdf")
    assert error.value.retryable is False
    assert servidor.peticiones == []


@pytest.mark.parametrize(
    ("respuesta", "reintentable"),
    [
        (httpx.Response(429, json=cargar("respuesta_error_limite.json")), True),  # HTTP 429
        (httpx.Response(500, json={"error": {"code": 1}}), True),  # 5xx
        (httpx.Response(503, text="no disponible"), True),  # 5xx sin JSON
        (httpx.Response(200, text="<html>cuerpo no JSON</html>"), True),  # 200 sin JSON
        (httpx.Response(200, json={"messages": []}), True),  # 200 sin id de mensaje
        (httpx.Response(400, json=cargar("respuesta_error_parametro.json")), False),  # código 100
        (httpx.Response(401, json={"error": {"code": 190, "message": "Token inválido"}}), False),
        (httpx.Response(400, json=cargar("respuesta_error_limite.json")), True),  # límite de tasa (130429)
        (httpx.Response(400, json={"error": {"code": 80007, "message": "Límite de la cuenta"}}), True),
        (httpx.Response(400, json={"error": {"code": 131056, "message": "Pares de números"}}), True),
        (httpx.Response(400, text="sin cuerpo"), False),  # 4xx sin detalle
    ],
)
def test_clasificacion_de_errores_de_envio(respuesta, reintentable):
    cliente, _ = cliente_con([respuesta])
    with pytest.raises(SendError) as error:
        MetaTextSender(cliente).send_text(OutboundText(chat_id="51999000001", body="Hola"))
    assert error.value.retryable is reintentable


def test_error_definitivo_incluye_el_codigo_de_meta():
    cliente, _ = cliente_con([httpx.Response(400, json=cargar("respuesta_error_parametro.json"))])
    with pytest.raises(SendError) as error:
        MetaTextSender(cliente).send_text(OutboundText(chat_id="51999000001", body="Hola"))
    assert "100" in str(error.value)
    assert "Invalid parameter" in str(error.value)


@pytest.mark.parametrize(
    "excepcion",
    [
        httpx.ReadTimeout("se agotó el tiempo"),
        httpx.ConnectTimeout("no conecta"),
        httpx.ConnectError("sin red"),
    ],
)
def test_tiempos_agotados_y_errores_de_red_son_reintentables(excepcion):
    cliente, _ = cliente_con([excepcion])
    with pytest.raises(SendError) as error:
        MetaTextSender(cliente).send_text(OutboundText(chat_id="51999000001", body="Hola"))
    assert error.value.retryable is True


def test_el_token_no_aparece_en_los_mensajes_de_error():
    cliente, _ = cliente_con([httpx.Response(401, json={"error": {"code": 190, "message": "Token inválido"}})])
    with pytest.raises(SendError) as error:
        MetaTextSender(cliente).send_text(OutboundText(chat_id="51999000001", body="Hola"))
    assert "acceso-de-prueba" not in str(error.value)


def test_cliente_sin_credenciales_no_se_crea():
    with pytest.raises(RuntimeError, match="CHATBOT_META_ACCESS_TOKEN"):
        MetaClient(MetaConfig())


def test_payloads_de_ayuda_coinciden_con_la_documentacion():
    assert text_payload("51999000001", "Hola")["text"] == {"body": "Hola"}
    assert media_payload("51999000001", "document", "900", "") == {
        "messaging_product": "whatsapp",
        "recipient_type": "individual",
        "to": "+51999000001",
        "type": "document",
        "document": {"id": "900"},
    }
