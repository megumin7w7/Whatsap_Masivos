"""Fixture de la demo: un modelo entrenado una sola vez por sesión, en carpeta temporal."""

from __future__ import annotations

from pathlib import Path

import pytest


@pytest.fixture(scope="session")
def modelos(tmp_path_factory: pytest.TempPathFactory) -> Path:
    return tmp_path_factory.mktemp("modelos-demo")
