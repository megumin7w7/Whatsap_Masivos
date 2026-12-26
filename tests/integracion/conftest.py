"""Fixtures de integración: bots armados con build_bot, BD en memoria, envíos registrados y reloj fijo.

El modelo de intenciones se entrena una sola vez por sesión (calibración + entrenamiento, unos segundos).
"""

from __future__ import annotations

import json
import os
from collections.abc import Callable, Iterator
from datetime import datetime
from pathlib import Path
from typing import Any

import pytest

from chatbot.bot import Bot, RemitenteSimulado, SubidorSimulado, build_bot
from chatbot.config import Settings
from fakes import CATALOGO_PRUEBA, EN_HORARIO_UTC, make_settings

CREDENCIALES_META = {
    "CHATBOT_META_APP_SECRET": "secreto-de-prueba",
    "CHATBOT_META_VERIFY_TOKEN": "verificar-de-prueba",
    "CHATBOT_META_ACCESS_TOKEN": "acceso-de-prueba",
    "CHATBOT_META_PHONE_NUMBER_ID": "111111111111111",
}


@pytest.fixture(scope="session")
def modelos(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """Carpeta de modelos de la sesión. El primer bot que la use entrena y guarda el modelo."""
    return tmp_path_factory.mktemp("modelos")


@pytest.fixture(scope="session")
def catalogo_json(tmp_path_factory: pytest.TempPathFactory) -> Path:
    ruta = tmp_path_factory.mktemp("catalogo") / "cursos.json"
    ruta.write_text(json.dumps(CATALOGO_PRUEBA, ensure_ascii=False), encoding="utf-8")
    return ruta


@pytest.fixture
def entorno_limpio(monkeypatch: pytest.MonkeyPatch) -> pytest.MonkeyPatch:
    """Quita de este proceso todas las variables CHATBOT_* del equipo."""
    for nombre in [n for n in os.environ if n.startswith("CHATBOT_")]:
        monkeypatch.delenv(nombre, raising=False)
    return monkeypatch


@pytest.fixture
def entorno_meta(entorno_limpio: pytest.MonkeyPatch, tmp_path: Path) -> pytest.MonkeyPatch:
    """Entorno limpio con las cuatro credenciales de prueba y la carpeta de materiales dentro de tmp_path."""
    for nombre, valor in CREDENCIALES_META.items():
        entorno_limpio.setenv(nombre, valor)
    entorno_limpio.setenv("CHATBOT_META_MATERIALES_DIR", str(tmp_path / "materiales"))
    return entorno_limpio


@pytest.fixture
def ajustes_archivo(tmp_path: Path, modelos: Path, catalogo_json: Path) -> Callable[..., Settings]:
    """Fábrica de Settings con la base en archivo tmp_path/runs/chatbot.db, así runs/ también queda en tmp_path."""

    def fabrica(**ajustes: Any) -> Settings:
        base: dict[str, Any] = dict(
            db_path=str(tmp_path / "runs" / "chatbot.db"),
            models_dir=str(modelos),
            catalog_path=str(catalogo_json),
            mode="shadow",
        )
        base.update(ajustes)
        return make_settings(**base)

    return fabrica


@pytest.fixture
def armar(modelos: Path, catalogo_json: Path) -> Iterator[Callable[..., tuple[Bot, RemitenteSimulado]]]:
    """Fábrica de bots de prueba. Devuelve (bot, remitente): el remitente registra textos y archivos."""
    creados: list[Bot] = []

    def fabrica(*, reloj: datetime = EN_HORARIO_UTC, catalogo: Path | None = None, **ajustes: Any) -> tuple[Bot, RemitenteSimulado]:
        remitente = RemitenteSimulado(None)
        ajustes.setdefault("catalog_path", str(catalogo or catalogo_json))
        cfg = make_settings(db_path=":memory:", models_dir=str(modelos), **ajustes)
        bot = build_bot(cfg, text_sender=remitente, file_sender=remitente, uploader=SubidorSimulado(), simulado=True)
        bot.reloj.fijar(reloj)
        creados.append(bot)
        return bot, remitente

    yield fabrica
    for bot in creados:
        bot.close()
