"""Evaluación de fase 2: `python -m chatbot.nlu.evaluate` (con PYTHONPATH=src).

AVISO: entrenamiento y evaluación son SINTÉTICOS. Estas cifras prueban que el código
funciona; no son la precisión real del bot. La aceptación real sale de 300 chats reales.

El umbral y el margen se eligen con validación cruzada SOBRE ENTRENAMIENTO (calibracion.py).
El conjunto de evaluación solo informa: nunca se usa para elegir.

Escribe docs/resultados_fase2.md con las cifras de la corrida.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from collections import Counter
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from chatbot.contracts import CourseSheet, Promotion
from chatbot.nlu.calibracion import UMBRALES_TABLA, Calibracion, Punto, calibrar_umbral
from chatbot.nlu.engine import PLANTILLAS_CURSO, RESPUESTAS_FIJAS
from chatbot.nlu.intent import (
    INTENCIONES,
    NO_SEGURO,
    RESPONDIBLES,
    IntentModel,
    MajorityBaseline,
    leer_intenciones,
)
from chatbot.nlu.validator import validate_reply

RAIZ = Path(__file__).resolve().parents[3]
ENTRENAMIENTO = RAIZ / "data" / "entrenamiento" / "intenciones.csv"
EVALUACION = RAIZ / "data" / "evaluacion" / "intenciones_eval.csv"
FAQ = RAIZ / "data" / "faq.json"
RESULTADOS = RAIZ / "docs" / "resultados_fase2.md"
ZONA_LIMA = ZoneInfo("America/Lima")

# Ficha SINTÉTICA solo para probar el validador con cifras. No es un dato del centro.
FICHA_PRUEBA = CourseSheet(
    course_id="ficha-prueba",
    name="Curso de prueba (sintético)",
    aliases=("prueba",),
    facts={
        "precio": "S/ 250",
        "inicio": "15 de enero de 2027",
        "horario": "lunes a viernes de 7:00 pm a 9:00 pm",
        "modalidad": "presencial en el local",
        "duracion": "3 meses",
        "certificado": "se entrega certificado al terminar",
        "requisitos": "ninguno, solo ganas de aprender",
        "ubicacion": "Av. Ejemplo 123, distrito de prueba",
    },
    promotions=(Promotion("20% de descuento en la matrícula", "2027-01-31"),),
    approved=True,
)


@dataclass(frozen=True)
class Metrics:
    """Resultados de un modelo sobre un conjunto de evaluación fijo.

    exactitud: aciertos del modelo sin umbral (intención más probable).
    exactitud_con_umbral: como exactitud, pero "no_seguro" cuenta como error.
    cobertura: share de mensajes que el bot respondería solo (con umbral, margen y en RESPONDIBLES).
    error_respondidos: errores entre los mensajes respondidos solo; None si no hubo ninguno.
    precision_por_intencion / recall_por_intencion: sin umbral.
    """

    n: int
    exactitud: float
    exactitud_con_umbral: float
    respondidos: int
    errores_respondidos: int
    cobertura: float
    error_respondidos: float | None
    precision_por_intencion: dict[str, float]
    recall_por_intencion: dict[str, float]
    hash_evaluacion: str


def hash_archivo(ruta: Path) -> str:
    return hashlib.sha256(ruta.read_bytes()).hexdigest()[:16]


def evaluar(model, textos: list[str], etiquetas: list[str], hash_eval: str) -> Metrics:
    n = len(textos)
    crudas = [model.predict_raw(t) for t in textos]
    margen_min = float(getattr(model, "margen", 0.0) or 0.0)
    con_umbral = []
    for texto, (intencion, confianza) in zip(textos, crudas):
        if confianza < model.threshold:
            con_umbral.append(NO_SEGURO)
        elif margen_min > 0 and model.margen_de(texto) < margen_min:
            con_umbral.append(NO_SEGURO)
        else:
            con_umbral.append(intencion)
    aciertos = sum(1 for (pred, _), gold in zip(crudas, etiquetas) if pred == gold)
    aciertos_umbral = sum(1 for pred, gold in zip(con_umbral, etiquetas) if pred == gold)

    respondidos = errores = 0
    for pred, gold in zip(con_umbral, etiquetas):
        if pred != NO_SEGURO and pred in RESPONDIBLES:
            respondidos += 1
            if pred != gold:
                errores += 1

    precision: dict[str, float] = {}
    recall: dict[str, float] = {}
    for intencion in INTENCIONES:
        tp = sum(1 for (pred, _), gold in zip(crudas, etiquetas) if pred == intencion and gold == intencion)
        fp = sum(1 for (pred, _), gold in zip(crudas, etiquetas) if pred == intencion and gold != intencion)
        fn = sum(1 for (pred, _), gold in zip(crudas, etiquetas) if pred != intencion and gold == intencion)
        precision[intencion] = tp / (tp + fp) if tp + fp else 0.0
        recall[intencion] = tp / (tp + fn) if tp + fn else 0.0

    return Metrics(
        n=n,
        exactitud=aciertos / n,
        exactitud_con_umbral=aciertos_umbral / n,
        respondidos=respondidos,
        errores_respondidos=errores,
        cobertura=respondidos / n,
        error_respondidos=(errores / respondidos) if respondidos else None,
        precision_por_intencion=precision,
        recall_por_intencion=recall,
        hash_evaluacion=hash_eval,
    )


UMBRALES_BARRIDO = (0.3, 0.4, 0.5, 0.6)


def tabla_umbral(
    predicciones: list[tuple[str, float]], etiquetas: list[str], umbrales: tuple[float, ...] = UMBRALES_BARRIDO
) -> list[tuple[float, int, float | None]]:
    """Por umbral (sin margen): (umbral, mensajes respondidos solos, error entre ellos o None)."""
    filas = []
    for u in umbrales:
        respondidos = [
            (pred, gold)
            for (pred, conf), gold in zip(predicciones, etiquetas)
            if conf >= u and pred in RESPONDIBLES
        ]
        errores = sum(1 for pred, gold in respondidos if pred != gold)
        error = errores / len(respondidos) if respondidos else None
        filas.append((u, len(respondidos), error))
    return filas


def exactitud_linea_base(
    textos_entrenamiento: list[str], etiquetas_entrenamiento: list[str], etiquetas_evaluacion: list[str]
) -> tuple[str, float]:
    base = MajorityBaseline().train(textos_entrenamiento, etiquetas_entrenamiento)
    etiqueta, _ = base.predict()
    aciertos = sum(1 for g in etiquetas_evaluacion if g == etiqueta)
    return etiqueta, aciertos / len(etiquetas_evaluacion)


def comprobar_plantillas() -> list[tuple[str, str, list[str]]]:
    """Cuerpo de cada plantilla con la ficha de prueba y sus violaciones (debe ser lista vacía)."""
    resultados = []
    for intencion, (clave, plantilla) in PLANTILLAS_CURSO.items():
        valor = FICHA_PRUEBA.facts[clave]
        cuerpo = plantilla.format(nombre=FICHA_PRUEBA.name, **{clave: valor})
        resultados.append((intencion, cuerpo, validate_reply(cuerpo, FICHA_PRUEBA)))
    return resultados


def comprobar_control_negativo() -> tuple[str, list[str]]:
    """Control: un precio distinto al de la ficha debe ser rechazado."""
    cuerpo = "El precio de Curso de prueba (sintético) es S/ 260."
    return cuerpo, validate_reply(cuerpo, FICHA_PRUEBA)


def comprobar_faq_y_fijas() -> list[tuple[str, list[str]]]:
    """Textos genéricos de la FAQ y respuestas fijas: sin cifras (sin ficha)."""
    faq = json.loads(FAQ.read_text(encoding="utf-8"))
    cuerpos = [(f"FAQ: {item['pregunta']}", item["respuesta"]) for item in faq]
    cuerpos += [(f"fija: {k}", v) for k, v in RESPUESTAS_FIJAS.items()]
    return [(nombre, validate_reply(cuerpo, None)) for nombre, cuerpo in cuerpos]


def _porcentaje(x: float) -> str:
    return f"{100 * x:.1f} %"


def _error(valor: float | None) -> str:
    return "sin respuestas" if valor is None else _porcentaje(valor)


def _fila_punto(p: Punto) -> str:
    return f"| {p.umbral} | {p.margen} | {p.respondidos} de {p.n} ({_porcentaje(p.cobertura)}) | {_error(p.error)} |"


def redactar_informe(
    fecha: str,
    n_train: int,
    calibracion: Calibracion,
    metricas: Metrics,
    conteo_eval: Counter,
    linea_base: tuple[str, float],
    plantillas: list[tuple[str, str, list[str]]],
    control: tuple[str, list[str]],
    faq_fijas: list[tuple[str, list[str]]],
    tabla_eval: list[tuple[float, int, float | None]],
) -> str:
    base_etiqueta, base_exactitud = linea_base
    debiles = [
        i for i in INTENCIONES
        if metricas.precision_por_intencion[i] < 0.8 or metricas.recall_por_intencion[i] < 0.8
    ]
    nota_muestra = (
        "" if metricas.respondidos >= 30
        else f" (solo {metricas.respondidos} respondidos: no es una estadística confiable)"
    )
    elegido = calibracion.elegido
    sin = calibracion.sin_margen
    hallazgos = "\n".join([
        f"- Sin umbral, el modelo acierta {_porcentaje(metricas.exactitud)} de los mensajes sintéticos de evaluación.",
        f"- Umbral {calibracion.umbral} y margen {calibracion.margen}, elegidos con validación cruzada sobre "
        f"entrenamiento: en evaluación el bot respondería solo a {_porcentaje(metricas.cobertura)} de los mensajes, "
        f"con error {_error(metricas.error_respondidos)}{nota_muestra}.",
        f"- En validación cruzada sobre entrenamiento, el punto elegido responde a {_porcentaje(elegido.cobertura)} "
        f"con error {_error(elegido.error)}. Sin margen, el mejor punto responde a {_porcentaje(sin.cobertura)} "
        f"con error {_error(sin.error)}.",
        f"- Intenciones con precisión o recall menor a 80 % (sin umbral): {', '.join(debiles) if debiles else 'ninguna'}.",
    ])
    filas_cv = "\n".join(_fila_punto(p) for p in calibracion.tabla)
    filas_ev = "\n".join(
        f"| {u} | 0.0 | {n_ev} de {metricas.n} ({_porcentaje(n_ev / metricas.n)}) | {_error(e_ev)} |"
        for u, n_ev, e_ev in tabla_eval
    )
    filas_int = "\n".join(
        f"| {i} | {conteo_eval.get(i, 0)} | {_porcentaje(metricas.precision_por_intencion[i])} | "
        f"{_porcentaje(metricas.recall_por_intencion[i])} |"
        for i in INTENCIONES
    )
    lineas_plant = "\n".join(
        f"- `{i}`: {'sin violaciones' if not v else 'VIOLACIONES: ' + '; '.join(v)}" for i, _, v in plantillas
    )
    lineas_faq = "\n".join(
        f"- {nombre}: {'sin cifras' if not v else 'VIOLACIONES: ' + '; '.join(v)}" for nombre, v in faq_fijas
    )
    cuerpo_c, viol_c = control
    estado_c = "rechazado (correcto)" if viol_c else "NO rechazado (falla del validador)"
    cumple = "sí" if calibracion.cumple_objetivo else "NO"
    return f"""# Resultados de fase 2 (entendimiento local)

> **AVISO: TODOS LOS DATOS DE ESTE INFORME SON SINTÉTICOS.** El entrenamiento y la evaluación
> se escribieron a mano para probar el código. Estas cifras **no son la precisión real del bot**.
> La aceptación real (95 % de aciertos en lo que el bot responde solo, y 0 precios o fechas
> incorrectos) se mide con **300 chats reales anonimizados**, que todavía no existen.

Fecha y hora de la corrida: {fecha} (zona horaria de Lima).
Reproducir: `PYTHONPATH=src .venv/bin/python -m chatbot.nlu.evaluate`

## Hallazgos principales

{hallazgos}

## Resumen

| Medida | Valor |
|---|---|
| Mensajes de entrenamiento (sintéticos) | {n_train} |
| Mensajes de evaluación (sintéticos, frases distintas) | {metricas.n} |
| Hash del conjunto de evaluación | `{metricas.hash_evaluacion}` |
| Umbral de confianza (calibrado en entrenamiento) | {calibracion.umbral} |
| Margen entre primera y segunda intención (calibrado en entrenamiento) | {calibracion.margen} |
| Objetivo de error entre respondidos | {_porcentaje(calibracion.objetivo_error)} (cumplido en validación cruzada: {cumple}) |
| Exactitud (sin umbral) | {_porcentaje(metricas.exactitud)} |
| Exactitud con umbral y margen ("no_seguro" cuenta como error) | {_porcentaje(metricas.exactitud_con_umbral)} |
| Share que el bot respondería solo (evaluación) | {_porcentaje(metricas.cobertura)} ({metricas.respondidos} de {metricas.n}) |
| Error entre los respondidos solo (evaluación) | {_error(metricas.error_respondidos)} ({metricas.errores_respondidos} errores) |
| Cobertura y error en validación cruzada sobre entrenamiento | {_porcentaje(elegido.cobertura)} y {_error(elegido.error)} ({elegido.respondidos} de {elegido.n}) |
| Línea base: siempre `{base_etiqueta}` | {_porcentaje(base_exactitud)} |

Respondidos solos = intención distinta de "no_seguro", dentro de las intenciones respondibles
(todas salvo "asesor", "reclamo" y "otro") y con confianza y margen por encima de los elegidos.

## Umbral y margen: cómo se eligieron

Se usó validación cruzada de 5 pliegues SOBRE ENTRENAMIENTO. Se buscó el par (umbral, margen) con
mayor cobertura cuyo error entre respondidos no pasa de {_porcentaje(calibracion.objetivo_error)}.
El conjunto de evaluación no participó en la elección; sus cifras son solo informativas.

Tabla de umbrales en validación cruzada (sin margen):

| Umbral | Margen | Respondidos (CV entrenamiento) | Error entre respondidos (CV) |
|---|---|---|---|
{filas_cv}

Tabla de umbrales sobre evaluación (diagnóstico, sin margen, no se usó para elegir):

| Umbral | Margen | Respondidos (evaluación) | Error entre respondidos (evaluación) |
|---|---|---|---|
{filas_ev}

## Por intención (sin umbral, conjunto sintético)

| Intención | Mensajes de evaluación | Precisión | Recall |
|---|---|---|---|
{filas_int}

## Validador de cifras

Plantillas con la ficha de prueba sintética (deben pasar sin violaciones):
{lineas_plant}

Control negativo (un precio que no está en la ficha debe ser rechazado): `{cuerpo_c}` → {estado_c}.

Textos sin ficha (FAQ y respuestas fijas; no deben tener cifras):
{lineas_faq}

## Qué NO prueba este informe

- No prueba la precisión con clientes reales. Los mensajes se escribieron para la prueba.
- No prueba el modelo local (Qwen3-4B con llama.cpp). Ese adaptador solo se probó con un transporte simulado.
- No prueba el envío de archivos (brochure, video): eso lo resuelven las reglas.
- Las frases de evaluación son sintéticas: el error con chats reales puede ser mayor o menor.
  Las intenciones con más confusiones aquí (ver Hallazgos) son las más frágiles.

## Siguiente paso

Tomar 300 chats reales anonimizados (ver `docs/SUPUESTOS.md`, fila 10), etiquetarlos con Luis
y volver a calibrar el umbral y el margen con esos datos antes de aceptar la fase.
"""


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Evalúa el entendimiento de fase 2 (datos sintéticos).")
    parser.add_argument("--entrenamiento", type=Path, default=ENTRENAMIENTO)
    parser.add_argument("--evaluacion", type=Path, default=EVALUACION)
    parser.add_argument("--salida", type=Path, default=RESULTADOS)
    parser.add_argument("--sin-escribir", action="store_true", help="no escribe el informe")
    args = parser.parse_args(argv)

    textos_tr, etiquetas_tr = leer_intenciones(args.entrenamiento)
    textos_ev, etiquetas_ev = leer_intenciones(args.evaluacion)
    calibracion = calibrar_umbral(textos_tr, etiquetas_tr)
    modelo = IntentModel(threshold=calibracion.umbral, margen=calibracion.margen).train(textos_tr, etiquetas_tr)
    metricas = evaluar(modelo, textos_ev, etiquetas_ev, hash_archivo(args.evaluacion))
    tabla_eval = tabla_umbral([modelo.predict_raw(t) for t in textos_ev], etiquetas_ev, umbrales=UMBRALES_TABLA)
    linea_base = exactitud_linea_base(textos_tr, etiquetas_tr, etiquetas_ev)
    plantillas = comprobar_plantillas()
    control = comprobar_control_negativo()
    faq_fijas = comprobar_faq_y_fijas()

    print(f"entrenamiento={len(textos_tr)} evaluacion={len(textos_ev)} (DATOS SINTETICOS)")
    print(f"umbral calibrado: {calibracion.umbral}  margen calibrado: {calibracion.margen}  "
          f"(objetivo de error {_porcentaje(calibracion.objetivo_error)}, cumplido: {calibracion.cumple_objetivo})")
    print(f"CV entrenamiento: respondidos={_porcentaje(calibracion.elegido.cobertura)} "
          f"error={_error(calibracion.elegido.error)}")
    print(f"exactitud sin umbral:        {_porcentaje(metricas.exactitud)}")
    print(f"exactitud con umbral:        {_porcentaje(metricas.exactitud_con_umbral)}")
    print(f"respondidos solos:           {_porcentaje(metricas.cobertura)} ({metricas.respondidos} de {metricas.n})")
    print(f"error entre respondidos:     {_error(metricas.error_respondidos)}"
          + ("" if metricas.error_respondidos is None else f" ({metricas.errores_respondidos} errores)"))
    print(f"linea base ({linea_base[0]}): {_porcentaje(linea_base[1])}")
    for intencion in INTENCIONES:
        print(f"  {intencion:12s} precision={_porcentaje(metricas.precision_por_intencion[intencion])}"
              f" recall={_porcentaje(metricas.recall_por_intencion[intencion])}")

    violaciones_plantillas = [v for _, _, v in plantillas if v]
    print(f"plantillas con violaciones: {len(violaciones_plantillas)} de {len(plantillas)}")
    print(f"control negativo rechazado: {bool(control[1])}")
    faq_con_cifras = [n for n, v in faq_fijas if v]
    print(f"FAQ y fijas con cifras: {len(faq_con_cifras)} de {len(faq_fijas)}")

    fecha = datetime.now(ZONA_LIMA).isoformat(timespec="minutes")
    if not args.sin_escribir:
        args.salida.parent.mkdir(parents=True, exist_ok=True)
        informe = redactar_informe(
            fecha, len(textos_tr), calibracion, metricas, Counter(etiquetas_ev),
            linea_base, plantillas, control, faq_fijas, tabla_eval,
        )
        args.salida.write_text(informe, encoding="utf-8")
        print(f"informe escrito en {args.salida}")

    fallas = bool(violaciones_plantillas or faq_con_cifras or not control[1])
    return 1 if fallas else 0


if __name__ == "__main__":
    sys.exit(main())
