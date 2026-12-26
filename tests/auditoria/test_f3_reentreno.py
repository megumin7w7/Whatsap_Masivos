"""F3 · D4 y D6: al promover, el modelo anterior queda en models/respaldo/ y models/history.jsonl lo anota.
Además, reentreno lee CHATBOT_MODELS_DIR y CHATBOT_ENTRENAMIENTO_PATH, como el bot.
"""

from __future__ import annotations

import json
import os
from datetime import UTC, datetime
from pathlib import Path
from types import SimpleNamespace

import pytest

from chatbot.ops import reentreno
from chatbot.ops.reentreno import main, reentrenar

# Lunes 2026-12-21 a las 10:00 de Lima: el respaldo se llama 20261221-100000.joblib.
AHORA = datetime(2026, 12, 21, 15, 0, tzinfo=UTC)
NOMBRE = "20261221-100000.joblib"


def _decision(promover: bool, motivo: str = "mejora") -> SimpleNamespace:
    candidato = SimpleNamespace(hash_evaluacion="abc123", exactitud=0.9, error_respondidos=0.05)
    return SimpleNamespace(promover=promover, motivo=motivo, candidato=candidato, actual=None)


def _notas(modelos: Path) -> list[dict]:
    return [json.loads(linea) for linea in (modelos / "history.jsonl").read_text(encoding="utf-8").splitlines()]


@pytest.fixture(autouse=True)
def entorno_y_reloj(monkeypatch):
    for nombre in [n for n in os.environ if n.startswith("CHATBOT_")]:
        monkeypatch.delenv(nombre)
    monkeypatch.setattr(reentreno, "ahora_utc", lambda: AHORA)


def test_promover_copia_el_modelo_anterior_antes_de_reemplazarlo(tmp_path, monkeypatch):
    modelos = tmp_path / "models"
    modelos.mkdir()
    (modelos / "intent_actual.joblib").write_bytes(b"modelo-anterior")
    antes_de_reemplazar = {}

    def compuerta(models_dir, train_path, eval_path):
        # Cuando la compuerta corre, la copia ya existe y el modelo actual todavía no se ha tocado.
        antes_de_reemplazar["copia"] = (modelos / "respaldo" / NOMBRE).read_bytes()
        antes_de_reemplazar["actual"] = (modelos / "intent_actual.joblib").read_bytes()
        (Path(models_dir) / "intent_actual.joblib").write_bytes(b"modelo-nuevo")
        return _decision(promover=True)

    monkeypatch.setattr(reentreno, "train_and_gate", compuerta)
    reentrenar(modelos, tmp_path / "t.csv", tmp_path / "e.csv", runs=tmp_path / "runs")

    assert antes_de_reemplazar == {"copia": b"modelo-anterior", "actual": b"modelo-anterior"}
    assert (modelos / "intent_actual.joblib").read_bytes() == b"modelo-nuevo"
    assert (modelos / "respaldo" / NOMBRE).read_bytes() == b"modelo-anterior"
    nota = _notas(modelos)[-1]
    assert nota["evento"] == "respaldo_previo_a_promocion"
    assert nota["respaldo"] == f"respaldo/{NOMBRE}"
    assert nota["reemplazado"] == "intent_actual.joblib"
    assert nota["motivo"] == "mejora"


def test_sin_promocion_no_queda_copia_ni_nota(tmp_path, monkeypatch):
    modelos = tmp_path / "models"
    modelos.mkdir()
    (modelos / "intent_actual.joblib").write_bytes(b"modelo-anterior")
    monkeypatch.setattr(reentreno, "train_and_gate", lambda *_: _decision(promover=False, motivo="no mejora"))

    reentrenar(modelos, tmp_path / "t.csv", tmp_path / "e.csv", runs=tmp_path / "runs")

    assert (modelos / "intent_actual.joblib").read_bytes() == b"modelo-anterior"
    assert not any((modelos / "respaldo").glob("*"))  # si la carpeta existe, quedó vacía
    assert not (modelos / "history.jsonl").exists()


def test_sin_modelo_previo_no_hay_nada_que_respaldar(tmp_path, monkeypatch):
    modelos = tmp_path / "models"
    monkeypatch.setattr(reentreno, "train_and_gate", lambda *_: _decision(promover=True))

    reentrenar(modelos, tmp_path / "t.csv", tmp_path / "e.csv", runs=tmp_path / "runs")

    assert not (modelos / "respaldo").exists()
    assert not (modelos / "history.jsonl").exists()


def test_dos_promociones_en_el_mismo_segundo_no_se_pisan_sus_respaldos(tmp_path, monkeypatch):
    modelos = tmp_path / "models"
    modelos.mkdir()
    (modelos / "intent_actual.joblib").write_bytes(b"v1")

    def compuerta(models_dir, *_):
        (Path(models_dir) / "intent_actual.joblib").write_bytes(b"v2")
        return _decision(promover=True)

    monkeypatch.setattr(reentreno, "train_and_gate", compuerta)
    reentrenar(modelos, tmp_path / "t.csv", tmp_path / "e.csv", runs=tmp_path / "runs")
    reentrenar(modelos, tmp_path / "t.csv", tmp_path / "e.csv", runs=tmp_path / "runs")

    assert (modelos / "respaldo" / NOMBRE).read_bytes() == b"v1"
    assert (modelos / "respaldo" / "20261221-100000-2.joblib").read_bytes() == b"v2"
    assert [nota["respaldo"] for nota in _notas(modelos)] == [f"respaldo/{NOMBRE}", "respaldo/20261221-100000-2.joblib"]


def test_flujo_real_respalda_el_modelo_que_la_compuerta_reemplaza(tmp_path):
    modelos = tmp_path / "models"
    runs = tmp_path / "runs"
    primera = reentrenar(modelos, runs=runs)
    assert primera.promover is True  # sin modelo anterior, el primero entra
    assert not (modelos / "respaldo").exists()
    original = (modelos / "intent_actual.joblib").read_bytes()

    segunda = reentrenar(modelos, runs=runs)  # mismos datos: el candidato no empeora
    assert segunda.promover is True
    assert (modelos / "respaldo" / NOMBRE).read_bytes() == original
    assert _notas(modelos)[-1]["evento"] == "respaldo_previo_a_promocion"


def test_cli_usa_models_dir_y_entrenamiento_de_la_configuracion(tmp_path, monkeypatch, capsys):
    otros = tmp_path / "otros-modelos"
    entrenamiento = tmp_path / "entrenamiento.csv"
    entrenamiento.write_text("texto,intencion\n", encoding="utf-8")
    monkeypatch.setenv("CHATBOT_MODELS_DIR", str(otros))
    monkeypatch.setenv("CHATBOT_ENTRENAMIENTO_PATH", str(entrenamiento))
    llamadas = []

    def compuerta(models_dir, train_path, eval_path):
        llamadas.append((str(models_dir), str(train_path)))
        return _decision(promover=False, motivo="no mejora")

    monkeypatch.setattr(reentreno, "train_and_gate", compuerta)
    assert main(["--runs", str(tmp_path / "runs")]) == 0
    assert llamadas == [(str(otros), str(entrenamiento))]
    assert "AVISO" not in capsys.readouterr().out  # estos datos no son los sintéticos


def test_cli_con_configuracion_invalida_sale_con_error_claro(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("CHATBOT_TIMEZONE", "UTC")
    monkeypatch.setattr(reentreno, "train_and_gate", lambda *_: pytest.fail("no debe entrenar con configuración inválida"))
    assert main(["--runs", str(tmp_path / "runs")]) == 1
    assert "CHATBOT_TIMEZONE" in capsys.readouterr().err
