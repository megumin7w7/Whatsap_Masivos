"""K2 · La carpeta de materiales por defecto sale de paths.ruta("materiales") (chatbot/materiales.py).

Antes, SettingsMateriales.carpeta era la cadena relativa "materiales", que resuelve contra la carpeta de trabajo.
Ahora `carpeta` es una propiedad: raíz del proyecto (CHATBOT_RAIZ) + materiales/, calculada al usarla. Se calcula
al usarla y no al importar, porque test_f2_admin cambia CHATBOT_RAIZ después del import.
"""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

from chatbot.materiales import AJUSTES, SettingsMateriales, ruta_de_material

REPO = Path(__file__).resolve().parents[2]
MATERIAL = "brochure-curso-a"  # materiales/brochure-curso-a.pdf existe en el repositorio


def test_carpeta_por_defecto_es_absoluta_y_sale_de_la_raiz(tmp_path, monkeypatch):
    raiz = tmp_path / "proyecto"
    raiz.mkdir()
    otra = tmp_path / "otra"
    otra.mkdir()
    monkeypatch.setenv("CHATBOT_RAIZ", str(raiz))
    monkeypatch.chdir(otra)
    assert SettingsMateriales().carpeta == str(raiz.resolve() / "materiales")
    assert AJUSTES.carpeta == str(raiz.resolve() / "materiales")
    assert Path(SettingsMateriales().carpeta).is_absolute()


def test_carpeta_explicita_se_respeta_tal_cual():
    assert SettingsMateriales(carpeta_explicita="/srv/materiales").carpeta == "/srv/materiales"


def test_desde_otra_carpeta_con_chatbot_raiz_apuntando_al_repo(tmp_path):
    otra = tmp_path / "otra"
    otra.mkdir()
    entorno = {nombre: valor for nombre, valor in os.environ.items() if not nombre.startswith("CHATBOT_")}
    entorno["PYTHONPATH"] = str(REPO / "src")
    entorno["PYTHONIOENCODING"] = "utf-8"
    entorno["CHATBOT_RAIZ"] = str(REPO)
    codigo = (
        "from pathlib import Path\n"
        "from chatbot.materiales import AJUSTES, ruta_de_material\n"
        "print(AJUSTES.carpeta)\n"
        f"print(ruta_de_material({MATERIAL!r}, Path(AJUSTES.carpeta), rol='brochure'))\n"
    )
    resultado = subprocess.run(
        [sys.executable, "-c", codigo],
        cwd=otra,
        env=entorno,
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=120,
        check=False,
    )
    assert resultado.returncode == 0, resultado.stderr
    carpeta, archivo = resultado.stdout.splitlines()[:2]
    assert Path(carpeta) == REPO / "materiales"
    assert Path(archivo) == REPO / "materiales" / f"{MATERIAL}.pdf"


def test_desde_otra_carpeta_en_proceso_encuentra_el_material_del_repo(tmp_path, monkeypatch):
    otra = tmp_path / "otra"
    otra.mkdir()
    monkeypatch.setenv("CHATBOT_RAIZ", str(REPO))
    monkeypatch.chdir(otra)
    encontrado = ruta_de_material(MATERIAL, Path(AJUSTES.carpeta), rol="brochure")
    assert encontrado == REPO / "materiales" / f"{MATERIAL}.pdf"
