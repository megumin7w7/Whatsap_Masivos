"""Admin: las rutas por defecto (materiales y catálogo) salen de chatbot.paths.ruta, es decir, de la raíz del
proyecto, y no de la carpeta desde la que se ejecuta el comando. Una ruta dada por el usuario se respeta tal cual.
"""

from __future__ import annotations

import os
from argparse import Namespace
from pathlib import Path

import pytest

from chatbot import admin


@pytest.fixture
def entorno(monkeypatch: pytest.MonkeyPatch) -> pytest.MonkeyPatch:
    for nombre in [n for n in os.environ if n.startswith("CHATBOT_")]:
        monkeypatch.delenv(nombre, raising=False)
    return monkeypatch


def test_carpeta_de_materiales_por_defecto_sale_de_la_raiz_del_proyecto(tmp_path, entorno):
    raiz = tmp_path / "proyecto"
    raiz.mkdir()
    otra = tmp_path / "otra-carpeta"
    otra.mkdir()
    entorno.setenv("CHATBOT_RAIZ", str(raiz))
    entorno.chdir(otra)
    assert admin._carpeta_materiales(Namespace(materiales=None)) == raiz.resolve() / "materiales"


def test_materiales_dado_por_el_usuario_se_respeta_tal_cual(tmp_path, entorno):
    entorno.chdir(tmp_path)
    assert admin._carpeta_materiales(Namespace(materiales="mis-pdf")) == Path("mis-pdf")


def test_catalogo_relativo_se_resuelve_contra_la_raiz(tmp_path, entorno):
    raiz = tmp_path / "proyecto"
    raiz.mkdir()
    otra = tmp_path / "otra-carpeta"
    otra.mkdir()
    entorno.setenv("CHATBOT_RAIZ", str(raiz))
    entorno.setenv("CHATBOT_CATALOG_PATH", "config/cursos.json")
    entorno.chdir(otra)
    assert admin._ruta_catalogo(Namespace(catalogo=None)) == raiz.resolve() / "config" / "cursos.json"
