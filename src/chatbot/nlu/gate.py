"""Compuerta de promoción: un modelo nuevo solo reemplaza al actual si no empeora.

Regla (sobre el MISMO conjunto de evaluación fijo):
- la tasa de error entre los mensajes respondidos solos no sube, Y
- la exactitud no baja.
Sin modelo actual, se promueve. Si el conjunto de evaluación cambió, no se promueve.

Cada decisión se agrega a models/history.jsonl.
"""

from __future__ import annotations

import json
import os
import tempfile
from dataclasses import asdict, dataclass
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from chatbot.nlu.calibracion import calibrar_umbral
from chatbot.nlu.evaluate import EVALUACION, ENTRENAMIENTO, Metrics, evaluar, hash_archivo
from chatbot.nlu.intent import IntentModel, leer_intenciones

MODELO_ACTUAL = "intent_actual.joblib"
MODELO_CANDIDATO = "intent_candidato.joblib"
HISTORIAL = "history.jsonl"
ZONA_LIMA = ZoneInfo("America/Lima")


@dataclass(frozen=True)
class DecisionGate:
    promover: bool
    motivo: str
    candidato: Metrics
    actual: Metrics | None


def _tasa_error(m: Metrics) -> float:
    # Sin respuestas no hay errores que medir; la exactitud protege el caso.
    return m.error_respondidos if m.error_respondidos is not None else 0.0


def should_promote(candidate: Metrics, current: Metrics | None) -> bool:
    return explicar_promocion(candidate, current)[0]


def explicar_promocion(candidate: Metrics, current: Metrics | None) -> tuple[bool, str]:
    # ASSUMPTION: regla de promoción de docs/SUPUESTOS.md fila 26.
    if current is None:
        return True, "no hay modelo actual"
    if candidate.hash_evaluacion != current.hash_evaluacion:
        return False, "conjuntos de evaluación distintos: no se puede comparar"
    if _tasa_error(candidate) > _tasa_error(current):
        return False, (
            f"la tasa de error entre respondidos sube: {_tasa_error(candidate):.4f} > {_tasa_error(current):.4f}"
        )
    if candidate.exactitud < current.exactitud:
        return False, f"la exactitud baja: {candidate.exactitud:.4f} < {current.exactitud:.4f}"
    return True, "no empeora en error entre respondidos ni en exactitud"


def _guardar_atomico(modelo: IntentModel, destino: Path) -> None:
    destino.parent.mkdir(parents=True, exist_ok=True)
    fd, temporal = tempfile.mkstemp(dir=destino.parent, suffix=".tmp")
    os.close(fd)
    try:
        modelo.save(temporal)
        os.chmod(temporal, 0o644)
        os.replace(temporal, destino)
    finally:
        if os.path.exists(temporal):
            os.remove(temporal)


def train_and_gate(
    models_dir: str | Path,
    train_path: str | Path = ENTRENAMIENTO,
    eval_path: str | Path = EVALUACION,
) -> DecisionGate:
    carpeta = Path(models_dir)
    carpeta.mkdir(parents=True, exist_ok=True)
    textos_tr, etiquetas_tr = leer_intenciones(train_path)
    textos_ev, etiquetas_ev = leer_intenciones(eval_path)
    hash_eval = hash_archivo(Path(eval_path))

    # El umbral y el margen salen de validación cruzada sobre entrenamiento, nunca de la evaluación.
    calibracion = calibrar_umbral(textos_tr, etiquetas_tr)
    candidato = IntentModel(threshold=calibracion.umbral, margen=calibracion.margen).train(textos_tr, etiquetas_tr)
    candidato.metadatos = {
        "umbral": calibracion.umbral,
        "margen": calibracion.margen,
        "cumple_objetivo": calibracion.cumple_objetivo,
        "origen_datos": "sintetico",
    }
    metricas_candidato = evaluar(candidato, textos_ev, etiquetas_ev, hash_eval)

    ruta_actual = carpeta / MODELO_ACTUAL
    metricas_actual: Metrics | None = None
    if ruta_actual.exists():
        actual = IntentModel.load(ruta_actual)
        metricas_actual = evaluar(actual, textos_ev, etiquetas_ev, hash_eval)

    promover, motivo = explicar_promocion(metricas_candidato, metricas_actual)
    candidato.save(carpeta / MODELO_CANDIDATO)
    if promover:
        _guardar_atomico(candidato, ruta_actual)

    decision = DecisionGate(
        promover=promover, motivo=motivo, candidato=metricas_candidato, actual=metricas_actual
    )
    registro = {
        "fecha": datetime.now(ZONA_LIMA).isoformat(timespec="seconds"),
        "promovido": promover,
        "motivo": motivo,
        "hash_evaluacion": hash_eval,
        "candidato": asdict(metricas_candidato),
        "actual": asdict(metricas_actual) if metricas_actual else None,
        "datos_sinteticos": True,
    }
    with open(carpeta / HISTORIAL, "a", encoding="utf-8") as fh:
        fh.write(json.dumps(registro, ensure_ascii=False) + "\n")
    return decision
