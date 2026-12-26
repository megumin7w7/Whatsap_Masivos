"""H-04: aprobar y editar solo envían con CHATBOT_MODE=live. El CLI acepta --db antes o después del subcomando y
carga los remitentes reales solo en live, con credenciales de Meta.

Antes del arreglo, aprobar en shadow o en off llamaba al remitente real (Probe B6c). Ahora la sugerencia queda
pendiente y no sale nada.
"""

from __future__ import annotations

import sys
import types
from contextlib import closing
from datetime import datetime, timezone

import pytest

from chatbot.contracts import OutboundText
from chatbot.ops.base import abrir
from chatbot.ops.shadow import ColaSombra, ModoNoLive, main
from fakes import FakeUploader, ScriptedFile, ScriptedText
from ops.ayudas import ajustes

AHORA = datetime(2026, 12, 21, 15, 0, tzinfo=timezone.utc)
CHAT = "51999000001"
MODULO = "remitentes_falsos_f2"
CREDENCIALES = {
    "CHATBOT_META_APP_SECRET": "secreto-de-prueba",
    "CHATBOT_META_VERIFY_TOKEN": "verificar-de-prueba",
    "CHATBOT_META_ACCESS_TOKEN": "acceso-de-prueba",
    "CHATBOT_META_PHONE_NUMBER_ID": "111111111111111",
}


@pytest.fixture
def entorno(monkeypatch: pytest.MonkeyPatch) -> pytest.MonkeyPatch:
    """Quita las variables CHATBOT_* del equipo: el CLI lee el modo del entorno."""
    import os

    for nombre in [n for n in os.environ if n.startswith("CHATBOT_")]:
        monkeypatch.delenv(nombre, raising=False)
    return monkeypatch


def _pendiente(settings) -> int:
    """Registra una sugerencia de texto (captura de sombra; no envía nada)."""
    return ColaSombra(settings, clock=lambda: AHORA).registrar_texto(
        OutboundText(CHAT, "Precio: S/ 350", None), creado=AHORA
    )


def _remitentes_falsos(monkeypatch, llamadas: list, texto: ScriptedText) -> None:
    """Módulo con una fábrica de remitentes; cuenta cada vez que el CLI la llama."""
    modulo = types.ModuleType(MODULO)

    def fabrica():
        llamadas.append(1)
        return texto, ScriptedFile(), FakeUploader()

    modulo.fabrica = fabrica
    monkeypatch.setitem(sys.modules, MODULO, modulo)


def _estado(settings, sugerencia_id: int) -> str:
    return ColaSombra(settings).ver(sugerencia_id).estado


@pytest.mark.parametrize("modo", ["shadow", "off"])
def test_aprobar_y_editar_fuera_de_live_no_envian_y_dejan_la_sugerencia_pendiente(tmp_path, modo):
    settings = ajustes(tmp_path, mode=modo)
    sugerencia = _pendiente(settings)
    texto = ScriptedText()
    cola = ColaSombra(settings, text_sender=texto, file_sender=ScriptedFile(), uploader=FakeUploader(), clock=lambda: AHORA)
    with pytest.raises(ModoNoLive, match="CHATBOT_MODE=live"):
        cola.aprobar(sugerencia)
    with pytest.raises(ModoNoLive):
        cola.editar(sugerencia, "Precio corregido")
    assert texto.enviados == []
    assert _estado(settings, sugerencia) == "pendiente"
    with closing(abrir(settings.db_path)) as conexion:
        assert conexion.execute("SELECT COUNT(*) FROM ops_correcciones").fetchone()[0] == 0


def test_en_live_aprobar_envia_una_sola_vez(tmp_path):
    settings = ajustes(tmp_path, mode="live")
    sugerencia = _pendiente(settings)
    texto = ScriptedText()
    cola = ColaSombra(settings, text_sender=texto, file_sender=ScriptedFile(), uploader=FakeUploader(), clock=lambda: AHORA)
    assert cola.aprobar(sugerencia).estado == "enviada"
    assert [t.body for t in texto.enviados] == ["Precio: S/ 350"]


def test_el_cli_no_carga_remitentes_fuera_de_live(tmp_path, entorno, monkeypatch, capsys):
    settings = ajustes(tmp_path)  # shadow
    sugerencia = _pendiente(settings)
    llamadas: list = []
    _remitentes_falsos(monkeypatch, llamadas, ScriptedText())
    codigo = main(["--db", settings.db_path, "aprobar", str(sugerencia), "--remitentes", f"{MODULO}:fabrica"])
    assert codigo == 1
    assert "CHATBOT_MODE=live" in capsys.readouterr().err
    assert llamadas == []  # ni siquiera se importa la fábrica
    assert _estado(settings, sugerencia) == "pendiente"


def test_el_cli_live_sin_credenciales_no_envia_y_lo_dice(tmp_path, entorno, monkeypatch, capsys):
    settings = ajustes(tmp_path, mode="live")
    sugerencia = _pendiente(settings)
    entorno.setenv("CHATBOT_MODE", "live")
    texto = ScriptedText()
    llamadas: list = []
    _remitentes_falsos(monkeypatch, llamadas, texto)
    codigo = main(["--db", settings.db_path, "aprobar", str(sugerencia), "--remitentes", f"{MODULO}:fabrica"])
    assert codigo == 1
    error = capsys.readouterr().err
    assert "no se envía" in error and "CHATBOT_META_ACCESS_TOKEN" in error
    assert llamadas == [] and texto.enviados == []
    assert _estado(settings, sugerencia) == "pendiente"


def test_el_cli_live_con_credenciales_envia_con_el_remitente_real(tmp_path, entorno, monkeypatch):
    settings = ajustes(tmp_path, mode="live")
    sugerencia = _pendiente(settings)
    entorno.setenv("CHATBOT_MODE", "live")
    for nombre, valor in CREDENCIALES.items():
        entorno.setenv(nombre, valor)
    texto = ScriptedText()
    llamadas: list = []
    _remitentes_falsos(monkeypatch, llamadas, texto)
    assert main(["--db", settings.db_path, "aprobar", str(sugerencia), "--remitentes", f"{MODULO}:fabrica"]) == 0
    assert len(llamadas) == 1
    assert [t.body for t in texto.enviados] == ["Precio: S/ 350"]
    assert _estado(settings, sugerencia) == "enviada"


def test_db_va_antes_o_despues_del_subcomando(tmp_path, capsys):
    settings = ajustes(tmp_path)
    _pendiente(settings)
    assert main(["--db", settings.db_path, "listar"]) == 0
    assert "Pendientes: 1" in capsys.readouterr().out
    assert main(["listar", "--db", settings.db_path]) == 0
    assert "Pendientes: 1" in capsys.readouterr().out
    assert main(["aprobar", "1", "--db", settings.db_path]) == 1  # --db después del subcomando llega a la base
    assert "CHATBOT_MODE=live" in capsys.readouterr().err
