"""Embudo por anuncio y curso (fase 6).

  python -m chatbot.ops.funnel [--desde YYYY-MM-DD] [--hasta YYYY-MM-DD]
  python -m chatbot.ops.funnel marcar-inscrito CHAT_ID
  python -m chatbot.ops.funnel desmarcar-inscrito CHAT_ID

Por anuncio (titular) y curso: consultas (chats cuyo primer mensaje cae en el periodo), brochure enviado
de verdad, casos a asesor e inscritos. La inscripción se marca a mano; no hay pagos ni integración bancaria.
"""

from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from collections.abc import Sequence
from contextlib import closing
from dataclasses import dataclass
from datetime import date
from pathlib import Path

from chatbot.catalog import Catalog, CatalogError, load_catalog
from chatbot.config import load_settings, ruta_del_proyecto
from chatbot.ops import consultas
from chatbot.ops.base import (
    abrir,
    ahora_utc,
    enmascarar,
    existe_tabla,
    hora_lima,
    limites_utc,
)
from chatbot.store import to_db


@dataclass(frozen=True)
class FilaEmbudo:
    anuncio: str
    curso: str
    consultas: int
    brochure: int
    casos: int
    inscritos: int

    @property
    def tasa_inscritos(self) -> float | None:
        return self.inscritos / self.consultas if self.consultas else None


def _exigir_base(db_path: str | Path) -> None:
    """Estos comandos no crean la base: si no existe, es un error de configuración, no una base vacía."""
    if not Path(db_path).exists():
        raise FileNotFoundError(f"no existe la base de datos en {db_path}")


def embudo(
    db_path: str | Path,
    *,
    catalogo: Catalog | None = None,
    desde: date | None = None,
    hasta: date | None = None,
) -> list[FilaEmbudo]:
    """Filas del embudo, por anuncio y curso, para los chats cuyo primer mensaje cae en el periodo."""
    _exigir_base(db_path)
    inferior, superior = limites_utc(desde, hasta)
    with closing(abrir(db_path)) as conexion:  # crea ops_inscritos si hace falta
        primeros = consultas.primer_mensaje_por_chat(conexion)
        nuevos = {
            chat
            for chat, primero in primeros.items()
            if (inferior is None or primero >= inferior) and (superior is None or primero < superior)
        }
        anuncios = consultas.anuncio_por_chat(conexion)
        cursos = consultas.curso_por_chat(conexion)
        archivos = consultas.archivos_enviados_por_chat(conexion)
        con_caso = {fila["chat_id"] for fila in conexion.execute("SELECT DISTINCT chat_id FROM handoffs")}
        inscritos = {fila["chat_id"] for fila in conexion.execute("SELECT chat_id FROM ops_inscritos")}

    acumulado: dict[tuple[str, str], Counter[str]] = {}
    for chat in nuevos:
        curso_id = cursos.get(chat)
        clave = (anuncios.get(chat, consultas.SIN_ANUNCIO), consultas.nombre_curso(catalogo, curso_id))
        fila = acumulado.setdefault(clave, Counter())
        fila["consultas"] += 1
        brochure = consultas.brochure_de(catalogo, curso_id)
        if brochure is not None and brochure in archivos.get(chat, set()):
            fila["brochure"] += 1
        if chat in con_caso:
            fila["casos"] += 1
        if chat in inscritos:
            fila["inscritos"] += 1
    filas = [
        FilaEmbudo(anuncio, curso, c["consultas"], c["brochure"], c["casos"], c["inscritos"])
        for (anuncio, curso), c in acumulado.items()
    ]
    return sorted(filas, key=lambda f: (-f.consultas, f.anuncio, f.curso))


def markdown_embudo(filas: Sequence[FilaEmbudo], desde: date | None, hasta: date | None) -> str:
    periodo = "todo el historial" if desde is None and hasta is None else f"{desde or 'inicio'} a {hasta or 'hoy'}"
    lineas = [
        f"# Embudo por anuncio y curso: {periodo}",
        "",
        f"Generado: {hora_lima(ahora_utc())} (hora de Lima). Inscritos: marcados a mano con marcar-inscrito.",
        "",
        "| Anuncio | Curso | Consultas | Brochure enviado | Caso a asesor | Inscritos | Inscritos / consultas |",
        "|---|---|---|---|---|---|---|",
    ]
    for f in filas:
        tasa = "" if f.tasa_inscritos is None else f"{f.tasa_inscritos:.0%}"
        lineas.append(f"| {f.anuncio} | {f.curso} | {f.consultas} | {f.brochure} | {f.casos} | {f.inscritos} | {tasa} |")
    if filas:
        total = [sum(getattr(f, campo) for f in filas) for campo in ("consultas", "brochure", "casos", "inscritos")]
        tasa_total = f"{total[3] / total[0]:.0%}" if total[0] else ""
        lineas.append(f"| **Total** | | {total[0]} | {total[1]} | {total[2]} | {total[3]} | {tasa_total} |")
    else:
        lineas.append("| Sin datos en el periodo | | | | | | |")
    return "\n".join(lineas) + "\n"


def marcar_inscrito(db_path: str | Path, chat_id: str) -> str:
    """Marca el chat como inscrito y guarda el curso que tenía en ese momento."""
    _exigir_base(db_path)
    with closing(abrir(db_path)) as conexion:
        if not existe_tabla(conexion, "messages"):
            raise ValueError("la base del bot no tiene conversaciones todavía")
        conexion.execute("BEGIN IMMEDIATE")
        try:
            if conexion.execute("SELECT 1 FROM messages WHERE chat_id = ? LIMIT 1", (chat_id,)).fetchone() is None:
                raise ValueError(f"no hay conversaciones con el chat {chat_id}")
            previa = conexion.execute("SELECT marcado FROM ops_inscritos WHERE chat_id = ?", (chat_id,)).fetchone()
            if previa is not None:
                conexion.execute("COMMIT")
                return f"el chat {enmascarar(chat_id)} ya estaba marcado como inscrito desde {previa['marcado']}"
            estado = conexion.execute("SELECT json FROM chat_state WHERE chat_id = ?", (chat_id,)).fetchone()
            curso_id = json.loads(estado["json"]).get("course_id") if estado is not None else None
            conexion.execute(
                "INSERT INTO ops_inscritos (chat_id, curso_id, marcado) VALUES (?, ?, ?)",
                (chat_id, curso_id, to_db(ahora_utc())),
            )
            conexion.execute("COMMIT")
        except BaseException:
            conexion.execute("ROLLBACK")
            raise
    return f"chat {enmascarar(chat_id)} marcado como inscrito (curso: {curso_id or 'sin curso'})"


def desmarcar_inscrito(db_path: str | Path, chat_id: str) -> bool:
    _exigir_base(db_path)
    with closing(abrir(db_path)) as conexion:
        cursor = conexion.execute("DELETE FROM ops_inscritos WHERE chat_id = ?", (chat_id,))
        return cursor.rowcount == 1


_ORDENES = ("embudo", "marcar-inscrito", "desmarcar-inscrito")


def main(argv: Sequence[str] | None = None) -> int:
    entrada = list(sys.argv[1:] if argv is None else argv)
    if not any(token in _ORDENES for token in entrada):
        entrada = ["embudo", *entrada]  # sin orden explícita, el embudo es el valor por defecto
    parser = argparse.ArgumentParser(prog="python -m chatbot.ops.funnel", description="Embudo por anuncio y curso.")
    parser.add_argument("--db", help="ruta de la base (por defecto CHATBOT_DB_PATH o runs/chatbot.db)")
    # --db también se acepta después del subcomando; default SUPPRESS para no pisar el valor global.
    db_en_orden = argparse.ArgumentParser(add_help=False)
    db_en_orden.add_argument("--db", default=argparse.SUPPRESS, help=argparse.SUPPRESS)
    ordenes = parser.add_subparsers(dest="orden", required=True)
    emb = ordenes.add_parser("embudo", parents=[db_en_orden], help="imprime el embudo en Markdown")
    emb.add_argument("--desde", type=date.fromisoformat)
    emb.add_argument("--hasta", type=date.fromisoformat)
    emb.add_argument("--catalogo", help="ruta del catálogo de cursos")
    for nombre in ("marcar-inscrito", "desmarcar-inscrito"):
        sub = ordenes.add_parser(nombre, parents=[db_en_orden])
        sub.add_argument("chat_id", help="teléfono del chat sin '+', por ejemplo 51999999999")
    args = parser.parse_args(entrada)

    try:
        settings = load_settings(**({"db_path": args.db} if args.db else {}))
    except ValueError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    try:
        if args.orden == "embudo":
            try:
                catalogo = load_catalog(ruta_del_proyecto(args.catalogo or settings.catalog_path))
            except (CatalogError, FileNotFoundError):
                catalogo = None
            filas = embudo(settings.db_path, catalogo=catalogo, desde=args.desde, hasta=args.hasta)
            print(markdown_embudo(filas, args.desde, args.hasta))
        elif args.orden == "marcar-inscrito":
            print(marcar_inscrito(settings.db_path, args.chat_id))
        else:
            quitado = desmarcar_inscrito(settings.db_path, args.chat_id)
            print("marca quitada" if quitado else "ese chat no estaba marcado")
        return 0
    except (ValueError, FileNotFoundError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
