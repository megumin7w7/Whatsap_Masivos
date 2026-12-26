"""Fixtures de las pruebas de administración: catálogo y carpeta de materiales temporales."""

from __future__ import annotations

from datetime import date

import pytest

from chatbot import admin, catalogo_escritura

from .ayudas import escribir_json

HOY_FIJO = date(2026, 12, 24)  # "hoy" en hora de Lima para todas las pruebas de administración


@pytest.fixture(autouse=True)
def hoy_fijo(monkeypatch):
    """Las pruebas de administración no leen la fecha real: hoy_lima() devuelve HOY_FIJO.

    Se sustituye también el nombre que importa chatbot.admin (from ... import hoy_lima).
    """
    for modulo in (catalogo_escritura, admin):
        monkeypatch.setattr(modulo, "hoy_lima", lambda: HOY_FIJO)


@pytest.fixture
def entorno(tmp_path):
    """Un catálogo vacío en tmp_path/config y una carpeta de materiales vacía en tmp_path/materiales."""
    catalogo = tmp_path / "config" / "cursos.json"
    escribir_json(catalogo, {"_nota": "prueba", "cursos": []})
    carpeta = tmp_path / "materiales"
    carpeta.mkdir()
    return catalogo, carpeta
