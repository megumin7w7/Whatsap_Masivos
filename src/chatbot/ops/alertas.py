"""Alertas sin notificaciones externas (fase 5).

  python -m chatbot.ops.alertas [--minutos-cola 15] [--minutos-silencio 180]

Revisa: envíos fallidos, cola atascada (pendientes viejos que no salen), mensajes de clientes sin procesar desde
hace más de 10 minutos o fallidos, apagado activo y silencio dentro del horario de atención (sin mensajes de
clientes). Cada incidente se escribe una sola vez en runs/alertas.log. Las claves de apagado y silencio llevan la
hora: una nueva activación en otra hora vuelve a avisar (H-07).
Sale con código 1 si hubo alertas nuevas, para que un programador de tareas lo pueda usar.
"""

from __future__ import annotations

import argparse
import sqlite3
import sys
from collections.abc import Sequence
from contextlib import closing
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path

from chatbot import rules
from chatbot.config import Settings, load_settings
from chatbot.ops.base import LIMA, abrir, ahora_utc, carpeta_runs, en_lima, enmascarar, hora_lima
from chatbot.ops.guards import apagado_activo
from chatbot.store import from_db, to_db


MINUTOS_MENSAJE_PENDIENTE = 10  # un mensaje de cliente sin procesar más de estos minutos es una alerta (H-07)


@dataclass(frozen=True)
class Alerta:
    tipo: str
    clave: str  # identifica el incidente; no se repite en runs/alertas.log
    mensaje: str


def revisar(
    db_path: str | Path,
    settings: Settings,
    *,
    ahora: datetime | None = None,
    minutos_cola: int = 15,
    minutos_silencio: int = 180,
    minutos_mensaje: int = MINUTOS_MENSAJE_PENDIENTE,
    environ: dict[str, str] | None = None,
) -> list[Alerta]:
    """Devuelve solo las alertas nuevas y las escribe en runs/alertas.log."""
    momento = ahora or ahora_utc()
    runs = carpeta_runs(db_path)
    detectadas: list[Alerta] = []
    apagado = apagado_activo(runs, environ)
    with closing(abrir(db_path)) as conexion:
        for fila in conexion.execute("SELECT id, chat_id, last_error FROM outbox WHERE status = 'failed' ORDER BY id"):
            detectadas.append(
                Alerta(
                    "envio_fallido",
                    f"fallido:{fila['id']}",
                    f"Envío fallido {fila['id']} para el chat {enmascarar(fila['chat_id'])}: {fila['last_error']}",
                )
            )

        if apagado:
            # La clave lleva la hora: cada activación en una hora distinta vuelve a avisar (H-07).
            detectadas.append(Alerta("apagado", f"apagado:{hora_lima(momento)[:13]}", "El apagado está activo: no sale ningún envío."))
        else:
            limite = to_db(momento - timedelta(minutes=minutos_cola))
            fila = conexion.execute(
                "SELECT COUNT(*) AS n, MIN(created_at) AS mas_viejo FROM outbox WHERE status = 'pending' AND created_at < ?",
                (limite,),
            ).fetchone()
            if fila["n"]:
                detectadas.append(
                    Alerta(
                        "cola_atascada",
                        f"atascada:{hora_lima(momento)[:13]}",
                        f"{fila['n']} envío(s) pendiente(s) desde hace más de {minutos_cola} min; el más viejo es de "
                        f"{hora_lima(from_db(fila['mas_viejo']))}. Revisar que el envío o la captura del modo sombra estén corriendo.",
                    )
                )

        detectadas.extend(_mensajes_con_problema(conexion, momento, minutos_mensaje))

        if rules.en_horario(momento, settings):
            apertura_local = datetime.combine(en_lima(momento).date(), settings.business_open, tzinfo=LIMA)
            referencia = apertura_local.astimezone(momento.tzinfo)
            ultimo = conexion.execute("SELECT MAX(received_at) AS ultimo FROM messages").fetchone()["ultimo"]
            if ultimo:
                referencia = max(referencia, from_db(ultimo))
            if momento - referencia >= timedelta(minutes=minutos_silencio):
                detectadas.append(
                    Alerta(
                        "silencio",
                        f"silencio:{hora_lima(momento)[:13]}",
                        f"Sin mensajes de clientes desde {hora_lima(referencia)} dentro del horario de atención. "
                        "Revisar el webhook de Meta.",
                    )
                )

        nuevas: list[Alerta] = []
        for alerta in detectadas:
            cursor = conexion.execute(
                "INSERT OR IGNORE INTO ops_alertas (clave, tipo, creado) VALUES (?, ?, ?)",
                (alerta.clave, alerta.tipo, to_db(momento)),
            )
            if cursor.rowcount == 1:
                nuevas.append(alerta)

    if nuevas:
        runs.mkdir(parents=True, exist_ok=True)
        with open(runs / "alertas.log", "a", encoding="utf-8") as registro:
            for alerta in nuevas:
                registro.write(f"{hora_lima(momento)} [{alerta.tipo}] {alerta.mensaje}\n")
    return nuevas


def _mensajes_con_problema(conexion: sqlite3.Connection, momento: datetime, minutos: int) -> list[Alerta]:
    """Mensajes de clientes sin procesar desde hace más de `minutos`, y mensajes fallidos (H-07).

    Sin la columna messages.estado (una base anterior a ella) no hay nada que revisar.
    """
    columnas = {fila["name"] for fila in conexion.execute("PRAGMA table_info(messages)")}
    if "estado" not in columnas:
        return []
    alertas: list[Alerta] = []
    limite = to_db(momento - timedelta(minutes=minutos))
    sin_procesar = conexion.execute(
        "SELECT external_id, chat_id, received_at FROM messages WHERE estado = 'pendiente' AND received_at < ? "
        "ORDER BY received_at",
        (limite,),
    ).fetchall()
    for fila in sin_procesar:
        alertas.append(
            Alerta(
                "mensaje_pendiente",
                f"pendiente:{fila['external_id']}",
                f"Mensaje del chat {enmascarar(fila['chat_id'])} recibido a las {hora_lima(from_db(fila['received_at']))} "
                f"sigue sin procesar después de {minutos} min. Revisar que el bot esté corriendo.",
            )
        )
    fallidos = conexion.execute(
        "SELECT external_id, chat_id FROM messages WHERE estado = 'fallido' ORDER BY received_at"
    ).fetchall()
    for fila in fallidos:
        alertas.append(
            Alerta(
                "mensaje_fallido",
                f"mensaje_fallido:{fila['external_id']}",
                f"Mensaje del chat {enmascarar(fila['chat_id'])} quedó marcado como fallido: el bot no lo procesó. "
                "Revisar el registro del bot.",
            )
        )
    return alertas


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m chatbot.ops.alertas", description="Alertas en runs/alertas.log.")
    parser.add_argument("--db", help="ruta de la base (por defecto CHATBOT_DB_PATH o runs/chatbot.db)")
    parser.add_argument("--minutos-cola", type=int, default=15)
    parser.add_argument("--minutos-silencio", type=int, default=180)
    args = parser.parse_args(argv)

    settings = load_settings(**({"db_path": args.db} if args.db else {}))
    if not Path(settings.db_path).exists():
        print(f"error: no existe la base de datos: {settings.db_path}", file=sys.stderr)
        return 1
    nuevas = revisar(settings.db_path, settings, minutos_cola=args.minutos_cola, minutos_silencio=args.minutos_silencio)
    for alerta in nuevas:
        print(f"[{alerta.tipo}] {alerta.mensaje}")
    print(f"Alertas nuevas: {len(nuevas)}")
    return 1 if nuevas else 0


if __name__ == "__main__":
    raise SystemExit(main())
