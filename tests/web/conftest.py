"""Fixtures de las pruebas web."""

import pytest
from fakes import make_catalog

from chatbot.store import Store
from .ayudas import BotDePrueba


@pytest.fixture
def bot_grabador():
    almacen = Store(":memory:")
    yield BotDePrueba(almacen, make_catalog())
    almacen.close()
