"""Calibración del umbral de confianza con validación cruzada SOBRE ENTRENAMIENTO.

Regla que se calibra: un mensaje se responde solo si la intención más probable tiene
confianza >= umbral y su ventaja sobre la segunda (margen) es >= margen, y la intención
es respondible. Se elige el par (umbral, margen) con mayor cobertura cuyo error entre
respondidos (medido en las predicciones fuera de pliegue) no pasa del objetivo.

Nunca se usa data/evaluacion para elegir. El conjunto de evaluación solo informa.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

import numpy as np

from chatbot.nlu.intent import RESPONDIBLES, IntentModel

OBJETIVO_ERROR = 0.05  # ASSUMPTION: error máximo entre respondidos (encargo de fase 2)
MINIMO_RESPONDIDOS = 20  # por debajo, el error se estima con muy pocos casos y no se elige
UMBRALES = tuple(round(0.05 * i, 2) for i in range(1, 20))  # 0.05 ... 0.95
MARGENES = tuple(round(0.01 * i, 2) for i in range(0, 31))  # 0.00 ... 0.30
UMBRALES_TABLA = (0.1, 0.2, 0.3, 0.4, 0.5, 0.6)


@dataclass(frozen=True)
class Punto:
    umbral: float
    margen: float
    respondidos: int
    errores: int
    n: int

    @property
    def cobertura(self) -> float:
        return self.respondidos / self.n if self.n else 0.0

    @property
    def error(self) -> float | None:
        return self.errores / self.respondidos if self.respondidos else None


@dataclass(frozen=True)
class Calibracion:
    umbral: float
    margen: float
    objetivo_error: float
    cumple_objetivo: bool
    elegido: Punto
    sin_margen: Punto  # mejor par con margen 0: sirve para decidir si el margen aporta
    pliegues: int
    semilla: int
    n: int
    tabla: tuple[Punto, ...]  # diagnóstico: umbrales con margen 0


def predicciones_cv(
    textos: Sequence[str], etiquetas: Sequence[str], pliegues: int = 5, semilla: int = 0
) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    """Predicciones fuera de pliegue: (aciertan, respondible, confianza, margen) por mensaje."""
    from sklearn.model_selection import StratifiedKFold

    n = len(textos)
    aciertan = np.zeros(n, dtype=bool)
    respondible = np.zeros(n, dtype=bool)
    confianza = np.zeros(n)
    margen = np.zeros(n)
    textos_l = list(textos)
    etiquetas_l = list(etiquetas)
    skf = StratifiedKFold(n_splits=pliegues, shuffle=True, random_state=semilla)
    for idx_tr, idx_te in skf.split(textos_l, etiquetas_l):
        modelo = IntentModel().train([textos_l[i] for i in idx_tr], [etiquetas_l[i] for i in idx_tr])
        for i in idx_te:
            pred, conf = modelo.predict_raw(textos_l[i])
            aciertan[i] = pred == etiquetas_l[i]
            respondible[i] = pred in RESPONDIBLES
            confianza[i] = conf
            margen[i] = modelo.margen_de(textos_l[i])
    return aciertan, respondible, confianza, margen


def _punto(aciertan, respondible, confianza, margen, umbral: float, margen_min: float) -> Punto:
    mascara = respondible & (confianza >= umbral) & (margen >= margen_min)
    respondidos = int(mascara.sum())
    errores = int((mascara & ~aciertan).sum())
    return Punto(umbral=umbral, margen=margen_min, respondidos=respondidos, errores=errores, n=len(aciertan))


def calibrar_umbral(
    textos: Sequence[str],
    etiquetas: Sequence[str],
    objetivo_error: float = OBJETIVO_ERROR,
    pliegues: int = 5,
    semilla: int = 0,
) -> Calibracion:
    """Elige umbral y margen con validación cruzada sobre los datos que recibe (entrenamiento)."""
    aciertan, respondible, confianza, margen = predicciones_cv(textos, etiquetas, pliegues, semilla)
    puntos = [
        _punto(aciertan, respondible, confianza, margen, u, m) for u in UMBRALES for m in MARGENES
    ]
    sin_margen = [p for p in puntos if p.margen == 0.0]

    def elegir(candidatos: list[Punto]) -> Punto | None:
        validos = [p for p in candidatos if p.respondidos >= MINIMO_RESPONDIDOS and p.error is not None]
        cumplen = [p for p in validos if p.error <= objetivo_error]
        if cumplen:
            # Más cobertura; a igualdad, umbral más alto (más conservador) y margen menor (más simple).
            return max(cumplen, key=lambda p: (p.respondidos, p.umbral, -p.margen))
        if validos:
            return min(validos, key=lambda p: (p.error, -p.respondidos))
        return None

    con_margen = elegir(puntos)
    sin = elegir(sin_margen)
    if con_margen is None:
        con_margen = max(puntos, key=lambda p: (p.umbral, p.margen))  # sin respuestas suficientes
    if sin is None:
        sin = max(sin_margen, key=lambda p: p.umbral)
    cumple = con_margen.error is not None and con_margen.error <= objetivo_error and con_margen.respondidos >= MINIMO_RESPONDIDOS
    tabla = tuple(_punto(aciertan, respondible, confianza, margen, u, 0.0) for u in UMBRALES_TABLA)
    return Calibracion(
        umbral=con_margen.umbral,
        margen=con_margen.margen,
        objetivo_error=objetivo_error,
        cumple_objetivo=cumple,
        elegido=con_margen,
        sin_margen=sin,
        pliegues=pliegues,
        semilla=semilla,
        n=len(textos),
        tabla=tabla,
    )
