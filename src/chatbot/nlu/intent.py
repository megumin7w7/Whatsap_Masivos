"""Clasificador de intenciones: TF-IDF de caracteres + regresión logística.

AVISO: los datos de entrenamiento y evaluación de este repo son SINTÉTICOS. Las
cifras que salgan de aquí prueban que el código funciona; la precisión real sale
de 300 chats reales anonimizados.

Umbral y margen: el constructor conserva 0.6 y 0 (valores del encargo original). El
sistema usa el umbral calibrado por validación cruzada sobre entrenamiento, que se
guarda en los metadatos del modelo (ver calibracion.py y docs/FASE2.md).
"""

from __future__ import annotations

import csv
from collections import Counter
from collections.abc import Sequence
from pathlib import Path
from typing import Any

import joblib
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.pipeline import Pipeline

NO_SEGURO = "no_seguro"
# ASSUMPTION: 0.6 viene del encargo original; no está calibrado. Ver docs/SUPUESTOS.md (fila 21).
UMBRAL_POR_DEFECTO = 0.6

INTENCIONES = (
    "precio", "horario", "modalidad", "duracion", "certificado", "requisitos", "inicio",
    "inscripcion", "brochure", "video", "ubicacion", "pago", "saludo",
    "despedida", "asesor", "reclamo", "otro",
)

# Intenciones que el sistema puede atender solo, sin asesor (ver docs/FASE2.md).
# asesor y reclamo se escalan a una persona; otro no se responde.
# ASSUMPTION: ver docs/SUPUESTOS.md fila 19.
RESPONDIBLES = frozenset(
    {
        "precio", "horario", "modalidad", "duracion", "certificado", "requisitos", "inicio",
        "inscripcion", "brochure", "video", "ubicacion", "pago", "saludo", "despedida",
    }
)


def _vectorizador() -> TfidfVectorizer:
    return TfidfVectorizer(
        analyzer="char_wb",
        ngram_range=(2, 5),
        lowercase=True,
        strip_accents="unicode",
    )


def leer_intenciones(ruta: str | Path) -> tuple[list[str], list[str]]:
    """Lee un CSV con columnas text,intent. Falla si hay una intención desconocida."""
    textos: list[str] = []
    etiquetas: list[str] = []
    with open(ruta, encoding="utf-8", newline="") as fh:
        for n, fila in enumerate(csv.DictReader(fh), start=2):
            texto = (fila.get("text") or "").strip()
            intencion = (fila.get("intent") or "").strip()
            if not texto:
                raise ValueError(f"{ruta}: fila {n} sin texto")
            if intencion not in INTENCIONES:
                raise ValueError(f"{ruta}: fila {n} con intención desconocida '{intencion}'")
            textos.append(texto)
            etiquetas.append(intencion)
    if not textos:
        raise ValueError(f"{ruta}: no hay filas")
    return textos, etiquetas


class IntentModel:
    """Predice la intención de un mensaje.

    predict_raw devuelve la intención más probable sin umbral.
    predict aplica el umbral y el margen: si no alcanza, devuelve ("no_seguro", confianza).
    margen: diferencia mínima entre la primera y la segunda intención (0 = sin regla de margen).
    """

    def __init__(self, threshold: float = UMBRAL_POR_DEFECTO, margen: float = 0.0) -> None:
        if not 0.0 <= threshold <= 1.0:
            raise ValueError("threshold debe estar entre 0 y 1")
        if not 0.0 <= margen <= 1.0:
            raise ValueError("margen debe estar entre 0 y 1")
        self.threshold = threshold
        self.margen = margen
        self.metadatos: dict[str, Any] = {}
        self._pipeline: Pipeline | None = None

    def train(self, texts: Sequence[str], labels: Sequence[str]) -> IntentModel:
        if len(texts) != len(labels):
            raise ValueError("texts y labels deben tener el mismo largo")
        if not texts:
            raise ValueError("no hay datos de entrenamiento")
        self._pipeline = Pipeline(
            [
                ("tfidf", _vectorizador()),
                ("clf", LogisticRegression(max_iter=2000, class_weight="balanced")),
            ]
        )
        self._pipeline.fit(list(texts), list(labels))
        return self

    @property
    def classes(self) -> tuple[str, ...]:
        return tuple(str(c) for c in self._entrenado().classes_)

    def _entrenado(self) -> Pipeline:
        if self._pipeline is None:
            raise RuntimeError("el modelo no está entrenado ni cargado")
        return self._pipeline

    def _probabilidades(self, text: str) -> tuple[list[str], list[float]]:
        pipe = self._entrenado()
        probas = [float(p) for p in pipe.predict_proba([text])[0]]
        return [str(c) for c in pipe.classes_], probas

    def predict_raw(self, text: str) -> tuple[str, float]:
        clases, probas = self._probabilidades(text)
        indice = max(range(len(probas)), key=lambda i: probas[i])
        return clases[indice], probas[indice]

    def margen_de(self, text: str) -> float:
        """Diferencia entre la probabilidad más alta y la segunda (1.0 si hay una sola clase)."""
        _, probas = self._probabilidades(text)
        if len(probas) < 2:
            return 1.0
        primera, segunda = sorted(probas, reverse=True)[:2]
        return primera - segunda

    def predict(self, text: str) -> tuple[str, float]:
        intencion, confianza = self.predict_raw(text)
        if confianza < self.threshold:
            return NO_SEGURO, confianza
        if self.margen > 0 and self.margen_de(text) < self.margen:
            return NO_SEGURO, confianza
        return intencion, confianza

    def save(self, path: str | Path, metadatos: dict[str, Any] | None = None) -> None:
        destino = Path(path)
        destino.parent.mkdir(parents=True, exist_ok=True)
        joblib.dump(
            {
                "version": 1,
                "threshold": self.threshold,
                "margen": self.margen,
                "metadatos": dict(self.metadatos if metadatos is None else metadatos),
                "pipeline": self._entrenado(),
            },
            destino,
        )

    @classmethod
    def load(cls, path: str | Path) -> IntentModel:
        datos = joblib.load(path)
        if datos.get("version") != 1:
            raise ValueError(f"{path}: versión de modelo no soportada")
        modelo = cls(threshold=datos["threshold"], margen=datos.get("margen", 0.0))
        modelo._pipeline = datos["pipeline"]
        modelo.metadatos = dict(datos.get("metadatos", {}))
        return modelo


class MajorityBaseline:
    """Línea base: siempre predice la etiqueta más frecuente del entrenamiento."""

    def __init__(self) -> None:
        self._etiqueta: str | None = None
        self._proporcion = 0.0

    def train(self, texts: Sequence[str], labels: Sequence[str]) -> MajorityBaseline:
        if not labels:
            raise ValueError("no hay etiquetas")
        conteo = Counter(labels)
        # Desempate determinista: mayor conteo y, a igualdad, orden alfabético.
        etiqueta, cantidad = sorted(conteo.items(), key=lambda kv: (-kv[1], kv[0]))[0]
        self._etiqueta = etiqueta
        self._proporcion = cantidad / len(labels)
        return self

    def predict(self, text: str = "") -> tuple[str, float]:
        if self._etiqueta is None:
            raise RuntimeError("la línea base no está entrenada")
        return self._etiqueta, self._proporcion
