"""K1 · Apagado de emergencia cerrado (ops/guards.py).

CHATBOT_APAGADO deja el apagado INACTIVO solo con "", 0, false, no u off (sin distinguir mayúsculas ni espacios
alrededor). Cualquier otro valor lo deja ACTIVO. El archivo APAGADO activa el apagado sin importar la variable: se
busca en la carpeta de la base (runs) y en paths.ruta("runs", "APAGADO").
"""

from __future__ import annotations

import os
from pathlib import Path

import pytest

from chatbot.ops.guards import APAGADO_ARCHIVO, Guardia, apagado_activo

# Espacios solos cuentan como vacío: la comparación quita los espacios alrededor, igual que con "".
DESACTIVADOS = ["", "0", "false", "no", "off", "FALSE", "No", "OFF", "  off  ", "\t0\n", "   "]
ACTIVADOS = ["si", "sí", "SÍ", "yes", "on", "1", "true", "basura", "2", "nop", "n o", "-", "offf", "0.0"]


@pytest.fixture
def raiz(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Sin CHATBOT_* del equipo; CHATBOT_RAIZ apunta a una carpeta de prueba (paths.ruta sale de ahí)."""
    for nombre in [n for n in os.environ if n.startswith("CHATBOT_")]:
        monkeypatch.delenv(nombre, raising=False)
    proyecto = tmp_path / "proyecto"
    proyecto.mkdir()
    monkeypatch.setenv("CHATBOT_RAIZ", str(proyecto))
    return proyecto


def _poner_archivo(carpeta: Path) -> None:
    carpeta.mkdir(parents=True, exist_ok=True)
    (carpeta / APAGADO_ARCHIVO).write_text("", encoding="utf-8")


def test_sin_variable_ni_archivo_el_apagado_esta_inactivo(tmp_path, raiz):
    assert apagado_activo(tmp_path / "runs", environ={}) is False
    assert apagado_activo(tmp_path / "runs") is False  # sin environ: usa os.environ, que no tiene CHATBOT_APAGADO


@pytest.mark.parametrize("valor", DESACTIVADOS)
def test_valores_de_desactivado_dejan_el_apagado_inactivo(tmp_path, raiz, valor):
    assert apagado_activo(tmp_path / "runs", environ={"CHATBOT_APAGADO": valor}) is False


@pytest.mark.parametrize("valor", ACTIVADOS)
def test_cualquier_otro_valor_activa_el_apagado(tmp_path, raiz, valor):
    assert apagado_activo(tmp_path / "runs", environ={"CHATBOT_APAGADO": valor}) is True


def test_la_variable_se_lee_del_entorno_del_proceso_si_no_se_pasa_environ(tmp_path, raiz, monkeypatch):
    monkeypatch.setenv("CHATBOT_APAGADO", "basura")
    assert apagado_activo(tmp_path / "runs") is True
    monkeypatch.setenv("CHATBOT_APAGADO", "0")
    assert apagado_activo(tmp_path / "runs") is False


@pytest.mark.parametrize("entorno", [{}, {"CHATBOT_APAGADO": "0"}, {"CHATBOT_APAGADO": "off"}, {"CHATBOT_APAGADO": "no"}])
def test_archivo_en_la_carpeta_de_la_base_activa_el_apagado_sin_importar_la_variable(tmp_path, raiz, entorno):
    _poner_archivo(tmp_path / "runs")
    assert apagado_activo(tmp_path / "runs", environ=entorno) is True


@pytest.mark.parametrize("entorno", [{}, {"CHATBOT_APAGADO": "0"}])
def test_archivo_en_runs_del_proyecto_activa_el_apagado_aunque_la_base_este_en_otra_carpeta(tmp_path, raiz, entorno):
    _poner_archivo(raiz / "runs")  # paths.ruta("runs", "APAGADO")
    assert apagado_activo(tmp_path / "otra-base" / "runs", environ=entorno) is True


def test_guardia_usa_la_misma_regla(tmp_path, raiz):
    assert Guardia(tmp_path / "runs", environ={"CHATBOT_APAGADO": "talvez"}).activo() is True
    assert Guardia(tmp_path / "runs", environ={"CHATBOT_APAGADO": "off"}).activo() is False
    assert Guardia(tmp_path / "runs", environ={}).activo() is False
