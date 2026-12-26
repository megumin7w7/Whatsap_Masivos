"""Pruebas de métricas, compuerta de promoción y CLI de evaluación."""

from __future__ import annotations

import json

import pytest

from chatbot.nlu.evaluate import (
    ENTRENAMIENTO,
    EVALUACION,
    Metrics,
    evaluar,
    main,
    tabla_umbral,
)
from chatbot.nlu.gate import explicar_promocion, should_promote, train_and_gate
from chatbot.nlu.intent import INTENCIONES, NO_SEGURO, RESPONDIBLES


def _metricas(exactitud: float, error: float | None, hash_eval: str = "h1") -> Metrics:
    return Metrics(
        n=100,
        exactitud=exactitud,
        exactitud_con_umbral=0.0,
        respondidos=50 if error is not None else 0,
        errores_respondidos=0,
        cobertura=0.5 if error is not None else 0.0,
        error_respondidos=error,
        precision_por_intencion={i: 0.0 for i in INTENCIONES},
        recall_por_intencion={i: 0.0 for i in INTENCIONES},
        hash_evaluacion=hash_eval,
    )


# --- compuerta ---------------------------------------------------------------

def test_sin_modelo_actual_se_promueve():
    assert should_promote(_metricas(0.5, 0.2), None) is True


def test_si_el_error_sube_no_se_promueve():
    assert should_promote(_metricas(0.9, 0.10), _metricas(0.9, 0.05)) is False


def test_si_la_exactitud_baja_no_se_promueve():
    assert should_promote(_metricas(0.80, 0.05), _metricas(0.90, 0.05)) is False


def test_igual_en_ambas_medidas_se_promueve():
    assert should_promote(_metricas(0.90, 0.05), _metricas(0.90, 0.05)) is True


def test_mejor_en_ambas_medidas_se_promueve():
    assert should_promote(_metricas(0.95, 0.01), _metricas(0.90, 0.05)) is True


def test_conjuntos_de_evaluacion_distintos_no_se_comparan():
    decision, motivo = explicar_promocion(_metricas(0.99, 0.0, "otro"), _metricas(0.5, 0.5, "h1"))
    assert decision is False
    assert "distintos" in motivo


def test_sin_respuestas_el_error_cuenta_como_cero_para_la_compuerta():
    assert should_promote(_metricas(0.9, None), _metricas(0.9, 0.05)) is True


def test_train_and_gate_promueve_la_primera_vez_y_registra_historial(tmp_path):
    carpeta = tmp_path / "models"
    primera = train_and_gate(carpeta)
    assert primera.promover is True
    assert (carpeta / "intent_actual.joblib").exists()
    assert (carpeta / "intent_candidato.joblib").exists()

    segunda = train_and_gate(carpeta)
    assert segunda.promover is True
    assert segunda.actual is not None
    lineas = (carpeta / "history.jsonl").read_text(encoding="utf-8").splitlines()
    assert len(lineas) == 2
    registro = json.loads(lineas[-1])
    assert registro["promovido"] is True
    assert registro["datos_sinteticos"] is True
    assert registro["hash_evaluacion"] == segunda.candidato.hash_evaluacion


def test_train_and_gate_no_reemplaza_si_el_modelo_actual_es_mejor(tmp_path, monkeypatch):
    from chatbot.nlu import gate

    carpeta = tmp_path / "models"
    train_and_gate(carpeta)
    # El candidato siempre sale peor: se simula con una compuerta que rechaza.
    monkeypatch.setattr(gate, "explicar_promocion", lambda c, a: (False, "prueba: empeora"))
    decision = train_and_gate(carpeta)
    assert decision.promover is False
    lineas = (carpeta / "history.jsonl").read_text(encoding="utf-8").splitlines()
    assert json.loads(lineas[-1])["motivo"] == "prueba: empeora"


# --- métricas ----------------------------------------------------------------

class ModeloFalso:
    def __init__(self, respuestas: dict[str, tuple[str, float]], threshold: float = 0.6) -> None:
        self.respuestas = respuestas
        self.threshold = threshold

    def predict_raw(self, text: str) -> tuple[str, float]:
        return self.respuestas[text]


def test_evaluar_separa_respondidos_y_errores():
    modelo = ModeloFalso(
        {
            "a": ("precio", 0.9),      # respondido, acierto
            "b": ("precio", 0.8),      # respondido, error (gold horario)
            "c": ("asesor", 0.95),     # no respondido: asesor no es respondible
            "d": ("horario", 0.2),     # bajo umbral: no_seguro
        }
    )
    metricas = evaluar(modelo, ["a", "b", "c", "d"], ["precio", "horario", "asesor", "horario"], "h")
    assert metricas.n == 4
    assert metricas.respondidos == 2
    assert metricas.errores_respondidos == 1
    assert metricas.error_respondidos == pytest.approx(0.5)
    assert metricas.cobertura == pytest.approx(0.5)
    # sin umbral: a, c y d aciertan (d tiene confianza baja pero la intención correcta)
    assert metricas.exactitud == pytest.approx(3 / 4)
    # con umbral: d pasa a no_seguro y cuenta como error; a y c aciertan
    assert metricas.exactitud_con_umbral == pytest.approx(2 / 4)
    assert metricas.precision_por_intencion["precio"] == pytest.approx(0.5)
    assert metricas.recall_por_intencion["horario"] == pytest.approx(0.5)


def test_evaluar_sin_respondidos_deja_error_en_none():
    modelo = ModeloFalso({"x": ("precio", 0.1)})
    metricas = evaluar(modelo, ["x"], ["precio"], "h")
    assert metricas.respondidos == 0
    assert metricas.error_respondidos is None


def test_tabla_umbral_cuenta_por_umbral():
    predicciones = [("precio", 0.9), ("precio", 0.5), ("asesor", 0.99), ("horario", 0.35)]
    etiquetas = ["precio", "horario", "asesor", "horario"]
    tabla = tabla_umbral(predicciones, etiquetas, umbrales=(0.3, 0.6))
    # umbral 0.3: precio (0.9), precio (0.5, error) y horario (0.35); asesor queda fuera
    assert tabla[0] == (0.3, 3, pytest.approx(1 / 3))
    # umbral 0.6: solo precio (0.9)
    assert tabla[1] == (0.6, 1, pytest.approx(0.0))


def test_respondibles_coincide_con_lo_que_el_bot_atiende_solo():
    assert NO_SEGURO not in RESPONDIBLES
    assert set(INTENCIONES) - RESPONDIBLES == {"asesor", "reclamo", "otro"}


def test_cli_sin_escribir_no_crea_el_informe(tmp_path, capsys):
    destino = tmp_path / "resultados.md"
    assert main(["--sin-escribir", "--salida", str(destino)]) == 0
    assert not destino.exists()
    salida = capsys.readouterr().out
    assert "DATOS SINTETICOS" in salida
    assert "exactitud sin umbral" in salida


def test_cli_escribe_informe_con_aviso_de_datos_sinteticos(tmp_path):
    destino = tmp_path / "resultados.md"
    assert main(["--salida", str(destino)]) == 0
    texto = destino.read_text(encoding="utf-8")
    assert "TODOS LOS DATOS DE ESTE INFORME SON SINTÉTICOS" in texto
    assert "Hallazgos principales" in texto
    assert "300 chats reales" in texto
    assert ENTRENAMIENTO.exists() and EVALUACION.exists()
