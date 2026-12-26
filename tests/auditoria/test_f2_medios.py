"""H-13: un archivo de materiales/ es un archivo regular dentro de la carpeta. Los enlaces simbólicos se rechazan
(también los que apuntan a un archivo dentro de la carpeta) y la ruta real debe quedar dentro de materiales/.

Antes del arreglo, file_for seguía el enlace (is_file) y subía el archivo al que apuntaba (Probe C11).
"""

from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path

import pytest

from chatbot.contracts import SendError
from chatbot.meta import media as media_mod
from chatbot.meta.media import AJUSTES_DE_ENVIO, FORMATOS, MediaRegistry
from chatbot.store import Store

INICIO = datetime(2026, 12, 21, 15, 0, tzinfo=timezone.utc)


class SubidasFalsas:
    def __init__(self) -> None:
        self.llamadas: list[str] = []

    def upload(self, path: Path, mime_type: str) -> str:
        self.llamadas.append(path.name)
        return "900000000000001"


@pytest.fixture
def store():
    almacen = Store(":memory:")
    yield almacen
    almacen.close()


@pytest.fixture
def materiales(tmp_path: Path) -> Path:
    carpeta = tmp_path / "materiales"
    carpeta.mkdir()
    (carpeta / "brochure-excel.pdf").write_bytes(b"%PDF-1.4 ejemplo")
    return carpeta


def _registro(store, carpeta: Path, cliente: SubidasFalsas | None = None) -> MediaRegistry:
    return MediaRegistry(store, cliente or SubidasFalsas(), carpeta, lambda: INICIO)


def test_enlace_a_un_archivo_fuera_de_la_carpeta_se_rechaza_y_no_sube_nada(tmp_path, store, materiales):
    fuera = tmp_path / "fuera.pdf"
    fuera.write_bytes(b"%PDF-1.4 fuera de materiales")
    (materiales / "brochure-x.pdf").symlink_to(fuera)
    cliente = SubidasFalsas()
    with pytest.raises(SendError, match="enlace") as error:
        _registro(store, materiales, cliente).ensure_uploaded("brochure-x")
    assert error.value.retryable is False
    assert cliente.llamadas == []


def test_enlace_a_un_archivo_dentro_de_la_carpeta_tambien_se_rechaza(materiales, store):
    (materiales / "real.pdf").write_bytes(b"%PDF-1.4 real")
    (materiales / "brochure-y.pdf").symlink_to(materiales / "real.pdf")
    with pytest.raises(SendError, match="enlace") as error:
        _registro(store, materiales).file_for("brochure-y")
    assert error.value.retryable is False


def test_extension_en_mayusculas_se_rechaza_con_mensaje_claro(materiales, store):
    (materiales / "brochure-w.PDF").write_bytes(b"%PDF-1.4 w")
    with pytest.raises(SendError, match="minúsculas") as error:
        _registro(store, materiales).file_for("brochure-w")
    assert error.value.retryable is False


def test_formato_no_soportado_sigue_siendo_definitivo(materiales, store):
    (materiales / "brochure-x.exe").write_bytes(b"MZ")
    with pytest.raises(SendError, match="formato no soportado") as error:
        _registro(store, materiales).file_for("brochure-x")
    assert error.value.retryable is False


def test_archivo_regular_sigue_funcionando(materiales, store):
    cliente = SubidasFalsas()
    media_id = _registro(store, materiales, cliente).ensure_uploaded("brochure-excel")
    assert media_id == "900000000000001"
    assert cliente.llamadas == ["brochure-excel.pdf"]


def test_ajustes_de_envio_aceptan_todos_los_formatos():
    assert set(AJUSTES_DE_ENVIO.extensiones_brochure) == set(FORMATOS)
    assert set(AJUSTES_DE_ENVIO.extensiones_video) == set(FORMATOS)


def test_limite_de_tamano_sigue_aplicando(materiales, store, monkeypatch):
    monkeypatch.setitem(media_mod.TAMANO_MAXIMO_BYTES, "document", 5)
    with pytest.raises(SendError, match="tamaño máximo") as error:
        _registro(store, materiales).ensure_uploaded("brochure-excel")
    assert error.value.retryable is False
