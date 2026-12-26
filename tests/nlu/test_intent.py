"""Pruebas del clasificador de intenciones, la línea base y los datos."""

from __future__ import annotations

from collections import Counter

import pytest

from chatbot.nlu.evaluate import ENTRENAMIENTO, EVALUACION
from chatbot.nlu.intent import (
    INTENCIONES,
    NO_SEGURO,
    RESPONDIBLES,
    IntentModel,
    MajorityBaseline,
    leer_intenciones,
)


@pytest.fixture(scope="module")
def datos_entrenamiento():
    return leer_intenciones(ENTRENAMIENTO)


@pytest.fixture(scope="module")
def modelo_entrenado(datos_entrenamiento):
    textos, etiquetas = datos_entrenamiento
    return IntentModel().train(textos, etiquetas)


# --- datos -------------------------------------------------------------------

def test_entrenamiento_tiene_30_o_mas_frases_por_intencion(datos_entrenamiento):
    _, etiquetas = datos_entrenamiento
    conteo = Counter(etiquetas)
    for intencion in INTENCIONES:
        assert conteo[intencion] >= 30, intencion


def test_evaluacion_tiene_15_o_mas_frases_por_intencion():
    _, etiquetas = leer_intenciones(EVALUACION)
    conteo = Counter(etiquetas)
    for intencion in INTENCIONES:
        assert conteo[intencion] >= 15, intencion


def test_evaluacion_no_repite_frases_del_entrenamiento(datos_entrenamiento):
    textos_tr, _ = datos_entrenamiento
    textos_ev, _ = leer_intenciones(EVALUACION)

    def norma(t: str) -> str:
        return " ".join(t.lower().split())

    entrenamiento = {norma(t) for t in textos_tr}
    assert [t for t in textos_ev if norma(t) in entrenamiento] == []


def test_intencion_desconocida_en_csv_falla(tmp_path):
    ruta = tmp_path / "malo.csv"
    ruta.write_text("text,intent\nhola,saludo\nquiero algo,inventada\n", encoding="utf-8")
    with pytest.raises(ValueError, match="inventada"):
        leer_intenciones(ruta)


def test_respondibles_no_incluye_escalamientos():
    assert {"asesor", "reclamo", "otro"}.isdisjoint(RESPONDIBLES)


# --- modelo ------------------------------------------------------------------

def test_predict_devuelve_intencion_y_confianza(modelo_entrenado):
    intencion, confianza = modelo_entrenado.predict_raw("cuanto cuesta el curso")
    assert intencion in INTENCIONES
    assert 0.0 <= confianza <= 1.0


def test_umbral_alto_convierte_todo_en_no_seguro(datos_entrenamiento):
    textos, etiquetas = datos_entrenamiento
    modelo = IntentModel(threshold=1.0).train(textos, etiquetas)
    intencion, confianza = modelo.predict("cuanto cuesta el curso")
    assert intencion == NO_SEGURO
    assert 0.0 <= confianza < 1.0


def test_umbral_cero_nunca_devuelve_no_seguro(datos_entrenamiento):
    textos, etiquetas = datos_entrenamiento
    modelo = IntentModel(threshold=0.0).train(textos, etiquetas)
    assert modelo.predict("xyz qwerty")[0] != NO_SEGURO


def test_umbral_por_defecto_es_0_6():
    assert IntentModel().threshold == 0.6


def test_umbral_invalido_falla():
    with pytest.raises(ValueError):
        IntentModel(threshold=1.5)


def test_predecir_sin_entrenar_falla():
    with pytest.raises(RuntimeError):
        IntentModel().predict_raw("hola")


def test_guardar_y_cargar_da_las_mismas_predicciones(modelo_entrenado, tmp_path):
    ruta = tmp_path / "models" / "intent.joblib"
    modelo_entrenado.save(ruta)
    cargado = IntentModel.load(ruta)
    assert cargado.threshold == modelo_entrenado.threshold
    for frase in ["a que hora empiezan", "quiero hablar con alguien", "hola buenas"]:
        assert cargado.predict_raw(frase) == modelo_entrenado.predict_raw(frase)


def test_cargar_version_desconocida_falla(tmp_path):
    import joblib

    ruta = tmp_path / "raro.joblib"
    joblib.dump({"version": 99}, ruta)
    with pytest.raises(ValueError):
        IntentModel.load(ruta)


# --- línea base --------------------------------------------------------------

def test_linea_base_predice_la_etiqueta_mas_frecuente():
    base = MajorityBaseline().train(["a", "b", "c"], ["precio", "precio", "otro"])
    assert base.predict("cualquier cosa") == ("precio", pytest.approx(2 / 3))


def test_linea_base_desempata_de_forma_determinista():
    base = MajorityBaseline().train(["a", "b"], ["video", "brochure"])
    assert base.predict("x")[0] == "brochure"


def test_linea_base_sin_entrenar_falla():
    with pytest.raises(RuntimeError):
        MajorityBaseline().predict("hola")
