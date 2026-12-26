"""Motor de respuesta (fase 2). Implementa el protocolo Fallback de contracts.py.

Orden (cada candidato pasa por el validador; si tiene violaciones se descarta):
  (a) intención confiable (confianza >= umbral y margen >= margen del modelo):
      - precio, horario, modalidad, duracion, certificado, requisitos, inicio, ubicacion:
        plantilla armada solo con los datos de la ficha aprobada (si hay curso);
      - saludo y despedida: respuesta fija corta (sin cifras);
      - asesor, reclamo y otro: no se responde aquí (las reglas escalan o piden reformular).
  (b) entrada de la FAQ con similitud >= umbral;
  (c) LLM local, solo si se le pasó uno y devuelve texto;
  (d) None.

Las intenciones que dependen de un curso no usan la FAQ ni el LLM cuando no hay una
ficha aprobada: en ese caso el bot debe preguntar qué curso le interesa.

FallbackAnswer.confidence: confianza de la intención en source "intent" y "llm";
similitud de la FAQ en source "faq".
"""

from __future__ import annotations

import logging
from collections.abc import Callable, Mapping
from dataclasses import dataclass

from chatbot.contracts import CourseSheet, FallbackAnswer
from chatbot.nlu.faq import FaqIndex
from chatbot.nlu.intent import NO_SEGURO, IntentModel
from chatbot.nlu.validator import validate_reply

log = logging.getLogger(__name__)

UMBRAL_INTENCION = 0.6  # valor por defecto del constructor; el bot pasa el umbral calibrado del modelo

# intención -> (clave en la ficha, plantilla). Las plantillas solo usan {nombre} y la clave de la ficha.
PLANTILLAS_CURSO: Mapping[str, tuple[str, str]] = {
    "precio": ("precio", "El precio de {nombre} es {precio}."),
    "horario": ("horario", "El horario de {nombre} es {horario}."),
    "modalidad": ("modalidad", "La modalidad de {nombre} es {modalidad}."),
    "duracion": ("duracion", "La duración de {nombre} es {duracion}."),
    "certificado": ("certificado", "Sobre el certificado de {nombre}: {certificado}."),
    "requisitos": ("requisitos", "Requisitos para {nombre}: {requisitos}."),
    "inicio": ("inicio", "La fecha de inicio de {nombre} es {inicio}."),
    "ubicacion": ("ubicacion", "La dirección del centro es: {ubicacion}."),
}

RESPUESTAS_FIJAS: Mapping[str, str] = {
    "saludo": "Hola, bienvenido al centro. ¿En qué curso te puedo ayudar?",
    "despedida": "Gracias por escribirnos. Cuando quieras, aquí estamos.",
}

# ASSUMPTION: sin ficha aprobada estas intenciones no usan FAQ ni LLM (docs/SUPUESTOS.md fila 24).
DEPENDEN_DEL_CURSO = frozenset(PLANTILLAS_CURSO) - {"ubicacion"}
NO_SE_RESPONDE = frozenset({"asesor", "reclamo", "otro"})
_PLACEHOLDERS = {"", "por definir"}

Validador = Callable[[str, CourseSheet | None], list[str]]


@dataclass(frozen=True)
class Analisis:
    """Resultado completo para las reglas: qué intención se detectó, si es confiable y la respuesta."""

    intencion: str  # etiqueta del modelo, o "no_seguro" si no alcanza el umbral
    confianza: float
    confiable: bool
    respuesta: FallbackAnswer | None


class NluFallback:
    def __init__(
        self,
        intent_model: IntentModel,
        faq_index: FaqIndex,
        llm=None,
        validator: Validador = validate_reply,
        confidence_threshold: float = UMBRAL_INTENCION,
        plantillas: Mapping[str, str] | None = None,
        respuestas_fijas: Mapping[str, str] | None = None,
    ) -> None:
        self.intent_model = intent_model
        self.faq_index = faq_index
        self.llm = llm
        self.validator = validator
        self.confidence_threshold = confidence_threshold
        self.plantillas = (
            dict(plantillas) if plantillas is not None else {i: p for i, (_, p) in PLANTILLAS_CURSO.items()}
        )
        self.respuestas_fijas = dict(respuestas_fijas) if respuestas_fijas is not None else dict(RESPUESTAS_FIJAS)

    def answer(self, text: str, course: CourseSheet | None) -> FallbackAnswer | None:
        return self.analizar(text, course).respuesta

    def analizar(self, text: str, course: CourseSheet | None) -> Analisis:
        ficha = course if (course is not None and course.approved) else None
        intencion, confianza, confiable = self._intencion(text)
        respuesta = self._responder(intencion, confianza, text, ficha)
        return Analisis(intencion=intencion, confianza=confianza, confiable=confiable, respuesta=respuesta)

    def _responder(
        self, intencion: str, confianza: float, text: str, ficha: CourseSheet | None
    ) -> FallbackAnswer | None:
        if intencion in NO_SE_RESPONDE:
            return None

        if intencion != NO_SEGURO:
            candidato = self._desde_intencion(intencion, confianza, ficha)
            if candidato is not None and self._valido(candidato, ficha):
                return candidato

        if intencion in DEPENDEN_DEL_CURSO and ficha is None:
            return None

        hallazgo = self.faq_index.search(text)
        if hallazgo is not None:
            entrada, similitud = hallazgo
            candidato = FallbackAnswer(
                body=entrada.respuesta, intent=intencion, confidence=similitud, source="faq"
            )
            if self._valido(candidato, ficha):
                return candidato

        if self.llm is not None:
            cuerpo = self.llm.answer(text, ficha)
            if cuerpo:
                candidato = FallbackAnswer(
                    body=cuerpo, intent=intencion, confidence=confianza, source="llm"
                )
                if self._valido(candidato, ficha):
                    return candidato

        return None

    def _intencion(self, text: str) -> tuple[str, float, bool]:
        intencion, confianza = self.intent_model.predict_raw(text)
        if confianza < self.confidence_threshold:
            return NO_SEGURO, confianza, False
        margen = getattr(self.intent_model, "margen", 0.0)
        if margen > 0 and self.intent_model.margen_de(text) < margen:
            return NO_SEGURO, confianza, False
        return intencion, confianza, True

    def _desde_intencion(
        self, intencion: str, confianza: float, ficha: CourseSheet | None
    ) -> FallbackAnswer | None:
        if intencion in self.respuestas_fijas:
            return FallbackAnswer(
                body=self.respuestas_fijas[intencion], intent=intencion, confidence=confianza, source="intent"
            )
        if intencion in PLANTILLAS_CURSO and ficha is not None:
            clave, plantilla_base = PLANTILLAS_CURSO[intencion]
            valor = (ficha.facts.get(clave) or "").strip()
            if valor.lower() in _PLACEHOLDERS:
                return None
            plantilla = self.plantillas.get(intencion, plantilla_base)
            cuerpo = plantilla.format(nombre=ficha.name, **{clave: valor})
            return FallbackAnswer(body=cuerpo, intent=intencion, confidence=confianza, source="intent")
        return None

    def _valido(self, candidato: FallbackAnswer, ficha: CourseSheet | None) -> bool:
        violaciones = self.validator(candidato.body, ficha)
        if violaciones:
            log.info("candidato descartado (%s): %s", candidato.source, "; ".join(violaciones))
            return False
        return True
