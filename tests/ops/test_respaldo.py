"""Respaldo (fase 5): copia verificada, con permisos del dueño y sin pisar respaldos anteriores."""

from __future__ import annotations

import os
import sqlite3
import stat
from contextlib import closing

import pytest

from chatbot.ops import respaldo
from chatbot.ops.respaldo import main, respaldar
from chatbot.store import Store

from ops.ayudas import LUNES_10_LIMA, ajustes, recibir

NOMBRE_DEL_LUNES_10 = "chatbot-20261221-100000.db"  # LUNES_10_LIMA son las 10:00 en Lima


def _base_con_mensajes(tmp_path, cantidad: int = 3):
    settings = ajustes(tmp_path)
    store = Store(settings.db_path)
    for indice in range(cantidad):
        recibir(store, f"m{indice}", "51999000001", f"hola {indice}", at=LUNES_10_LIMA)
    store.close()
    return settings


class _Cursor:
    def __init__(self, fila):
        self._fila = fila

    def fetchone(self):
        return self._fila


class _ConexionConCopiaDanada:
    """Hace de sqlite3.connect: la verificación de integridad de la copia devuelve un error."""

    def __init__(self, *_args, **_kwargs):
        pass

    def backup(self, _otra):
        pass

    def execute(self, sql):
        return _Cursor(("malformed",) if "integrity_check" in sql else None)

    def close(self):
        pass


def test_copia_con_los_datos_y_el_nombre_de_hora_lima(tmp_path):
    settings = _base_con_mensajes(tmp_path)
    destino = respaldar(settings.db_path, ahora=LUNES_10_LIMA)
    assert destino == tmp_path / "runs" / "respaldos" / NOMBRE_DEL_LUNES_10
    with closing(sqlite3.connect(destino)) as copia:
        assert copia.execute("SELECT COUNT(*) FROM messages").fetchone()[0] == 3
        assert copia.execute("PRAGMA journal_mode").fetchone()[0] == "delete"  # un solo archivo, sin WAL
        assert copia.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
    assert stat.S_IMODE(os.stat(destino).st_mode) == 0o600
    assert not list(destino.parent.glob("*.tmp"))


def test_no_pisa_un_respaldo_del_mismo_segundo(tmp_path):
    settings = _base_con_mensajes(tmp_path)
    primero = respaldar(settings.db_path, ahora=LUNES_10_LIMA)
    segundo = respaldar(settings.db_path, ahora=LUNES_10_LIMA)
    assert segundo.name == "chatbot-20261221-100000-2.db"
    assert primero.exists() and segundo.exists()


def test_carpeta_de_destino_propia(tmp_path):
    settings = _base_con_mensajes(tmp_path)
    otra = tmp_path / "copias_externas"
    destino = respaldar(settings.db_path, otra, ahora=LUNES_10_LIMA)
    assert destino.parent == otra and destino.exists()


def test_falla_si_no_hay_base(tmp_path):
    with pytest.raises(FileNotFoundError):
        respaldar(tmp_path / "no_existe.db")


def test_una_copia_que_no_pasa_la_verificacion_no_se_entrega(tmp_path, monkeypatch):
    settings = _base_con_mensajes(tmp_path)
    monkeypatch.setattr(respaldo.sqlite3, "connect", _ConexionConCopiaDanada)
    with pytest.raises(RuntimeError, match="integridad"):
        respaldar(settings.db_path, ahora=LUNES_10_LIMA)
    assert list((tmp_path / "runs" / "respaldos").iterdir()) == []


def test_cli_escribe_el_respaldo_y_avisa(tmp_path, capsys):
    settings = _base_con_mensajes(tmp_path)
    assert main(["--db", settings.db_path, "--destino", str(tmp_path / "copias")]) == 0
    assert "Respaldo escrito en" in capsys.readouterr().out
    assert len(list((tmp_path / "copias").glob("chatbot-*.db"))) == 1


def test_cli_sin_base_sale_con_error(tmp_path, capsys):
    assert main(["--db", str(tmp_path / "no_existe.db")]) == 1
    assert "no existe la base de datos" in capsys.readouterr().err
