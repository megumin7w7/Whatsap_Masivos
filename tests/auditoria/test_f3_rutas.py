"""F3 · D2 y D5: las rutas por defecto salen de chatbot.paths (CHATBOT_RAIZ o el repositorio), no de la carpeta
desde la que se ejecuta el comando.

Los comandos corren en una carpeta ajena («otra», como /tmp) con CHATBOT_RAIZ apuntando a la raíz de prueba.
Cada carpeta tiene su propia base con un anuncio distinto: si un comando abre la base equivocada, el anuncio
impostor aparece en la salida o el archivo se escribe en la carpeta ajena.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

from fakes import FICHA
from ops.ayudas import LUNES_10_LIMA, lote, recibir

from chatbot.config import Settings, load_settings, ruta_del_proyecto
from chatbot.paths import ruta
from chatbot.store import Store

REPO = Path(__file__).resolve().parents[2]
FECHA = "2026-12-21"  # día de los mensajes sembrados (lunes, 10:00 en Lima)


def _entorno(raiz: Path) -> dict[str, str]:
    """Entorno del subproceso: sin variables CHATBOT_ de la máquina, con el código del repositorio."""
    entorno = {nombre: valor for nombre, valor in os.environ.items() if not nombre.startswith("CHATBOT_")}
    entorno["PYTHONPATH"] = str(REPO / "src")
    entorno["PYTHONIOENCODING"] = "utf-8"
    entorno["CHATBOT_RAIZ"] = str(raiz)
    return entorno


def _correr(argumentos: list[str], cwd: Path, raiz: Path) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, *argumentos],
        cwd=cwd,
        env=_entorno(raiz),
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=120,
        check=False,
    )


def _catalogo(nombre: str) -> dict:
    return {
        "cursos": [
            {
                "id": "excel-raiz",
                "nombre": nombre,
                "alias": ["excel raiz"],
                "ficha": dict(FICHA),
                "promociones": [],
                "archivos": {"brochure": "brochure-excel"},
                "aprobado": True,
            }
        ]
    }


def _sembrar(carpeta: Path, anuncio: str, nombre_curso: str | None) -> None:
    """Base con una consulta de un anuncio. Con nombre_curso, también catálogo y banco de frases en config/."""
    if nombre_curso is not None:
        (carpeta / "config").mkdir(parents=True, exist_ok=True)
        (carpeta / "config" / "cursos.json").write_text(
            json.dumps(_catalogo(nombre_curso), ensure_ascii=False), encoding="utf-8"
        )
        shutil.copy(REPO / "config" / "frases.json", carpeta / "config" / "frases.json")
    (carpeta / "runs").mkdir(parents=True, exist_ok=True)
    store = Store(carpeta / "runs" / "chatbot.db")
    mensaje = recibir(store, "wamid.1", "51999000001", "hola", headline=anuncio)
    lote(store, "51999000001", [mensaje], ahora=LUNES_10_LIMA, outcome="ok", textos=("hola",), curso="excel-raiz")
    store.close()


def _mundo(tmp_path: Path) -> tuple[Path, Path]:
    """raiz/ es la raíz del proyecto de prueba; otra/ es una carpeta ajena con su propia base («impostora»)."""
    raiz = tmp_path / "raiz"
    otra = tmp_path / "otra"
    _sembrar(raiz, anuncio="Anuncio de la raiz", nombre_curso="Excel de la raíz")
    _sembrar(otra, anuncio="Anuncio impostor", nombre_curso=None)
    return raiz, otra


def test_valores_por_defecto_salen_de_la_raiz_y_no_del_directorio_de_trabajo(tmp_path):
    raiz, otra = _mundo(tmp_path)
    codigo = (
        "import json; from chatbot.config import load_settings; s = load_settings({}); "
        "print(json.dumps({c: getattr(s, c) for c in ('db_path', 'catalog_path', 'frases_path', 'faq_path', "
        "'entrenamiento_path', 'models_dir')}))"
    )
    resultado = _correr(["-c", codigo], otra, raiz)
    assert resultado.returncode == 0, resultado.stderr
    r = raiz.resolve()
    assert json.loads(resultado.stdout) == {
        "db_path": str(r / "runs" / "chatbot.db"),
        "catalog_path": str(r / "config" / "cursos.json"),
        "frases_path": str(r / "config" / "frases.json"),
        "faq_path": str(r / "data" / "faq.json"),
        "entrenamiento_path": str(r / "data" / "entrenamiento" / "intenciones.csv"),
        "models_dir": str(r / "models"),
    }


def test_los_defaults_del_proceso_salen_de_paths_ruta():
    settings = Settings()
    assert settings.db_path == str(ruta("runs", "chatbot.db"))
    assert settings.catalog_path == str(ruta("config", "cursos.json"))
    assert settings.frases_path == str(ruta("config", "frases.json"))
    assert settings.models_dir == str(ruta("models"))


def test_ruta_del_proyecto_sigue_chatbot_raiz(tmp_path, monkeypatch):
    monkeypatch.setenv("CHATBOT_RAIZ", str(tmp_path))
    assert ruta_del_proyecto("config/cursos.json") == tmp_path.resolve() / "config" / "cursos.json"
    absoluta = tmp_path / "en-otro-lado" / "c.json"
    assert ruta_del_proyecto(absoluta) == absoluta


def test_funnel_abre_la_base_y_el_catalogo_de_la_raiz_desde_otra_carpeta(tmp_path):
    raiz, otra = _mundo(tmp_path)
    resultado = _correr(["-m", "chatbot.ops.funnel"], otra, raiz)
    assert resultado.returncode == 0, resultado.stderr
    assert "Anuncio de la raiz" in resultado.stdout
    assert "Excel de la raíz" in resultado.stdout  # nombre que sale del catálogo de la raíz
    assert "impostor" not in resultado.stdout


def test_reportes_y_revision_escriben_en_runs_de_la_raiz(tmp_path):
    raiz, otra = _mundo(tmp_path)
    reportes = _correr(["-m", "chatbot.ops.reportes", "--desde", FECHA, "--hasta", FECHA], otra, raiz)
    revision = _correr(["-m", "chatbot.ops.revision", "--dias", "1", "--hasta", FECHA], otra, raiz)
    assert reportes.returncode == 0, reportes.stderr
    assert revision.returncode == 0, revision.stderr
    assert (raiz / "runs" / f"reporte-{FECHA}_a_{FECHA}.md").exists()
    assert (raiz / "runs" / f"revision-semanal-{FECHA}.md").exists()
    assert not list((otra / "runs").glob("*.md"))


def test_respaldo_escribe_en_runs_de_la_raiz(tmp_path):
    raiz, otra = _mundo(tmp_path)
    resultado = _correr(["-m", "chatbot.ops.respaldo"], otra, raiz)
    assert resultado.returncode == 0, resultado.stderr
    assert list((raiz / "runs" / "respaldos").glob("chatbot-*.db"))
    assert not (otra / "runs" / "respaldos").exists()


def test_db_relativa_de_la_configuracion_cuelga_de_la_raiz(tmp_path, monkeypatch):
    monkeypatch.setenv("CHATBOT_RAIZ", str(tmp_path))
    assert load_settings({"CHATBOT_DB_PATH": "runs/otra.db"}).db_path == str(tmp_path.resolve() / "runs" / "otra.db")
    assert load_settings({"CHATBOT_DB_PATH": ":memory:"}).db_path == ":memory:"
