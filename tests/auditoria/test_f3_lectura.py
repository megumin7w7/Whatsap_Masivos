"""F3 · D3: los comandos de lectura (embudo, reportes, revisión) fallan con un mensaje claro si la base no existe,
y no crean una base vacía. Marcar inscritos tampoco la crea. El respaldo tampoco: copiar una base que no existe no
tiene sentido.
"""

from __future__ import annotations

import os
from datetime import date
from pathlib import Path

import pytest
from ops.ayudas import ajustes

from chatbot.ops import funnel, reportes, respaldo, revision
from chatbot.ops.funnel import desmarcar_inscrito, embudo, marcar_inscrito
from chatbot.ops.reportes import generar
from chatbot.ops.revision import revisar
from chatbot.store import Store

DIA = date(2026, 12, 21)


@pytest.fixture(autouse=True)
def entorno_limpio(monkeypatch):
    for nombre in [n for n in os.environ if n.startswith("CHATBOT_")]:
        monkeypatch.delenv(nombre)


def _base_inexistente(tmp_path: Path) -> Path:
    return tmp_path / "carpeta-nueva" / "runs" / "chatbot.db"


def test_embudo_sin_base_falla_con_mensaje_y_no_crea_nada(tmp_path, capsys):
    db = _base_inexistente(tmp_path)
    assert funnel.main(["--db", str(db)]) == 1
    assert capsys.readouterr().err.strip() == f"error: no existe la base de datos en {db}"
    assert not (tmp_path / "carpeta-nueva").exists()


@pytest.mark.parametrize("orden", ["marcar-inscrito", "desmarcar-inscrito"])
def test_marcar_sin_base_falla_y_no_crea_la_base(tmp_path, capsys, orden):
    db = _base_inexistente(tmp_path)
    assert funnel.main(["--db", str(db), orden, "51999000001"]) == 1
    assert f"no existe la base de datos en {db}" in capsys.readouterr().err
    assert not (tmp_path / "carpeta-nueva").exists()


def test_reportes_sin_base_falla_con_mensaje_y_no_crea_nada(tmp_path, capsys):
    db = _base_inexistente(tmp_path)
    assert reportes.main(["--db", str(db), "--desde", DIA.isoformat(), "--hasta", DIA.isoformat()]) == 1
    assert capsys.readouterr().err.strip() == f"error: no existe la base de datos en {db}"
    assert not (tmp_path / "carpeta-nueva").exists()


def test_revision_sin_base_falla_con_mensaje_y_no_crea_nada(tmp_path, capsys):
    db = _base_inexistente(tmp_path)
    assert revision.main(["--db", str(db), "--dias", "1", "--hasta", DIA.isoformat()]) == 1
    assert capsys.readouterr().err.strip() == f"error: no existe la base de datos en {db}"
    assert not (tmp_path / "carpeta-nueva").exists()


def test_respaldo_sin_base_falla_con_mensaje_y_no_crea_nada(tmp_path, capsys):
    db = _base_inexistente(tmp_path)
    assert respaldo.main(["--db", str(db)]) == 1
    assert f"no existe la base de datos en {db}" in capsys.readouterr().err
    assert not (tmp_path / "carpeta-nueva").exists()


def test_funciones_de_lectura_no_crean_la_base(tmp_path):
    db = _base_inexistente(tmp_path)
    with pytest.raises(FileNotFoundError, match="no existe la base de datos en"):
        embudo(db)
    with pytest.raises(FileNotFoundError, match="no existe la base de datos en"):
        generar(db, DIA, DIA)
    with pytest.raises(FileNotFoundError, match="no existe la base de datos en"):
        revisar(db, DIA, DIA)
    with pytest.raises(FileNotFoundError, match="no existe la base de datos en"):
        marcar_inscrito(db, "51999000001")
    with pytest.raises(FileNotFoundError, match="no existe la base de datos en"):
        desmarcar_inscrito(db, "51999000001")
    assert not (tmp_path / "carpeta-nueva").exists()


def test_con_base_existente_los_comandos_siguen_funcionando(tmp_path, capsys):
    settings = ajustes(tmp_path)
    Store(settings.db_path).close()
    assert funnel.main(["--db", settings.db_path]) == 0
    assert reportes.main(["--db", settings.db_path, "--desde", DIA.isoformat(), "--hasta", DIA.isoformat()]) == 0
    assert revision.main(["--db", settings.db_path, "--dias", "1", "--hasta", DIA.isoformat()]) == 0
    assert respaldo.main(["--db", settings.db_path]) == 0
    capsys.readouterr()
