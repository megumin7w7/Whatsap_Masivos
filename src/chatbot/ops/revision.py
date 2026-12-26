"""Revisión semanal (fase 6).

  python -m chatbot.ops.revision [--dias 7] [--hasta YYYY-MM-DD]

Escribe en runs/ una lista de conversaciones que conviene revisar: casos a asesor, mensajes no entendidos,
envíos fallidos, respuestas descartadas por cifras no verificadas y las sugerencias del modo sombra que el
asesor corrigió o descartó. Cada chat aparece una sola vez, con todos sus motivos. Solo lee la base.

El archivo tiene números de teléfono: es para el equipo, no para compartir fuera.
"""

from __future__ import annotations

import argparse
import sys
from collections.abc import Sequence
from contextlib import closing
from dataclasses import dataclass, field
from datetime import date, timedelta
from pathlib import Path

from chatbot.config import load_settings
from chatbot.ops import consultas
from chatbot.ops.base import (
    abrir_lectura,
    ahora_utc,
    carpeta_runs,
    clausula_fecha,
    en_lima,
    existe_tabla,
    hora_lima,
    limites_utc,
)
from chatbot.store import from_db

MOTIVO_CIFRA = "cifra_no_verificada"
LARGO_RECORTE = 160


@dataclass
class Caso:
    chat_id: str
    motivos: list[str] = field(default_factory=list)


def _recorte(texto: str | None) -> str:
    limpio = " ".join((texto or "").split())
    return limpio if len(limpio) <= LARGO_RECORTE else limpio[: LARGO_RECORTE - 1] + "…"


def _exigir_base(db_path: str | Path) -> None:
    """Este comando no crea la base: si no existe, es un error de configuración, no una base vacía."""
    if not Path(db_path).exists():
        raise FileNotFoundError(f"no existe la base de datos en {db_path}")


def revisar(
    db_path: str | Path,
    desde: date,
    hasta: date,
    marcas: tuple[str, ...] | None = None,
) -> list[Caso]:
    """Conversaciones con algo que revisar en [desde, hasta], con más motivos primero."""
    if hasta < desde:
        raise ValueError("--hasta no puede ser anterior al inicio del periodo")
    _exigir_base(db_path)
    inferior, superior = limites_utc(desde, hasta)
    marcas = consultas.marcas_no_entendido() if marcas is None else marcas
    por_chat: dict[str, list[str]] = {}

    def anotar(chat_id: str, linea: str) -> None:
        por_chat.setdefault(chat_id, []).append(linea)

    with closing(abrir_lectura(db_path)) as conexion:
        condicion_h, params_h = clausula_fecha("created_at", inferior, superior)
        for fila in conexion.execute(
            f"SELECT chat_id, reason, summary, created_at FROM handoffs WHERE {condicion_h} ORDER BY id", params_h
        ):
            if fila["reason"] == consultas.MOTIVO_SIN_RESPUESTA:
                continue  # ya aparece como mensaje no entendido
            cuando = hora_lima(from_db(fila["created_at"]))
            if fila["reason"] == MOTIVO_CIFRA:
                anotar(fila["chat_id"], f"Respuesta descartada por cifras no verificadas ({cuando}): {_recorte(fila['summary'])}")
            else:
                anotar(fila["chat_id"], f"Caso a asesor, motivo {fila['reason']} ({cuando}): {_recorte(fila['summary'])}")

        for lote in consultas.lotes_no_entendidos(conexion, inferior, superior, marcas):
            cuando = hora_lima(from_db(lote.procesado))
            etiqueta = "pasó a asesor tras no entender" if lote.motivo == consultas.MOTIVO_SIN_RESPUESTA else "no entendido"
            for texto in lote.textos:
                anotar(lote.chat_id, f"{etiqueta} ({cuando}): {_recorte(texto)}")

        for fila in consultas.envios_fallidos(conexion, inferior, superior):
            cuando = hora_lima(from_db(fila["created_at"]))
            anotar(fila["chat_id"], f"Envío fallido ({cuando}, {fila['kind']}): {_recorte(fila['last_error'])}")

        if existe_tabla(conexion, "ops_sugerencias"):
            condicion_s, params_s = clausula_fecha("decidido", inferior, superior)
            for fila in conexion.execute(
                "SELECT chat_id, estado, contenido, texto_enviado FROM ops_sugerencias "
                f"WHERE estado IN ('editada', 'descartada') AND {condicion_s} ORDER BY id",
                params_s,
            ):
                if fila["estado"] == "editada":
                    anotar(
                        fila["chat_id"],
                        f"Sombra: el asesor corrigió «{_recorte(fila['contenido'])}» por «{_recorte(fila['texto_enviado'])}»",
                    )
                else:
                    anotar(fila["chat_id"], f"Sombra: el asesor descartó «{_recorte(fila['contenido'])}»")

    casos = [Caso(chat, lineas) for chat, lineas in por_chat.items()]
    return sorted(casos, key=lambda caso: (-len(caso.motivos), caso.chat_id))


def markdown(casos: Sequence[Caso], desde: date, hasta: date, generado: str) -> str:
    lineas = [
        f"# Revisión semanal: {desde.isoformat()} a {hasta.isoformat()}",
        "",
        f"Generado: {generado} (hora de Lima). Conversaciones a revisar: {len(casos)}.",
        "Cada conversación aparece una vez, con todos sus motivos. Contiene números de teléfono: uso interno.",
        "",
    ]
    if not casos:
        lineas.append("Nada que revisar en el periodo.")
    for caso in casos:
        lineas += [f"## {caso.chat_id} ({len(caso.motivos)} motivo(s))", ""]
        lineas += [f"- {motivo}" for motivo in caso.motivos]
        lineas.append("")
    return "\n".join(lineas).rstrip() + "\n"


def escribir(casos: Sequence[Caso], carpeta: str | Path, desde: date, hasta: date, generado: str) -> Path:
    destino_dir = Path(carpeta)
    destino_dir.mkdir(parents=True, exist_ok=True)
    destino = destino_dir / f"revision-semanal-{hasta.isoformat()}.md"
    destino.write_text(markdown(casos, desde, hasta, generado), encoding="utf-8")
    return destino


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m chatbot.ops.revision", description="Lista semanal de conversaciones a revisar.")
    parser.add_argument("--dias", type=int, default=7, help="días del periodo, terminando en --hasta (7 por defecto)")
    parser.add_argument("--hasta", type=date.fromisoformat, help="YYYY-MM-DD, incluido (por defecto, ayer)")
    parser.add_argument("--db", help="ruta de la base (por defecto CHATBOT_DB_PATH o runs/chatbot.db)")
    args = parser.parse_args(argv)
    if args.dias < 1:
        print("error: --dias debe ser al menos 1", file=sys.stderr)
        return 1

    try:
        settings = load_settings(**({"db_path": args.db} if args.db else {}))
    except ValueError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    hasta = args.hasta or (en_lima(ahora_utc()).date() - timedelta(days=1))
    desde = hasta - timedelta(days=args.dias - 1)
    try:
        casos = revisar(settings.db_path, desde, hasta, consultas.marcas_no_entendido(settings.frases_path))
    except (ValueError, FileNotFoundError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    destino = escribir(casos, carpeta_runs(settings.db_path), desde, hasta, hora_lima(ahora_utc()))
    print(f"Revisión escrita en {destino}. Conversaciones a revisar: {len(casos)}.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
