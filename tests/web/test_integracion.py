"""Flujo completo: webhook firmado -> parseo -> bot -> cola de salida -> Graph falso (MockTransport).

El reloj del bot es falso y la prueba lo mueve al esperar, así un reintento vence sin dormir de verdad.
"""

import copy
import json
import time
from collections.abc import Callable
from pathlib import Path

import httpx
from fastapi.testclient import TestClient
from fakes import VirtualClock, make_catalog, make_settings

from chatbot.meta.client import MetaClient, MetaFileSender, MetaTextSender, media_payload, text_payload
from chatbot.meta.media import MediaRegistry
from chatbot.pipeline import Pipeline
from chatbot.store import Store
from chatbot.web.app import create_app

from .ayudas import CONFIG, BotDePrueba, cabeceras_firmadas, cargar_bytes, cargar_json

DESTINO = "51999000001"
CATALOGO = {
    "cursos": [
        {
            "id": "excel-basico",
            "nombre": "Excel básico",
            "alias": ["excel basico", "curso de excel"],
            "ficha": {
                "precio": "S/ 350",
                "inicio": "15 de enero de 2027",
                "horario": "lunes a viernes de 19:00 a 21:00",
                "modalidad": "presencial",
                "duracion": "8 semanas",
                "certificado": "certificado del centro",
                "requisitos": "ninguno",
            },
            "promociones": [],
            "archivos": {"brochure": "brochure-excel"},
            "aprobado": True,
        }
    ]
}


class GraphFalso:
    """Servidor falso de Graph: responde /media y /messages, guarda cada petición y puede devolver 429."""

    def __init__(self, reloj: VirtualClock, limites: int = 0) -> None:
        self.reloj = reloj
        self.limites = limites
        self.peticiones: list[httpx.Request] = []
        self.subidas = 0
        self.envios = 0

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.peticiones.append(request)
        if request.url.path.endswith("/media"):
            self.subidas += 1
            return httpx.Response(200, json={"id": f"900000000{self.subidas:06d}"})
        if self.limites > 0:
            self.limites -= 1
            self.reloj.advance(2)
            return httpx.Response(429, json=cargar_json("respuesta_error_limite.json"))
        self.envios += 1
        return httpx.Response(
            200,
            json={
                "messaging_product": "whatsapp",
                "contacts": [{"input": DESTINO, "wa_id": DESTINO}],
                "messages": [{"id": f"wamid.EJEMPLO_ENVIO_{self.envios}"}],
            },
        )

    def mensajes_de_texto(self) -> list[dict]:
        return [json.loads(p.content) for p in self.peticiones if _es_envio(p, "text")]

    def mensajes_de_documento(self) -> list[dict]:
        return [json.loads(p.content) for p in self.peticiones if _es_envio(p, "document")]


def _es_envio(peticion: httpx.Request, tipo: str) -> bool:
    return peticion.url.path.endswith("/messages") and json.loads(peticion.content)["type"] == tipo


def montar(carpeta: Path, graph: GraphFalso, reloj: VirtualClock) -> tuple[BotDePrueba, Store]:
    almacen = Store(":memory:")
    catalogo = make_catalog(CATALOGO)
    materiales = carpeta / "materiales"
    materiales.mkdir()
    (materiales / "brochure-excel.pdf").write_bytes(b"%PDF-1.4 ejemplo")
    cliente = MetaClient(CONFIG, transport=httpx.MockTransport(graph))
    registro = MediaRegistry(almacen, cliente, materiales, reloj.now)
    pipeline = Pipeline(
        almacen,
        catalogo,
        make_settings(mode="live"),
        reloj.now,
        MetaTextSender(cliente),
        MetaFileSender(cliente, registro.kind_of),
        registro,
    )
    return BotDePrueba(almacen, catalogo, pipeline), almacen


def esperar(condicion: Callable[[], bool], reloj: VirtualClock | None = None, segundos: float = 10.0) -> None:
    """Espera a que se cumpla la condición. Si hay reloj, lo avanza 1 s en cada vuelta."""
    limite = time.monotonic() + segundos
    while time.monotonic() < limite:
        if condicion():
            return
        if reloj is not None:
            reloj.advance(1)
        time.sleep(0.02)
    raise AssertionError("se agotó el tiempo esperando los envíos")


def todo_enviado(almacen: Store, minimo: int) -> bool:
    filas = almacen.outbox_rows()
    return len(filas) >= minimo and all(fila["status"] == "sent" for fila in filas)


def payload_de_saludo() -> bytes:
    payload = copy.deepcopy(cargar_json("webhook_texto_anuncio.json"))
    mensaje = payload["entry"][0]["changes"][0]["value"]["messages"][0]
    mensaje["text"]["body"] = "Hola"
    del mensaje["referral"]
    return json.dumps(payload).encode("utf-8")


def test_texto_con_anuncio_responde_ficha_y_brochure(tmp_path: Path):
    reloj = VirtualClock()
    graph = GraphFalso(reloj)
    bot, almacen = montar(tmp_path, graph, reloj)
    cuerpo = cargar_bytes("webhook_texto_anuncio.json")
    with TestClient(create_app(bot, CONFIG, clock=reloj.now)) as http:
        respuesta = http.post("/webhook", content=cuerpo, headers=cabeceras_firmadas(cuerpo))
        assert respuesta.status_code == 200
        esperar(lambda: todo_enviado(almacen, 2))

    filas = almacen.outbox_rows()
    textos = [fila for fila in filas if fila["kind"] == "text"]
    archivos = [fila for fila in filas if fila["kind"] == "file"]
    assert len(archivos) == 1
    assert all(fila["chat_id"] == DESTINO and fila["status"] == "sent" for fila in filas)

    # JSON exacto de cada texto: el cuerpo es el que quedó en la cola, en el mismo orden.
    esperados = [text_payload(DESTINO, json.loads(fila["payload_json"])["body"]) for fila in textos]
    assert graph.mensajes_de_texto() == esperados

    # Una sola subida del PDF; el documento sale con el id que devolvió Meta.
    assert graph.subidas == 1
    subida = next(p for p in graph.peticiones if p.url.path.endswith("/media"))
    assert b'name="file"; filename="brochure-excel.pdf"' in subida.content
    assert b"Content-Type: application/pdf" in subida.content
    caption = json.loads(archivos[0]["payload_json"])["caption"]
    assert graph.mensajes_de_documento() == [media_payload(DESTINO, "document", "900000000000001", caption)]

    # El id que devolvió Meta queda guardado en la cola.
    assert all(fila["provider_message_id"].startswith("wamid.EJEMPLO_ENVIO_") for fila in textos)


def test_limite_de_meta_se_reintenta_con_el_mismo_cuerpo(tmp_path: Path):
    reloj = VirtualClock()
    graph = GraphFalso(reloj, limites=1)
    bot, almacen = montar(tmp_path, graph, reloj)
    cuerpo = payload_de_saludo()
    with TestClient(create_app(bot, CONFIG, clock=reloj.now)) as http:
        assert http.post("/webhook", content=cuerpo, headers=cabeceras_firmadas(cuerpo)).status_code == 200
        esperar(lambda: todo_enviado(almacen, 1), reloj=reloj)

    peticiones = graph.mensajes_de_texto()
    primera = almacen.outbox_rows()[0]
    # El primer intento recibió 429; el reintento envió exactamente el mismo JSON.
    assert len(peticiones) == len(almacen.outbox_rows()) + 1
    assert peticiones[0] == peticiones[1] == text_payload(DESTINO, json.loads(primera["payload_json"])["body"])
    assert primera["status"] == "sent"
    assert primera["attempts"] == 2
    assert primera["last_error"] is None


def test_entrega_duplicada_de_meta_no_repite_la_respuesta(tmp_path: Path):
    reloj = VirtualClock()
    graph = GraphFalso(reloj)
    bot, almacen = montar(tmp_path, graph, reloj)
    cuerpo = payload_de_saludo()
    with TestClient(create_app(bot, CONFIG, clock=reloj.now)) as http:
        assert http.post("/webhook", content=cuerpo, headers=cabeceras_firmadas(cuerpo)).status_code == 200
        esperar(lambda: todo_enviado(almacen, 1))
        filas_antes = len(almacen.outbox_rows())
        assert http.post("/webhook", content=cuerpo, headers=cabeceras_firmadas(cuerpo)).status_code == 200
        time.sleep(0.3)
    assert len(almacen.outbox_rows()) == filas_antes
    assert len(graph.mensajes_de_texto()) == filas_antes
