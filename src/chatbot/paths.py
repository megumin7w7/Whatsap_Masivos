"""Rutas del proyecto.

Todas las rutas por defecto (base de datos, catálogo, materiales, configuración,
modelos y salidas operativas) salen de este módulo, para que los comandos
funcionen igual desde cualquier carpeta.

La raíz se toma de la variable de entorno CHATBOT_RAIZ; si no existe, es la
carpeta que contiene src/ (instalación en modo editable).
"""

from __future__ import annotations

import os
from pathlib import Path


def raiz() -> Path:
    """Carpeta raíz del proyecto."""
    env = os.environ.get("CHATBOT_RAIZ")
    if env:
        return Path(env).expanduser().resolve()
    # src/chatbot/paths.py -> parents[2] es la raíz del repositorio
    return Path(__file__).resolve().parents[2]


def ruta(*partes: str) -> Path:
    """Ruta dentro de la raíz del proyecto, por ejemplo ruta("config", "cursos.json")."""
    return raiz().joinpath(*partes)
