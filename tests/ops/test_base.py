"""Piezas comunes de ops: conexiones, rutas, fechas de Lima y tablas propias."""

from __future__ import annotations

import sqlite3
from contextlib import closing
from datetime import date, datetime, timezone

import pytest

from chatbot.ops.base import (
    abrir,
    abrir_lectura,
    carpeta_runs,
    clausula_fecha,
    en_lima,
    enmascarar,
    existe_tabla,
    hora_lima,
    limites_utc,
)
from chatbot.store import from_db

UTC = timezone.utc


def test_enmascarar_deja_los_ultimos_cuatro_digitos():
    assert enmascarar("51999000001") == "***0001"
    assert enmascarar("123") == "***"


def test_fechas_en_hora_de_lima():
    momento = datetime(2026, 12, 21, 15, 0, tzinfo=UTC)  # 10:00 en Lima (UTC-5, sin horario de verano)
    assert hora_lima(momento) == "2026-12-21 10:00:00"
    with pytest.raises(ValueError, match="zona horaria"):
        en_lima(datetime(2026, 12, 21, 10, 0))


def test_limites_de_un_dia_de_lima():
    inferior, superior = limites_utc(date(2026, 12, 21), date(2026, 12, 21))
    assert hora_lima(from_db(inferior)) == "2026-12-21 00:00:00"
    assert hora_lima(from_db(superior)) == "2026-12-22 00:00:00"
    assert limites_utc(None, None) == (None, None)


def test_clausula_de_fechas():
    assert clausula_fecha("creado", None, None) == ("1 = 1", [])
    assert clausula_fecha("creado", "a", "b") == ("creado >= ? AND creado < ?", ["a", "b"])
    assert clausula_fecha("creado", "a", None) == ("creado >= ?", ["a"])


def test_carpeta_de_salidas_es_la_de_la_base(tmp_path):
    assert carpeta_runs(tmp_path / "runs" / "chatbot.db") == tmp_path / "runs"
    with pytest.raises(ValueError, match=":memory:"):
        carpeta_runs(":memory:")


def test_abrir_crea_solo_las_tablas_de_ops(tmp_path):
    ruta = tmp_path / "runs" / "chatbot.db"
    with closing(abrir(ruta)) as conexion:
        for tabla in ("ops_sugerencias", "ops_correcciones", "ops_inscritos", "ops_alertas"):
            assert existe_tabla(conexion, tabla)
        assert not existe_tabla(conexion, "messages")  # las tablas del bot las crea el Store, no ops
    with closing(abrir(ruta)) as conexion:  # segunda apertura: IF NOT EXISTS, no falla
        assert existe_tabla(conexion, "ops_alertas")


def test_la_lectura_no_puede_escribir(tmp_path):
    with pytest.raises(FileNotFoundError):
        abrir_lectura(tmp_path / "no_existe.db")
    ruta = tmp_path / "runs" / "chatbot.db"
    with closing(abrir(ruta)):
        pass
    with closing(abrir_lectura(ruta)) as conexion:
        with pytest.raises(sqlite3.OperationalError):
            conexion.execute("CREATE TABLE intruso (x INTEGER)")
