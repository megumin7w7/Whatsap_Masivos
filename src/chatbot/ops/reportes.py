"""Reporte de la mañana (fase 5).

  python -m chatbot.ops.reportes --desde YYYY-MM-DD --hasta YYYY-MM-DD

Escribe un Markdown en runs/ con: conversaciones, casos a asesor por motivo, mensajes sin respuesta,
envíos fallidos, mensajes que no se entendieron (los más frecuentes) y conteo por curso. Solo lee la
base (conexión de solo lectura); no envía nada. Sin fechas, cubre el día anterior en hora de Lima.
"""

from __future__ import annotations

import argparse
import sys
from collections import Counter
from collections.abc import Sequence
from contextlib import closing
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from pathlib import Path

from chatbot.catalog import Catalog, CatalogError, load_catalog, normalize
from chatbot.config import load_settings, ruta_del_proyecto
from chatbot.ops import consultas
from chatbot.ops.base import (
    abrir_lectura,
    ahora_utc,
    carpeta_runs,
    en_lima,
    enmascarar,
    hora_lima,
    limites_utc,
)
from chatbot.ops.shadow import MetricasSombra, metricas_sombra
from chatbot.store import from_db

TOP_NO_ENTENDIDOS = 10
LARGO_MENSAJE = 80


@dataclass(frozen=True)
class Reporte:
    desde: date
    hasta: date
    generado: datetime
    conversaciones: int
    mensajes: int
    sin_procesar: int
    silencio: int
    casos_por_motivo: tuple[tuple[str, int], ...]
    fallidos: tuple[tuple[int, str, str, str, str], ...]  # id, chat (enmascarado), tipo, error, creado
    no_entendidos: int
    frecuentes: tuple[tuple[str, int], ...]
    por_curso: tuple[tuple[str, int], ...]
    sombra: MetricasSombra

    @property
    def casos(self) -> int:
        return sum(n for _, n in self.casos_por_motivo)

    @property
    def sin_respuesta(self) -> int:
        return self.sin_procesar + self.silencio


def _resumir(texto: str) -> str:
    return " ".join(normalize(texto).split())[:LARGO_MENSAJE]


def _exigir_base(db_path: str | Path) -> None:
    """Este comando no crea la base: si no existe, es un error de configuración, no una base vacía."""
    if not Path(db_path).exists():
        raise FileNotFoundError(f"no existe la base de datos en {db_path}")


def generar(
    db_path: str | Path,
    desde: date,
    hasta: date,
    *,
    catalogo: Catalog | None = None,
    ahora: datetime | None = None,
    marcas: tuple[str, ...] | None = None,
) -> Reporte:
    """Lee la base y arma el reporte del periodo [desde, hasta] (días de Lima, ambos incluidos).

    marcas: textos con que el bot dice 'no entendí' (por defecto, los del banco de frases vigente).
    """
    if hasta < desde:
        raise ValueError("--hasta no puede ser anterior a --desde")
    _exigir_base(db_path)
    inferior, superior = limites_utc(desde, hasta)
    marcas = consultas.marcas_no_entendido() if marcas is None else marcas
    with closing(abrir_lectura(db_path)) as conexion:
        resumen = consultas.resumen_mensajes(conexion, inferior, superior)
        motivos = consultas.casos_por_motivo(conexion, inferior, superior)
        fallidos = consultas.envios_fallidos(conexion, inferior, superior)
        lotes = consultas.lotes_no_entendidos(conexion, inferior, superior, marcas)
        chats = consultas.chats_del_periodo(conexion, inferior, superior)
        curso_de = consultas.curso_por_chat(conexion)
        sombra = metricas_sombra(conexion, inferior, superior)

    frecuentes: Counter[str] = Counter()
    no_entendidos = 0
    for lote in lotes:
        for texto in lote.textos:
            no_entendidos += 1
            frecuentes[_resumir(texto)] += 1

    por_curso: Counter[str] = Counter()
    for chat in chats:
        por_curso[consultas.nombre_curso(catalogo, curso_de.get(chat))] += 1

    return Reporte(
        desde=desde,
        hasta=hasta,
        generado=ahora or ahora_utc(),
        conversaciones=resumen["conversaciones"],
        mensajes=resumen["mensajes"],
        sin_procesar=resumen["sin_procesar"],
        silencio=resumen["silencio"],
        casos_por_motivo=tuple(motivos),
        fallidos=tuple(
            (int(f["id"]), enmascarar(f["chat_id"]), f["kind"], f["last_error"] or "", hora_lima(from_db(f["created_at"])))
            for f in fallidos
        ),
        no_entendidos=no_entendidos,
        frecuentes=tuple(frecuentes.most_common(TOP_NO_ENTENDIDOS)),
        por_curso=tuple(sorted(por_curso.items(), key=lambda par: (-par[1], par[0]))),
        sombra=sombra,
    )


def _celda(texto: object) -> str:
    return str(texto).replace("|", "\\|").replace("\n", " ").strip()


def _tabla(encabezados: Sequence[str], filas: Sequence[Sequence[object]]) -> list[str]:
    if not filas:
        return ["Sin datos en el periodo.", ""]
    lineas = [
        "| " + " | ".join(encabezados) + " |",
        "|" + "|".join("---" for _ in encabezados) + "|",
    ]
    lineas += ["| " + " | ".join(_celda(c) for c in fila) + " |" for fila in filas]
    return lineas + [""]


def markdown(reporte: Reporte) -> str:
    periodo = f"{reporte.desde.isoformat()} a {reporte.hasta.isoformat()}"
    sombra = reporte.sombra
    lineas = [
        f"# Reporte del chatbot: {periodo}",
        "",
        f"Generado: {hora_lima(reporte.generado)} (hora de Lima). Datos de la base del bot, solo lectura.",
        "",
        "## Resumen",
        "",
        "| Medida | Valor |",
        "|---|---|",
        f"| Conversaciones | {reporte.conversaciones} |",
        f"| Mensajes recibidos | {reporte.mensajes} |",
        f"| Casos a asesor | {reporte.casos} |",
        f"| Mensajes sin respuesta del bot | {reporte.sin_respuesta} (sin procesar: {reporte.sin_procesar}; chat en pausa: {reporte.silencio}) |",
        f"| Envíos fallidos | {len(reporte.fallidos)} |",
        f"| Mensajes que no se entendieron | {reporte.no_entendidos} |",
        "",
        "## Casos a asesor por motivo",
        "",
        *_tabla(["Motivo", "Casos"], reporte.casos_por_motivo),
        "## Envíos fallidos",
        "",
        *_tabla(["Id", "Chat", "Tipo", "Último error", "Creado"], reporte.fallidos),
        "## Mensajes que no se entendieron (los más frecuentes)",
        "",
        *_tabla(["Mensaje (normalizado)", "Veces"], reporte.frecuentes),
        "## Conversaciones por curso",
        "",
        *_tabla(["Curso", "Conversaciones"], reporte.por_curso),
    ]
    if sombra.total:
        porcentaje = "sin decisiones" if sombra.porcentaje_sin_cambios is None else f"{sombra.porcentaje_sin_cambios:.1%}"
        lineas += [
            "## Modo sombra",
            "",
            (
                f"Sugerencias: {sombra.total} (pendientes {sombra.pendientes}). Enviadas sin cambios: {sombra.enviadas}; "
                f"editadas: {sombra.editadas}; descartadas: {sombra.descartadas}."
            ),
            "",
            (
                f"Porcentaje sin cambios: {porcentaje}. Conversaciones decididas: {sombra.conversaciones}. "
                f"Control: {'cumple' if sombra.cumple_control else 'no cumple (o aún no hay 200 conversaciones)'}."
            ),
            "",
        ]
    return "\n".join(lineas).rstrip() + "\n"


def escribir(reporte: Reporte, carpeta: str | Path) -> Path:
    """Guarda el Markdown en runs/ con el periodo en el nombre."""
    destino_dir = Path(carpeta)
    destino_dir.mkdir(parents=True, exist_ok=True)
    destino = destino_dir / f"reporte-{reporte.desde.isoformat()}_a_{reporte.hasta.isoformat()}.md"
    destino.write_text(markdown(reporte), encoding="utf-8")
    return destino


def _ayer_en_lima() -> date:
    return en_lima(ahora_utc()).date() - timedelta(days=1)


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m chatbot.ops.reportes", description="Reporte de la mañana en runs/.")
    parser.add_argument("--desde", type=date.fromisoformat, help="YYYY-MM-DD (por defecto, el día anterior)")
    parser.add_argument("--hasta", type=date.fromisoformat, help="YYYY-MM-DD, incluido (por defecto, el día anterior)")
    parser.add_argument("--db", help="ruta de la base (por defecto CHATBOT_DB_PATH o runs/chatbot.db)")
    parser.add_argument("--catalogo", help="ruta del catálogo de cursos (por defecto CHATBOT_CATALOG_PATH)")
    args = parser.parse_args(argv)

    try:
        settings = load_settings(**({"db_path": args.db} if args.db else {}))
    except ValueError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    hasta = args.hasta or _ayer_en_lima()
    desde = args.desde or hasta
    try:
        catalogo = load_catalog(ruta_del_proyecto(args.catalogo or settings.catalog_path))
    except (CatalogError, FileNotFoundError):
        catalogo = None  # sin catálogo, el reporte muestra el id del curso
    try:
        marcas = consultas.marcas_no_entendido(settings.frases_path)
        reporte = generar(settings.db_path, desde, hasta, catalogo=catalogo, marcas=marcas)
    except (ValueError, FileNotFoundError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    destino = escribir(reporte, carpeta_runs(settings.db_path))
    print(f"Reporte escrito en {destino}")
    print(f"Conversaciones: {reporte.conversaciones}. Casos a asesor: {reporte.casos}. "
          f"Envíos fallidos: {len(reporte.fallidos)}. No entendidos: {reporte.no_entendidos}.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
