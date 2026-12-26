"""Piezas comunes de ops: conexión propia a la base del bot, tablas ops_*, rutas y fechas.

ops usa el mismo archivo SQLite que el Store, con su propia conexión. Crea solo tablas con
prefijo ops_. Las tablas del bot se leen; la única escritura fuera de ops_* es la marca de
salida que deja la captura del modo sombra en outbox (ver shadow.py).
"""

from __future__ import annotations

import sqlite3
from datetime import date, datetime, time as dtime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

from chatbot.store import to_db

LIMA = ZoneInfo("America/Lima")
UTC = timezone.utc
PREFIJO_SOMBRA = "sombra-"

ESQUEMA_OPS = """
CREATE TABLE IF NOT EXISTS ops_sugerencias (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    outbox_id INTEGER UNIQUE,
    chat_id TEXT NOT NULL,
    tipo TEXT NOT NULL CHECK (tipo IN ('texto', 'archivo')),
    contenido TEXT NOT NULL DEFAULT '',
    asset_key TEXT,
    reply_to TEXT,
    creado TEXT NOT NULL,
    estado TEXT NOT NULL DEFAULT 'pendiente'
        CHECK (estado IN ('pendiente', 'enviada', 'editada', 'descartada')),
    texto_enviado TEXT,
    provider_message_id TEXT,
    decidido TEXT,
    ultimo_error TEXT
);
CREATE INDEX IF NOT EXISTS ix_ops_sugerencias_estado ON ops_sugerencias (estado, id);
CREATE TABLE IF NOT EXISTS ops_correcciones (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    sugerencia_id INTEGER NOT NULL REFERENCES ops_sugerencias (id),
    chat_id TEXT NOT NULL,
    texto_original TEXT NOT NULL,
    texto_final TEXT NOT NULL,
    creado TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS ops_inscritos (
    chat_id TEXT PRIMARY KEY,
    curso_id TEXT,
    marcado TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS ops_alertas (
    clave TEXT PRIMARY KEY,
    tipo TEXT NOT NULL,
    creado TEXT NOT NULL
);
"""


def carpeta_runs(db_path: str | Path) -> Path:
    """Carpeta de salidas (runs/). Es la carpeta donde vive la base del bot."""
    texto = str(db_path)
    if texto == ":memory:":
        raise ValueError("las herramientas de ops necesitan una base en archivo, no ':memory:'")
    return Path(texto).parent


def abrir(db_path: str | Path) -> sqlite3.Connection:
    """Conexión de escritura con las tablas ops_ creadas. Usar con contextlib.closing."""
    ruta = Path(db_path)
    ruta.parent.mkdir(parents=True, exist_ok=True)
    conexion = sqlite3.connect(ruta, timeout=30, isolation_level=None)
    conexion.row_factory = sqlite3.Row
    conexion.execute("PRAGMA journal_mode=WAL")
    conexion.executescript(ESQUEMA_OPS)
    return conexion


def abrir_lectura(db_path: str | Path) -> sqlite3.Connection:
    """Conexión de solo lectura. Los reportes la usan para no tocar nada."""
    ruta = Path(db_path)
    if not ruta.exists():
        raise FileNotFoundError(f"no existe la base de datos: {ruta}")
    conexion = sqlite3.connect(f"{ruta.resolve().as_uri()}?mode=ro", uri=True, timeout=30)
    conexion.row_factory = sqlite3.Row
    return conexion


def existe_tabla(conexion: sqlite3.Connection, nombre: str) -> bool:
    fila = conexion.execute("SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = ?", (nombre,)).fetchone()
    return fila is not None


def ahora_utc() -> datetime:
    return datetime.now(UTC)


def en_lima(momento: datetime) -> datetime:
    if momento.tzinfo is None:
        raise ValueError("la fecha debe tener zona horaria")
    return momento.astimezone(LIMA)


def hora_lima(momento: datetime) -> str:
    """Texto 'AAAA-MM-DD HH:MM:SS' en hora de Lima, para los registros."""
    return en_lima(momento).strftime("%Y-%m-%d %H:%M:%S")


def inicio_dia_utc(dia: date) -> str:
    """00:00 de Lima de ese día, como texto UTC comparable con las columnas de fecha."""
    return to_db(datetime.combine(dia, dtime(0, 0), tzinfo=LIMA))


def limites_utc(desde: date | None, hasta: date | None) -> tuple[str | None, str | None]:
    """Rango por días de Lima: desde incluido, hasta incluido (se compara con el día siguiente)."""
    inferior = inicio_dia_utc(desde) if desde is not None else None
    superior = inicio_dia_utc(hasta + timedelta(days=1)) if hasta is not None else None
    return inferior, superior


def clausula_fecha(columna: str, inferior: str | None, superior: str | None) -> tuple[str, list[str]]:
    """Condición SQL para una columna de fecha UTC dentro de [inferior, superior)."""
    condiciones: list[str] = []
    parametros: list[str] = []
    if inferior is not None:
        condiciones.append(f"{columna} >= ?")
        parametros.append(inferior)
    if superior is not None:
        condiciones.append(f"{columna} < ?")
        parametros.append(superior)
    return (" AND ".join(condiciones) or "1 = 1"), parametros


def enmascarar(chat_id: str) -> str:
    """Para registros de texto: solo los últimos 4 dígitos del chat."""
    return "***" + chat_id[-4:] if len(chat_id) > 4 else "***"
