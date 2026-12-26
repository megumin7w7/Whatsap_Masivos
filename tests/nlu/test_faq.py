"""Pruebas del índice de FAQ."""

from __future__ import annotations

import json
import re
from pathlib import Path

import pytest

from chatbot.nlu.evaluate import FAQ
from chatbot.nlu.faq import EntradaFaq, FaqIndex


@pytest.fixture(scope="module")
def indice():
    return FaqIndex.from_file(FAQ)


def test_faq_del_repo_tiene_entradas_con_pregunta_y_respuesta(indice):
    assert len(indice.entradas) >= 10
    for entrada in indice.entradas:
        assert entrada.pregunta and entrada.respuesta


def test_respuestas_de_la_faq_no_tienen_cifras():
    datos = json.loads(FAQ.read_text(encoding="utf-8"))
    for item in datos:
        assert not re.search(r"\d", item["respuesta"]), item["pregunta"]
        assert not re.search(r"\d", item["pregunta"]), item["pregunta"]


def test_respuestas_no_mencionan_montos_ni_fechas():
    datos = json.loads(FAQ.read_text(encoding="utf-8"))
    prohibidas = re.compile(r"s/|soles|\$|dolar|enero|febrero|marzo|abril|mayo|junio|julio|agosto|setiembre|septiembre|octubre|noviembre|diciembre", re.IGNORECASE)
    for item in datos:
        assert not prohibidas.search(item["respuesta"]), item["pregunta"]


def test_parafrasis_encuentra_la_entrada_correcta(indice):
    hallazgo = indice.search("como me inscribo al curso")
    assert hallazgo is not None
    entrada, similitud = hallazgo
    assert entrada.pregunta == "¿Cómo me inscribo en un curso?"
    assert 0.35 <= similitud <= 1.0


def test_pregunta_sin_relacion_no_devuelve_nada(indice):
    assert indice.search("cual es la capital de bolivia") is None


def test_texto_vacio_no_devuelve_nada(indice):
    assert indice.search("   ") is None


def test_umbral_alto_descarta_coincidencias_parciales():
    indice = FaqIndex(
        [EntradaFaq("¿Cómo me inscribo en un curso?", "Escríbenos.")], threshold=0.99
    )
    assert indice.search("como me inscribo") is None


def test_archivo_sin_respuesta_falla(tmp_path: Path):
    ruta = tmp_path / "faq.json"
    ruta.write_text(json.dumps([{"pregunta": "¿Algo?"}]), encoding="utf-8")
    with pytest.raises(ValueError, match="sin respuesta"):
        FaqIndex.from_file(ruta)


def test_archivo_que_no_es_lista_falla(tmp_path: Path):
    ruta = tmp_path / "faq.json"
    ruta.write_text(json.dumps({"pregunta": "x"}), encoding="utf-8")
    with pytest.raises(ValueError):
        FaqIndex.from_file(ruta)


def test_faq_vacia_falla():
    with pytest.raises(ValueError):
        FaqIndex([])
