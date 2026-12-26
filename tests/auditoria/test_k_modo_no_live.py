"""K4 · Aprobar o editar fuera de live: el CLI avisa en español, sin traceback, y la sugerencia sigue pendiente.

admin.py no aprueba sugerencias ni materiales y no usa ModoNoLive: su "aprobar" es el de cursos y no depende del modo.
El flujo real está en ops/shadow.py (`python -m chatbot.ops.shadow aprobar|editar`), que ya captura ModoNoLive.
Código de salida 1 (decisión): main() lo devuelve al rechazar en tiempo de ejecución, igual que fija
tests/auditoria/test_f2_sombra.py. Aprobar o editar fuera de live no es un error de uso, así que no sale con 2.
"""

from __future__ import annotations

import os
from datetime import datetime, timezone

import pytest

from chatbot.contracts import OutboundText
from chatbot.ops.shadow import ColaSombra, main
from ops.ayudas import ajustes

AHORA = datetime(2026, 12, 21, 15, 0, tzinfo=timezone.utc)
CHAT = "51999000001"


@pytest.fixture
def entorno(tmp_path, monkeypatch):
    """Sin CHATBOT_* del equipo y con una raíz de prueba: el CLI lee el modo y el apagado del entorno."""
    for nombre in [n for n in os.environ if n.startswith("CHATBOT_")]:
        monkeypatch.delenv(nombre, raising=False)
    monkeypatch.setenv("CHATBOT_RAIZ", str(tmp_path / "proyecto"))
    return monkeypatch


def _pendiente(settings) -> int:
    return ColaSombra(settings, clock=lambda: AHORA).registrar_texto(
        OutboundText(CHAT, "Precio: S/ 350", None), creado=AHORA
    )


@pytest.mark.parametrize("modo", ["off", "shadow"])
@pytest.mark.parametrize("orden", ["aprobar", "editar"])
def test_fuera_de_live_el_cli_avisa_sin_traceback_y_deja_la_sugerencia_pendiente(tmp_path, entorno, capsys, modo, orden):
    entorno.setenv("CHATBOT_MODE", modo)
    settings = ajustes(tmp_path, mode=modo)
    sugerencia = _pendiente(settings)
    argumentos = ["--db", settings.db_path, orden, str(sugerencia)]
    if orden == "editar":
        argumentos.append("Precio corregido")
    codigo = main(argumentos)
    captura = capsys.readouterr()
    assert codigo == 1
    assert "Traceback" not in captura.err and "ModoNoLive" not in captura.err
    assert f"no se envía: el modo es {modo}" in captura.err
    assert ColaSombra(settings).ver(sugerencia).estado == "pendiente"


def test_aprobar_fuera_de_live_sale_con_codigo_1(tmp_path, entorno):
    entorno.setenv("CHATBOT_MODE", "off")
    settings = ajustes(tmp_path, mode="off")
    sugerencia = _pendiente(settings)
    assert main(["--db", settings.db_path, "aprobar", str(sugerencia)]) == 1
