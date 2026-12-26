"""Reentrenamiento mensual (fase 6).

  python -m chatbot.ops.reentreno [--modelos CARPETA] [--entrenamiento CSV] [--evaluacion CSV] [--runs CARPETA]

Llama a nlu.gate.train_and_gate, sin cambiar su criterio: el candidato reemplaza al actual solo si no empeora
en error entre respondidos ni en exactitud sobre el mismo archivo de evaluación. train_and_gate agrega la
decisión a models/history.jsonl; este script agrega una línea de resumen a runs/reentrenos.log.

Si se promueve un candidato, el modelo anterior queda antes del reemplazo en models/respaldo/AAAAMMDD-HHMMSS.joblib,
y models/history.jsonl anota ese respaldo. Si no hubo promoción, la copia se borra. Si train_and_gate falla, la
copia se queda: no se borra nada.

Por defecto usa CHATBOT_MODELS_DIR y CHATBOT_ENTRENAMIENTO_PATH, las mismas variables que lee el bot: lo que se
promueve es lo que carga el bot.

AVISO: con los datos por defecto (sintéticos) la decisión NO mide la precisión real del bot. La aceptación
real sale de 300 chats reales anonimizados (SUPUESTOS #10). history.jsonl marca datos_sinteticos siempre,
porque así está escrito en nlu/gate.py.
"""

from __future__ import annotations

import argparse
import json
import shutil
import sys
from collections.abc import Sequence
from pathlib import Path

from chatbot import paths
from chatbot.config import load_settings, ruta_del_proyecto
from chatbot.nlu.evaluate import ENTRENAMIENTO, EVALUACION
from chatbot.nlu.gate import HISTORIAL, MODELO_ACTUAL, DecisionGate, train_and_gate
from chatbot.ops.base import ahora_utc, en_lima, hora_lima

MODELOS_POR_DEFECTO = paths.ruta("models")
RUNS_POR_DEFECTO = paths.ruta("runs")
ENTRENAMIENTO_POR_DEFECTO = paths.ruta("data", "entrenamiento", "intenciones.csv")
EVALUACION_POR_DEFECTO = paths.ruta("data", "evaluacion", "intenciones_eval.csv")
CARPETA_RESPALDO = "respaldo"
EVENTO_RESPALDO = "respaldo_previo_a_promocion"


def son_datos_sinteticos(entrenamiento: str | Path, evaluacion: str | Path) -> bool:
    """True si se usan los CSV sintéticos que vienen en el repositorio."""
    return Path(entrenamiento).resolve() == ENTRENAMIENTO.resolve() and Path(evaluacion).resolve() == EVALUACION.resolve()


def _cifra(valor: float | None) -> str:
    return "-" if valor is None else f"{valor:.4f}"


def _copia_del_modelo_actual(carpeta_modelos: Path) -> Path | None:
    """Copia models/intent_actual.joblib a models/respaldo/ antes de que la compuerta pueda reemplazarlo.

    Sin modelo actual no hay nada que reemplazar: devuelve None.
    """
    actual = carpeta_modelos / MODELO_ACTUAL
    if not actual.exists():
        return None
    carpeta = carpeta_modelos / CARPETA_RESPALDO
    carpeta.mkdir(parents=True, exist_ok=True)
    marca = en_lima(ahora_utc()).strftime("%Y%m%d-%H%M%S")
    destino = carpeta / f"{marca}.joblib"
    contador = 2
    while destino.exists():
        destino = carpeta / f"{marca}-{contador}.joblib"
        contador += 1
    shutil.copy2(actual, destino)
    return destino


def _anotar_respaldo(carpeta_modelos: Path, copia: Path, motivo: str) -> None:
    """Agrega a models/history.jsonl la línea que enlaza el respaldo con la promoción."""
    registro = {
        "fecha": en_lima(ahora_utc()).isoformat(timespec="seconds"),
        "evento": EVENTO_RESPALDO,
        "respaldo": copia.relative_to(carpeta_modelos).as_posix(),
        "reemplazado": MODELO_ACTUAL,
        "motivo": motivo,
    }
    with open(carpeta_modelos / HISTORIAL, "a", encoding="utf-8") as historial:
        historial.write(json.dumps(registro, ensure_ascii=False) + "\n")


def reentrenar(
    modelos: str | Path = MODELOS_POR_DEFECTO,
    entrenamiento: str | Path = ENTRENAMIENTO_POR_DEFECTO,
    evaluacion: str | Path = EVALUACION_POR_DEFECTO,
    *,
    runs: str | Path = RUNS_POR_DEFECTO,
) -> DecisionGate:
    """Entrena, aplica la compuerta, respalda el modelo que reemplace y deja el resumen en runs/reentrenos.log."""
    carpeta_modelos = Path(modelos)
    copia = _copia_del_modelo_actual(carpeta_modelos)
    decision = train_and_gate(modelos, entrenamiento, evaluacion)
    if copia is not None:
        if decision.promover:
            _anotar_respaldo(carpeta_modelos, copia, decision.motivo)
        else:
            copia.unlink(missing_ok=True)  # no hubo reemplazo: la copia no hace falta
    sintetico = son_datos_sinteticos(entrenamiento, evaluacion)
    actual = decision.actual
    linea = (
        f"{hora_lima(ahora_utc())} promovido={decision.promover} motivo={decision.motivo} "
        f"hash_eval={decision.candidato.hash_evaluacion} "
        f"exactitud_candidato={_cifra(decision.candidato.exactitud)} "
        f"error_candidato={_cifra(decision.candidato.error_respondidos)} "
        f"exactitud_actual={_cifra(actual.exactitud if actual else None)} "
        f"error_actual={_cifra(actual.error_respondidos if actual else None)} "
        f"datos={'sinteticos' if sintetico else 'externos'}\n"
    )
    carpeta = Path(runs)
    carpeta.mkdir(parents=True, exist_ok=True)
    with open(carpeta / "reentrenos.log", "a", encoding="utf-8") as registro:
        registro.write(linea)
    return decision


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m chatbot.ops.reentreno", description="Reentrenamiento con la compuerta de promoción.")
    parser.add_argument("--modelos", help="carpeta de modelos (por defecto CHATBOT_MODELS_DIR o models/)")
    parser.add_argument("--entrenamiento", help="CSV de entrenamiento (por defecto CHATBOT_ENTRENAMIENTO_PATH)")
    parser.add_argument("--evaluacion", help="CSV de evaluación (el mismo en cada corrida; por defecto data/evaluacion/)")
    parser.add_argument("--runs", help="carpeta de salidas (por defecto runs/)")
    args = parser.parse_args(argv)
    try:
        settings = load_settings()
    except ValueError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    modelos = ruta_del_proyecto(args.modelos or settings.models_dir)
    entrenamiento = ruta_del_proyecto(args.entrenamiento or settings.entrenamiento_path)
    evaluacion = ruta_del_proyecto(args.evaluacion or EVALUACION_POR_DEFECTO)
    runs = ruta_del_proyecto(args.runs or RUNS_POR_DEFECTO)

    if son_datos_sinteticos(entrenamiento, evaluacion):
        print("AVISO: datos sintéticos. La decisión no mide la precisión real del bot (SUPUESTOS #10).")
    decision = reentrenar(modelos, entrenamiento, evaluacion, runs=runs)
    estado = "PROMOVIDO" if decision.promover else "NO promovido"
    print(f"{estado}: {decision.motivo}. Exactitud del candidato: {_cifra(decision.candidato.exactitud)}.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
