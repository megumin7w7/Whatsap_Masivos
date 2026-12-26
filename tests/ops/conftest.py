"""Reloj fijo para las pruebas de ops: ningún módulo de ops lee la hora real durante una prueba.

Los comandos de ops usan ahora_utc() cuando no reciben la hora (por ejemplo, en main()). Este fixture
sustituye ese nombre en cada módulo de ops que lo importa por el lunes 2026-12-21 a las 10:00 de Lima.
Una prueba que necesite otra hora la fija con monkeypatch o con el argumento ahora= de la función.
"""

from __future__ import annotations

import importlib
import pkgutil

import pytest

import chatbot.ops
from fakes import EN_HORARIO_UTC


def _modulos_de_ops_con_reloj():
    for info in pkgutil.iter_modules(chatbot.ops.__path__):
        modulo = importlib.import_module(f"chatbot.ops.{info.name}")
        if hasattr(modulo, "ahora_utc"):
            yield modulo


@pytest.fixture(autouse=True)
def reloj_fijo_ops(monkeypatch):
    for modulo in _modulos_de_ops_con_reloj():
        monkeypatch.setattr(modulo, "ahora_utc", lambda: EN_HORARIO_UTC)
