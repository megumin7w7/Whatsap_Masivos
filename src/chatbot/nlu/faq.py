"""Índice de preguntas frecuentes: recuperación por similitud TF-IDF (coseno).

Solo se indexa el campo "pregunta". Las respuestas de data/faq.json son genéricas:
no contienen precios, fechas, horarios ni cifras de un curso.
"""

from __future__ import annotations

import json
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

from sklearn.feature_extraction.text import TfidfVectorizer

UMBRAL_FAQ = 0.35


@dataclass(frozen=True)
class EntradaFaq:
    pregunta: str
    respuesta: str


class FaqIndex:
    def __init__(self, entradas: Sequence[EntradaFaq], threshold: float = UMBRAL_FAQ) -> None:
        if not entradas:
            raise ValueError("la FAQ no tiene entradas")
        if not 0.0 <= threshold <= 1.0:
            raise ValueError("threshold debe estar entre 0 y 1")
        self.threshold = threshold
        self._entradas = tuple(entradas)
        self._vectorizador = TfidfVectorizer(
            analyzer="char_wb",
            ngram_range=(2, 5),
            lowercase=True,
            strip_accents="unicode",
        )
        self._matriz = self._vectorizador.fit_transform([e.pregunta for e in self._entradas])

    @classmethod
    def from_file(cls, path: str | Path, threshold: float = UMBRAL_FAQ) -> FaqIndex:
        datos = json.loads(Path(path).read_text(encoding="utf-8"))
        if not isinstance(datos, list):
            raise ValueError(f"{path}: se esperaba una lista de {{pregunta, respuesta}}")
        entradas = []
        for n, item in enumerate(datos):
            pregunta = item.get("pregunta") if isinstance(item, dict) else None
            respuesta = item.get("respuesta") if isinstance(item, dict) else None
            if not (isinstance(pregunta, str) and pregunta.strip()):
                raise ValueError(f"{path}: entrada {n} sin pregunta")
            if not (isinstance(respuesta, str) and respuesta.strip()):
                raise ValueError(f"{path}: entrada {n} sin respuesta")
            entradas.append(EntradaFaq(pregunta.strip(), respuesta.strip()))
        return cls(entradas, threshold=threshold)

    @property
    def entradas(self) -> tuple[EntradaFaq, ...]:
        return self._entradas

    def search(self, text: str) -> tuple[EntradaFaq, float] | None:
        """Mejor entrada y su similitud; None si la similitud queda bajo el umbral."""
        if not text.strip():
            return None
        vector = self._vectorizador.transform([text])
        similitudes = (self._matriz @ vector.T).toarray().ravel()
        indice = int(similitudes.argmax())
        puntaje = float(similitudes[indice])
        if puntaje < self.threshold:
            return None
        return self._entradas[indice], puntaje
