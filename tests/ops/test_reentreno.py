"""Reentrenamiento (fase 6): llama a la compuerta sin cambiar su criterio y deja un resumen en runs/."""

from __future__ import annotations

from types import SimpleNamespace

from chatbot.nlu.evaluate import ENTRENAMIENTO, EVALUACION
from chatbot.ops import reentreno
from chatbot.ops.reentreno import main, reentrenar, son_datos_sinteticos


def _decision(promover: bool, motivo: str = "mejora") -> SimpleNamespace:
    candidato = SimpleNamespace(hash_evaluacion="abc123", exactitud=0.9, error_respondidos=0.05)
    return SimpleNamespace(promover=promover, motivo=motivo, candidato=candidato, actual=None)


def test_datos_sinteticos_solo_con_los_csv_del_repositorio(tmp_path):
    otro = tmp_path / "otro.csv"
    otro.write_text("texto,intencion\n", encoding="utf-8")
    assert son_datos_sinteticos(ENTRENAMIENTO, EVALUACION)
    assert not son_datos_sinteticos(otro, EVALUACION)
    assert not son_datos_sinteticos(ENTRENAMIENTO, otro)


def test_resumen_en_runs_con_datos_externos(tmp_path, monkeypatch):
    llamadas = []

    def falsa(models_dir, train_path, eval_path):
        llamadas.append((models_dir, train_path, eval_path))
        return _decision(promover=False, motivo="no mejora")

    monkeypatch.setattr(reentreno, "train_and_gate", falsa)
    decision = reentrenar(tmp_path / "models", tmp_path / "t.csv", tmp_path / "e.csv", runs=tmp_path / "runs")
    assert decision.promover is False
    assert llamadas == [(tmp_path / "models", tmp_path / "t.csv", tmp_path / "e.csv")]
    linea = (tmp_path / "runs" / "reentrenos.log").read_text(encoding="utf-8")
    assert "promovido=False" in linea and "datos=externos" in linea and "hash_eval=abc123" in linea
    assert "exactitud_actual=-" in linea  # no había modelo anterior


def test_resumen_marca_los_datos_sinteticos(tmp_path, monkeypatch):
    monkeypatch.setattr(reentreno, "train_and_gate", lambda *_: _decision(promover=True))
    reentrenar(tmp_path / "models", runs=tmp_path / "runs")
    linea = (tmp_path / "runs" / "reentrenos.log").read_text(encoding="utf-8")
    assert "promovido=True" in linea and "datos=sinteticos" in linea


def test_corrida_real_con_los_csv_del_repositorio(tmp_path):
    # Carpetas temporales: la corrida no toca models/ ni runs/ del proyecto.
    decision = reentrenar(tmp_path / "models", runs=tmp_path / "runs")
    assert decision.promover is True  # sin modelo anterior, el primero siempre entra
    assert (tmp_path / "models" / "history.jsonl").exists()
    linea = (tmp_path / "runs" / "reentrenos.log").read_text(encoding="utf-8")
    assert "datos=sinteticos" in linea


def test_cli_avisa_con_datos_sinteticos(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(reentreno, "train_and_gate", lambda *_: _decision(promover=False, motivo="no mejora"))
    assert main(["--modelos", str(tmp_path / "models"), "--runs", str(tmp_path / "runs")]) == 0
    salida = capsys.readouterr().out
    assert "AVISO: datos sintéticos" in salida
    assert "NO promovido" in salida


def test_cli_sin_aviso_con_otros_datos(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(reentreno, "train_and_gate", lambda *_: _decision(promover=True))
    otro = tmp_path / "otro.csv"
    otro.write_text("texto,intencion\n", encoding="utf-8")
    argumentos = ["--modelos", str(tmp_path / "models"), "--runs", str(tmp_path / "runs"), "--entrenamiento", str(otro)]
    assert main(argumentos) == 0
    salida = capsys.readouterr().out
    assert "AVISO" not in salida and "PROMOVIDO" in salida
