"""Respaldo de la base (fase 5).

  python -m chatbot.ops.respaldo [--db RUTA] [--destino CARPETA]

Copia la base SQLite con la API de backup de sqlite3 a runs/respaldos/chatbot-AAAAMMDD-HHMMSS.db. Antes de
dar la copia por buena comprueba la integridad. La copia tiene datos personales (teléfonos y texto de mensajes):
se queda en el equipo y el archivo se crea con permisos solo del dueño. No borra respaldos viejos: la política
de retención la decide Luis (ver docs/FASE4_6.md).
"""

from __future__ import annotations

import argparse
import os
import sqlite3
import sys
from collections.abc import Sequence
from contextlib import closing
from datetime import datetime
from pathlib import Path

from chatbot.config import load_settings, ruta_del_proyecto
from chatbot.ops.base import ahora_utc, carpeta_runs, en_lima


def respaldar(db_path: str | Path, destino: str | Path | None = None, *, ahora: datetime | None = None) -> Path:
    """Crea la copia y devuelve su ruta. Lanza RuntimeError si la copia no pasa la verificación.

    No crea la base: si no existe, falla (una copia vacía no sirve para nada).
    """
    origen = Path(db_path)
    if not origen.exists():
        raise FileNotFoundError(f"no existe la base de datos en {origen}")
    carpeta = Path(destino) if destino is not None else carpeta_runs(db_path) / "respaldos"
    carpeta.mkdir(parents=True, exist_ok=True)

    marca = en_lima(ahora or ahora_utc()).strftime("%Y%m%d-%H%M%S")
    final = carpeta / f"chatbot-{marca}.db"
    contador = 2
    while final.exists():
        final = carpeta / f"chatbot-{marca}-{contador}.db"
        contador += 1
    temporal = final.with_suffix(".tmp")
    temporal.unlink(missing_ok=True)

    with closing(sqlite3.connect(origen, timeout=30)) as fuente, closing(sqlite3.connect(temporal)) as copia:
        fuente.backup(copia)
        copia.execute("PRAGMA journal_mode=DELETE")  # la copia queda como un solo archivo, sin WAL

    with closing(sqlite3.connect(temporal)) as verificacion:
        estado = verificacion.execute("PRAGMA integrity_check").fetchone()[0]
    if estado != "ok":
        temporal.unlink(missing_ok=True)
        raise RuntimeError(f"la copia no pasó la verificación de integridad: {estado}")

    os.chmod(temporal, 0o600)
    os.replace(temporal, final)
    return final


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m chatbot.ops.respaldo", description="Respaldo de la base SQLite.")
    parser.add_argument("--db", help="ruta de la base (por defecto CHATBOT_DB_PATH o runs/chatbot.db)")
    parser.add_argument("--destino", help="carpeta de destino (por defecto runs/respaldos; una ruta relativa cuelga de la raíz)")
    args = parser.parse_args(argv)
    try:
        settings = load_settings(**({"db_path": args.db} if args.db else {}))
        destino = respaldar(settings.db_path, ruta_del_proyecto(args.destino) if args.destino else None)
    except (ValueError, FileNotFoundError, RuntimeError, sqlite3.Error) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    print(f"Respaldo escrito en {destino}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
