"""Consultas de solo lectura compartidas por reportes, revisión, embudo y alertas.

Un lote es lo que el pipeline procesó de un chat en un mismo instante: sus mensajes comparten
processed_at, y sus respuestas y casos comparten created_at con ese mismo valor. Así se agrupan
sin tocar el pipeline. Todas las fechas son texto UTC, como las guarda el Store.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from chatbot.catalog import Catalog
from chatbot.config import RUTA_FRASES_DEFECTO, cargar_frases, ruta_del_proyecto
from chatbot.ops.base import clausula_fecha, existe_tabla

MOTIVO_NO_ENTENDIDO = "mensaje_no_entendido"
MOTIVO_SIN_RESPUESTA = "sin_respuesta"
SIN_CURSO = "(sin curso)"
SIN_ANUNCIO = "(sin anuncio)"


def marcas_no_entendido(ruta_frases: str | Path | None = None) -> tuple[str, ...]:
    """Textos con los que el bot dice 'no entendí', tomados del banco de frases vigente (config/frases.json).

    ASSUMPTION: las frases las edita Luis; por eso no se copian en código. Un texto de respuesta que
    contenga una de estas marcas cuenta como mensaje no entendido.
    """
    frases = cargar_frases(ruta_del_proyecto(ruta_frases or RUTA_FRASES_DEFECTO))
    repregunta = frases.texto("repreguntar_curso", lista="").strip()  # su {lista} no se usa como marca
    return (frases.texto("aclaracion").strip(), repregunta)


@dataclass(frozen=True)
class LoteNoEntendido:
    chat_id: str
    procesado: str  # processed_at en UTC
    textos: tuple[str, ...]
    motivo: str  # mensaje_no_entendido | sin_respuesta


def lotes_no_entendidos(
    conexion: Any,
    inferior: str | None,
    superior: str | None,
    marcas: tuple[str, ...],
) -> list[LoteNoEntendido]:
    """Lotes en que el bot respondió 'no entendí' o pasó a asesor tras dos respuestas sin entender."""
    condicion_m, params_m = clausula_fecha("received_at", inferior, superior)
    textos_por_lote: dict[tuple[str, str], list[str]] = {}
    for fila in conexion.execute(
        f"SELECT chat_id, processed_at, text FROM messages WHERE processed_at IS NOT NULL AND {condicion_m} ORDER BY rowid",
        params_m,
    ):
        textos_por_lote.setdefault((fila["chat_id"], fila["processed_at"]), []).append(fila["text"])

    condicion_o, params_o = clausula_fecha("created_at", inferior, superior)
    motivos: dict[tuple[str, str], str] = {}
    for fila in conexion.execute(
        f"SELECT chat_id, created_at, payload_json FROM outbox WHERE kind = 'text' AND {condicion_o}", params_o
    ):
        cuerpo = str(json.loads(fila["payload_json"]).get("body", ""))
        if any(marca and marca in cuerpo for marca in marcas):
            motivos.setdefault((fila["chat_id"], fila["created_at"]), MOTIVO_NO_ENTENDIDO)

    condicion_h, params_h = clausula_fecha("created_at", inferior, superior)
    for fila in conexion.execute(
        f"SELECT chat_id, created_at FROM handoffs WHERE reason = ? AND {condicion_h}",
        [MOTIVO_SIN_RESPUESTA, *params_h],
    ):
        motivos.setdefault((fila["chat_id"], fila["created_at"]), MOTIVO_SIN_RESPUESTA)

    lotes: list[LoteNoEntendido] = []
    for clave, motivo in motivos.items():
        textos = tuple(texto for texto in textos_por_lote.get(clave, []) if texto and texto.strip())
        if textos:
            lotes.append(LoteNoEntendido(clave[0], clave[1], textos, motivo))
    return sorted(lotes, key=lambda lote: (lote.procesado, lote.chat_id))


def resumen_mensajes(conexion: Any, inferior: str | None, superior: str | None) -> dict[str, int]:
    condicion, params = clausula_fecha("received_at", inferior, superior)
    fila = conexion.execute(
        "SELECT COUNT(*) AS mensajes, COUNT(DISTINCT chat_id) AS conversaciones, "
        "SUM(CASE WHEN processed_at IS NULL THEN 1 ELSE 0 END) AS sin_procesar, "
        "SUM(CASE WHEN outcome = 'silencio' THEN 1 ELSE 0 END) AS silencio "
        f"FROM messages WHERE {condicion}",
        params,
    ).fetchone()
    return {
        "mensajes": int(fila["mensajes"]),
        "conversaciones": int(fila["conversaciones"]),
        "sin_procesar": int(fila["sin_procesar"] or 0),
        "silencio": int(fila["silencio"] or 0),
    }


def chats_del_periodo(conexion: Any, inferior: str | None, superior: str | None) -> set[str]:
    condicion, params = clausula_fecha("received_at", inferior, superior)
    return {fila["chat_id"] for fila in conexion.execute(f"SELECT DISTINCT chat_id FROM messages WHERE {condicion}", params)}


def casos_por_motivo(conexion: Any, inferior: str | None, superior: str | None) -> list[tuple[str, int]]:
    condicion, params = clausula_fecha("created_at", inferior, superior)
    filas = conexion.execute(
        f"SELECT reason, COUNT(*) AS n FROM handoffs WHERE {condicion} GROUP BY reason ORDER BY n DESC, reason", params
    )
    return [(fila["reason"], int(fila["n"])) for fila in filas]


def envios_fallidos(conexion: Any, inferior: str | None, superior: str | None) -> list[Any]:
    condicion, params = clausula_fecha("created_at", inferior, superior)
    return conexion.execute(
        f"SELECT id, chat_id, kind, last_error, created_at FROM outbox WHERE status = 'failed' AND {condicion} ORDER BY id",
        params,
    ).fetchall()


def curso_por_chat(conexion: Any) -> dict[str, str | None]:
    """Curso que guarda el estado de cada chat (el estado actual, no el de la fecha)."""
    return {
        fila["chat_id"]: json.loads(fila["json"]).get("course_id")
        for fila in conexion.execute("SELECT chat_id, json FROM chat_state")
    }


def primer_mensaje_por_chat(conexion: Any) -> dict[str, str]:
    return {
        fila["chat_id"]: fila["primero"]
        for fila in conexion.execute("SELECT chat_id, MIN(received_at) AS primero FROM messages GROUP BY chat_id")
    }


def anuncio_por_chat(conexion: Any) -> dict[str, str]:
    """Titular del anuncio por chat. Usa la tabla referrals si existe; si no, el titular que guarda messages.

    ASSUMPTION: referrals aún no la escribe el pipeline. Si la tabla no existe, se usa como respaldo
    messages.referral_headline (ya guardado por el Store), para no mostrar todo como "(sin anuncio)".
    """
    anuncios: dict[str, str] = {}
    if existe_tabla(conexion, "messages"):
        for fila in conexion.execute(
            "SELECT chat_id, referral_headline FROM messages WHERE referral_headline IS NOT NULL ORDER BY rowid"
        ):
            anuncios.setdefault(fila["chat_id"], fila["referral_headline"])
    if existe_tabla(conexion, "referrals"):
        for fila in conexion.execute("SELECT chat_id, headline FROM referrals WHERE headline IS NOT NULL"):
            anuncios[fila["chat_id"]] = fila["headline"]
    return anuncios


def archivos_enviados_por_chat(conexion: Any) -> dict[str, set[str]]:
    """Archivos que salieron de verdad a cada chat: envíos reales del outbox y sugerencias aprobadas.

    Las filas capturadas por el modo sombra (provider 'sombra-N') no cuentan: no llegaron al cliente.
    """
    enviados: dict[str, set[str]] = {}
    for fila in conexion.execute(
        "SELECT chat_id, payload_json FROM outbox WHERE kind = 'file' AND status = 'sent' "
        "AND (provider_message_id IS NULL OR provider_message_id NOT LIKE 'sombra-%')"
    ):
        asset = json.loads(fila["payload_json"]).get("asset_key")
        if asset:
            enviados.setdefault(fila["chat_id"], set()).add(asset)
    if existe_tabla(conexion, "ops_sugerencias"):
        for fila in conexion.execute(
            "SELECT chat_id, asset_key FROM ops_sugerencias WHERE tipo = 'archivo' AND estado IN ('enviada', 'editada')"
        ):
            if fila["asset_key"]:
                enviados.setdefault(fila["chat_id"], set()).add(fila["asset_key"])
    return enviados


def nombre_curso(catalogo: Catalog | None, curso_id: str | None) -> str:
    if curso_id is None:
        return SIN_CURSO
    if catalogo is not None:
        for curso in catalogo.all_courses():
            if curso.course_id == curso_id:
                return curso.name
    return curso_id


def brochure_de(catalogo: Catalog | None, curso_id: str | None) -> str | None:
    """Clave del brochure de un curso aprobado; None si no hay catálogo o curso."""
    if catalogo is None or curso_id is None:
        return None
    curso = catalogo.approved_by_id(curso_id)
    return curso.assets.get("brochure") if curso is not None else None
