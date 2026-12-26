"""Pruebas del adaptador del LLM local con httpx.MockTransport (sin red)."""

from __future__ import annotations

import json

import httpx

from chatbot.contracts import CourseSheet, Promotion
from chatbot.nlu.llm import MAX_CARACTERES, NO_SE, SYSTEM_PROMPT, LocalLlm


def _ficha(**overrides) -> CourseSheet:
    datos = dict(
        course_id="curso-prueba",
        name="Curso de Excel",
        aliases=(),
        facts={"precio": "S/ 250", "horario": "por definir"},
        promotions=(Promotion("20% de descuento", "2027-01-31"),),
        approved=True,
    )
    datos.update(overrides)
    return CourseSheet(**datos)


def _respuesta_chat(contenido: str) -> httpx.Response:
    return httpx.Response(200, json={"choices": [{"message": {"role": "assistant", "content": contenido}}]})


def _llm(handler) -> LocalLlm:
    return LocalLlm(transport=httpx.MockTransport(handler))


def test_devuelve_el_texto_del_modelo_y_arma_la_peticion_correcta():
    capturada = {}

    def handler(request: httpx.Request) -> httpx.Response:
        capturada["url"] = str(request.url)
        capturada["cuerpo"] = json.loads(request.content)
        return _respuesta_chat("El precio de Curso de Excel es S/ 250.")

    llm = _llm(handler)
    texto = llm.answer("cuanto cuesta", _ficha())

    assert texto == "El precio de Curso de Excel es S/ 250."
    assert capturada["url"] == "http://127.0.0.1:8080/v1/chat/completions"
    cuerpo = capturada["cuerpo"]
    assert cuerpo["model"] == "qwen3-4b"
    assert cuerpo["temperature"] == 0.0
    sistema, usuario = cuerpo["messages"]
    assert sistema["role"] == "system" and sistema["content"] == SYSTEM_PROMPT
    assert "NO_SE" in SYSTEM_PROMPT and "600" in SYSTEM_PROMPT
    assert "precio: S/ 250" in usuario["content"]
    assert "cuanto cuesta" in usuario["content"]
    assert "por definir" not in usuario["content"]
    assert "vence 2027-01-31" in usuario["content"]


def test_sin_ficha_aprobada_el_mensaje_no_lleva_datos_del_curso():
    capturada = {}

    def handler(request: httpx.Request) -> httpx.Response:
        capturada["cuerpo"] = json.loads(request.content)
        return _respuesta_chat("Un asesor te responde.")

    _llm(handler).answer("cuanto cuesta", _ficha(approved=False))
    usuario = capturada["cuerpo"]["messages"][1]["content"]
    assert "no hay ficha aprobada" in usuario
    assert "S/ 250" not in usuario


def test_no_se_devuelve_none():
    llm = _llm(lambda request: _respuesta_chat(NO_SE))
    assert llm.answer("pregunta rara", _ficha()) is None


def test_no_se_con_puntuacion_tambien_devuelve_none():
    llm = _llm(lambda request: _respuesta_chat("NO_SE."))
    assert llm.answer("pregunta rara", _ficha()) is None


def test_bloque_de_razonamiento_se_quita():
    llm = _llm(lambda request: _respuesta_chat("<think>el cliente pregunta</think>Cuesta S/ 250."))
    assert llm.answer("precio", _ficha()) == "Cuesta S/ 250."


def test_respuesta_vacia_devuelve_none():
    llm = _llm(lambda request: _respuesta_chat("   "))
    assert llm.answer("precio", _ficha()) is None


def test_respuesta_mas_larga_que_el_limite_se_descarta():
    llm = _llm(lambda request: _respuesta_chat("a" * (MAX_CARACTERES + 1)))
    assert llm.answer("precio", _ficha()) is None


def test_tiempo_agotado_devuelve_none_sin_lanzar():
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("tardó mucho", request=request)

    assert _llm(handler).answer("precio", _ficha()) is None


def test_error_http_devuelve_none_sin_lanzar():
    llm = _llm(lambda request: httpx.Response(500, text="falla interna"))
    assert llm.answer("precio", _ficha()) is None


def test_servidor_apagado_devuelve_none_sin_lanzar():
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("sin conexión", request=request)

    assert _llm(handler).answer("precio", _ficha()) is None


def test_json_invalido_devuelve_none_sin_lanzar():
    llm = _llm(lambda request: httpx.Response(200, text="no es json"))
    assert llm.answer("precio", _ficha()) is None


def test_respuesta_sin_la_forma_esperada_devuelve_none():
    llm = _llm(lambda request: httpx.Response(200, json={"otra": "cosa"}))
    assert llm.answer("precio", _ficha()) is None


def test_contenido_nulo_devuelve_none():
    llm = _llm(lambda request: httpx.Response(200, json={"choices": [{"message": {"content": None}}]}))
    assert llm.answer("precio", _ficha()) is None


def test_url_base_se_puede_cambiar():
    capturada = {}

    def handler(request: httpx.Request) -> httpx.Response:
        capturada["url"] = str(request.url)
        return _respuesta_chat("ok")

    llm = LocalLlm(base_url="http://localhost:9000/", model="otro", transport=httpx.MockTransport(handler))
    llm.answer("hola", None)
    assert capturada["url"] == "http://localhost:9000/v1/chat/completions"

