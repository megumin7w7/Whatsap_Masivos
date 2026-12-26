"""Adaptador del LLM local (llama-server, API compatible con OpenAI).

Solo llama a {base_url}/v1/chat/completions en la red local. Nunca lanza excepciones
hacia el cliente: ante cualquier error registra un aviso y devuelve None.
En las pruebas se usa httpx.MockTransport; no hay red.

ASSUMPTION: el modelo Qwen3-4B se pide sin razonamiento visible con
chat_template_kwargs.enable_thinking=false. Verificar en el equipo real.
"""

from __future__ import annotations

import logging
import re

import httpx

from chatbot.contracts import CourseSheet

log = logging.getLogger(__name__)

NO_SE = "NO_SE"
MAX_CARACTERES = 600
_PLACEHOLDERS = {"", "por definir"}

SYSTEM_PROMPT = (
    "Eres el asistente virtual del centro de cursos. "
    "Responde ÚNICAMENTE con los hechos que te den. "
    "Si los hechos no contienen la respuesta, responde exactamente: NO_SE. "
    "Nunca inventes precios, fechas ni horarios. "
    "Responde en español peruano, con un tono amable y directo. "
    "Mantén la respuesta por debajo de 600 caracteres."
)


def _hechos(course: CourseSheet | None) -> str:
    if course is None or not course.approved:
        return "(no hay ficha aprobada del curso)"
    lineas = [f"Curso: {course.name}"]
    for clave, valor in course.facts.items():
        if valor.strip().lower() in _PLACEHOLDERS:
            continue
        lineas.append(f"- {clave}: {valor}")
    for promo in course.promotions:
        vence = f" (vence {promo.expires_on})" if promo.expires_on else ""
        lineas.append(f"- promoción: {promo.text}{vence}")
    return "\n".join(lineas)


def construir_mensajes(text: str, course: CourseSheet | None) -> list[dict[str, str]]:
    contenido = f"HECHOS:\n{_hechos(course)}\n\nPREGUNTA DEL CLIENTE:\n{text}"
    return [
        {"role": "system", "content": SYSTEM_PROMPT},
        {"role": "user", "content": contenido},
    ]


def limpiar_respuesta(contenido: str) -> str | None:
    """Quita bloques de razonamiento. None si el modelo dijo NO_SE o la respuesta no sirve."""
    sin_razonamiento = re.sub(r"<think>.*?</think>", "", contenido, flags=re.DOTALL).strip()
    if not sin_razonamiento:
        return None
    if NO_SE in sin_razonamiento:
        return None
    if len(sin_razonamiento) > MAX_CARACTERES:
        log.warning("respuesta del LLM descartada: %d caracteres", len(sin_razonamiento))
        return None
    return sin_razonamiento


class LocalLlm:
    def __init__(
        self,
        base_url: str = "http://127.0.0.1:8080",
        model: str = "qwen3-4b",
        timeout: float = 20.0,
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        self.model = model
        self._client = httpx.Client(
            base_url=base_url.rstrip("/"),
            timeout=httpx.Timeout(timeout),
            transport=transport,
        )

    def answer(self, text: str, course: CourseSheet | None) -> str | None:
        payload = {
            "model": self.model,
            "messages": construir_mensajes(text, course),
            "temperature": 0.0,
            "max_tokens": 300,
            "stream": False,
            "chat_template_kwargs": {"enable_thinking": False},
        }
        try:
            respuesta = self._client.post("/v1/chat/completions", json=payload)
            respuesta.raise_for_status()
            contenido = respuesta.json()["choices"][0]["message"]["content"]
        except httpx.TimeoutException:
            log.warning("LLM local: tiempo agotado")
            return None
        except (httpx.HTTPError, ValueError, KeyError, IndexError, TypeError) as error:
            log.warning("LLM local: error al responder: %s", type(error).__name__)
            return None
        if not isinstance(contenido, str):
            return None
        return limpiar_respuesta(contenido)

    def close(self) -> None:
        self._client.close()
