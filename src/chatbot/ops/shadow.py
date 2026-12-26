"""Modo sombra (fase 4).

El pipeline decide y deja cada respuesta en outbox como pendiente. Como OutboxRunner solo llama a
los remitentes en modo live, CapturaSombra toma esas filas y las registra en ops_sugerencias a través
de ShadowTextSender / ShadowFileSender. Esos remitentes no llaman a Meta: guardan la respuesta propuesta
y devuelven un id "sombra-N". La fila de outbox queda marcada como enviada con ese id, así al pasar a
live no sale nada que no haya pasado por la captura.

Un asesor revisa con listar_pendientes y actúa: aprobar envía con el remitente real; editar envía el
texto corregido y registra la corrección; descartar no envía nada. Solo ColaSombra guarda los remitentes
reales, porque ahí, y solo ahí, sale un mensaje. Aprobar y editar envían únicamente con CHATBOT_MODE=live,
con el apagado inactivo; en shadow, off o con el apagado activo, la sugerencia sigue pendiente (H-04).

Métrica de control (fase 4): porcentaje de sugerencias enviadas sin cambios sobre las decididas
(enviadas + editadas + descartadas). Meta 90 % con 200 conversaciones (ASSUMPTION, ver docs/FASE4_6.md).
"""

from __future__ import annotations

import argparse
import asyncio
import importlib
import json
import sys
from collections.abc import Sequence
from contextlib import closing
from dataclasses import dataclass
from datetime import date, datetime
from typing import Any, Callable

from chatbot.config import Settings, load_settings
from chatbot.contracts import OutboundFile, OutboundText, SendError
from chatbot.meta.config import load_meta_config
from chatbot.ops.base import (
    PREFIJO_SOMBRA,
    abrir,
    abrir_lectura,
    ahora_utc,
    carpeta_runs,
    clausula_fecha,
    existe_tabla,
    hora_lima,
    limites_utc,
)
from chatbot.ops.guards import Guardia
from chatbot.store import Store, from_db, to_db

# ASSUMPTION (fase 4): meta de control de la sombra. Se confirma con Luis (ver docs/FASE4_6.md).
META_SIN_CAMBIOS = 0.90
MUESTRA_CONVERSACIONES = 200
MENSAJE_SIN_REMITENTE = "no hay remitentes reales configurados; use --remitentes modulo:funcion"


class ApagadoActivo(RuntimeError):
    """El apagado está activo: ningún envío sale mientras dure."""


class SugerenciaInexistente(LookupError):
    """No existe una sugerencia con ese id."""


class SugerenciaYaAtendida(ValueError):
    """La sugerencia ya fue aprobada, editada o descartada."""


class RemitenteNoConfigurado(RuntimeError):
    """Hace falta un remitente real para aprobar o editar y no se pasó."""


class ModoNoLive(RuntimeError):
    """El modo no es live: aprobar y editar no envían nada y la sugerencia sigue pendiente."""


MENSAJE_MODO_NO_LIVE = (
    "no se envía: el modo es {modo}. Aprobar y editar solo envían con CHATBOT_MODE=live; "
    "la sugerencia sigue pendiente"
)


@dataclass(frozen=True)
class Sugerencia:
    id: int
    chat_id: str
    tipo: str  # "texto" | "archivo"
    contenido: str  # texto, o pie de foto del archivo
    asset_key: str | None
    reply_to: str | None
    creado: datetime
    estado: str  # pendiente | enviada | editada | descartada
    texto_enviado: str | None
    provider_message_id: str | None
    ultimo_error: str | None


@dataclass(frozen=True)
class MetricasSombra:
    total: int
    pendientes: int
    enviadas: int
    editadas: int
    descartadas: int
    conversaciones: int
    porcentaje_sin_cambios: float | None
    cumple_control: bool


def _desde_fila(fila: Any) -> Sugerencia:
    return Sugerencia(
        id=int(fila["id"]),
        chat_id=fila["chat_id"],
        tipo=fila["tipo"],
        contenido=fila["contenido"],
        asset_key=fila["asset_key"],
        reply_to=fila["reply_to"],
        creado=from_db(fila["creado"]),
        estado=fila["estado"],
        texto_enviado=fila["texto_enviado"],
        provider_message_id=fila["provider_message_id"],
        ultimo_error=fila["ultimo_error"],
    )


def _cargar(conexion: Any, sugerencia_id: int) -> Sugerencia:
    fila = conexion.execute("SELECT * FROM ops_sugerencias WHERE id = ?", (sugerencia_id,)).fetchone()
    if fila is None:
        raise SugerenciaInexistente(f"no existe la sugerencia {sugerencia_id}")
    return _desde_fila(fila)


def _exigir_pendiente(sugerencia: Sugerencia) -> None:
    if sugerencia.estado != "pendiente":
        raise SugerenciaYaAtendida(f"la sugerencia {sugerencia.id} ya está {sugerencia.estado}")


class ColaSombra:
    """Sugerencias en ops_sugerencias y las acciones del asesor. Guarda los remitentes reales."""

    def __init__(
        self,
        settings: Settings,
        *,
        text_sender: Any = None,
        file_sender: Any = None,
        uploader: Any = None,
        clock: Callable[[], datetime] | None = None,
        guardia: Guardia | None = None,
    ) -> None:
        self.modo = settings.mode
        self._db = settings.db_path
        self._runs = carpeta_runs(settings.db_path)
        self._text = text_sender
        self._file = file_sender
        self._uploader = uploader
        self._clock = clock or ahora_utc
        self._guardia = guardia or Guardia(self._runs)

    # --- captura: lo llama CapturaSombra; no envía nada ---------------------------------
    def registrar_texto(self, msg: OutboundText, *, creado: datetime | None = None, outbox_id: int | None = None) -> int:
        return self._insertar("texto", msg.chat_id, msg.body, None, msg.reply_to, creado, outbox_id)

    def registrar_archivo(self, msg: OutboundFile, *, creado: datetime | None = None, outbox_id: int | None = None) -> int:
        return self._insertar("archivo", msg.chat_id, msg.caption, msg.asset_key, msg.reply_to, creado, outbox_id)

    def _insertar(
        self,
        tipo: str,
        chat_id: str,
        contenido: str,
        asset_key: str | None,
        reply_to: str | None,
        creado: datetime | None,
        outbox_id: int | None,
    ) -> int:
        marca = to_db(creado if creado is not None else self._clock())
        with closing(abrir(self._db)) as conexion:
            conexion.execute("BEGIN IMMEDIATE")
            try:
                if outbox_id is not None:
                    previa = conexion.execute("SELECT id FROM ops_sugerencias WHERE outbox_id = ?", (outbox_id,)).fetchone()
                    if previa is not None:  # ya capturada antes de un corte: no se duplica
                        conexion.execute("COMMIT")
                        return int(previa["id"])
                cursor = conexion.execute(
                    "INSERT INTO ops_sugerencias (outbox_id, chat_id, tipo, contenido, asset_key, reply_to, creado) "
                    "VALUES (?, ?, ?, ?, ?, ?, ?)",
                    (outbox_id, chat_id, tipo, contenido, asset_key, reply_to, marca),
                )
                conexion.execute("COMMIT")
            except BaseException:
                conexion.execute("ROLLBACK")
                raise
            return int(cursor.lastrowid)

    # --- consultas del asesor ----------------------------------------------------------
    def listar_pendientes(self) -> list[Sugerencia]:
        with closing(abrir(self._db)) as conexion:
            filas = conexion.execute("SELECT * FROM ops_sugerencias WHERE estado = 'pendiente' ORDER BY id").fetchall()
        return [_desde_fila(fila) for fila in filas]

    def ver(self, sugerencia_id: int) -> Sugerencia:
        with closing(abrir(self._db)) as conexion:
            return _cargar(conexion, sugerencia_id)

    # --- acciones del asesor -----------------------------------------------------------
    def aprobar(self, sugerencia_id: int) -> Sugerencia:
        """Envía la respuesta tal como se propuso."""
        sugerencia, _ = self._decidir(sugerencia_id, corregido=None)
        return sugerencia

    def editar(self, sugerencia_id: int, nuevo_texto: str) -> Sugerencia:
        """Envía el texto corregido y registra la corrección. Si no cambia nada, cuenta como aprobada."""
        sugerencia, correccion = self._decidir(sugerencia_id, corregido=nuevo_texto)
        if correccion is not None:
            self._anotar_correccion(correccion)
        return sugerencia

    def descartar(self, sugerencia_id: int) -> Sugerencia:
        """Marca la respuesta como descartada. No se envía nada."""
        with closing(abrir(self._db)) as conexion:
            conexion.execute("BEGIN IMMEDIATE")
            try:
                actual = _cargar(conexion, sugerencia_id)
                _exigir_pendiente(actual)
                conexion.execute(
                    "UPDATE ops_sugerencias SET estado = 'descartada', decidido = ? WHERE id = ?",
                    (to_db(self._clock()), sugerencia_id),
                )
                conexion.execute("COMMIT")
            except BaseException:
                conexion.execute("ROLLBACK")
                raise
            return _cargar(conexion, sugerencia_id)

    def _decidir(self, sugerencia_id: int, corregido: str | None) -> tuple[Sugerencia, dict[str, str] | None]:
        # La transacción se abre antes de enviar: así dos asesores no pueden enviar la misma sugerencia.
        # Si el envío falla, se deshace y la sugerencia sigue pendiente.
        with closing(abrir(self._db)) as conexion:
            conexion.execute("BEGIN IMMEDIATE")
            enviando = False
            try:
                actual = _cargar(conexion, sugerencia_id)
                _exigir_pendiente(actual)
                texto = actual.contenido
                estado = "enviada"
                if corregido is not None:
                    if actual.tipo != "texto":
                        raise ValueError("solo se corrige un texto; los archivos se aprueban o se descartan")
                    texto = corregido.strip()
                    if not texto:
                        raise ValueError("el texto corregido no puede quedar vacío")
                    estado = "enviada" if texto == actual.contenido else "editada"
                enviando = True
                proveedor = self._enviar(actual, texto)
                enviando = False
                marca = to_db(self._clock())
                conexion.execute(
                    "UPDATE ops_sugerencias SET estado = ?, texto_enviado = ?, provider_message_id = ?, "
                    "decidido = ?, ultimo_error = NULL WHERE id = ?",
                    (estado, texto, proveedor, marca, sugerencia_id),
                )
                correccion = None
                if estado == "editada":
                    conexion.execute(
                        "INSERT INTO ops_correcciones (sugerencia_id, chat_id, texto_original, texto_final, creado) "
                        "VALUES (?, ?, ?, ?, ?)",
                        (sugerencia_id, actual.chat_id, actual.contenido, texto, marca),
                    )
                    correccion = {
                        "fecha": hora_lima(self._clock()),
                        "sugerencia_id": str(sugerencia_id),
                        "chat_id": actual.chat_id,
                        "original": actual.contenido,
                        "final": texto,
                    }
                conexion.execute("COMMIT")
            except BaseException as exc:
                conexion.execute("ROLLBACK")
                if enviando and isinstance(exc, Exception):
                    conexion.execute(
                        "UPDATE ops_sugerencias SET ultimo_error = ? WHERE id = ?",
                        (f"{type(exc).__name__}: {exc}", sugerencia_id),
                    )
                raise
            final = _cargar(conexion, sugerencia_id)
        return final, correccion

    def _enviar(self, sugerencia: Sugerencia, texto: str) -> str:
        # Antes de llamar al remitente real (H-04): apagado inactivo y modo live. Si no se cumple, nada sale
        # y la sugerencia queda pendiente; no se marca como fallida.
        if self._guardia.activo():
            raise ApagadoActivo("el apagado está activo; la sugerencia sigue pendiente")
        if self.modo != "live":
            raise ModoNoLive(MENSAJE_MODO_NO_LIVE.format(modo=self.modo))
        if sugerencia.tipo == "texto":
            if self._text is None:
                raise RemitenteNoConfigurado(MENSAJE_SIN_REMITENTE)
            return str(self._text.send_text(OutboundText(sugerencia.chat_id, texto, sugerencia.reply_to)))
        if self._file is None or self._uploader is None or sugerencia.asset_key is None:
            raise RemitenteNoConfigurado(MENSAJE_SIN_REMITENTE)
        media_id = self._uploader.ensure_uploaded(sugerencia.asset_key)
        archivo = OutboundFile(sugerencia.chat_id, sugerencia.asset_key, texto, sugerencia.reply_to)
        return str(self._file.send_file(archivo, media_id))

    def _anotar_correccion(self, correccion: dict[str, str]) -> None:
        self._runs.mkdir(parents=True, exist_ok=True)
        with open(self._runs / "correcciones.jsonl", "a", encoding="utf-8") as archivo:
            archivo.write(json.dumps(correccion, ensure_ascii=False) + "\n")


class ShadowTextSender:
    """TextSender del modo sombra: registra la respuesta en vez de enviarla."""

    def __init__(self, cola: ColaSombra) -> None:
        self._cola = cola

    def send_text(self, msg: OutboundText) -> str:
        return f"{PREFIJO_SOMBRA}{self._cola.registrar_texto(msg)}"


class ShadowFileSender:
    """FileSender del modo sombra: registra el archivo propuesto en vez de enviarlo."""

    def __init__(self, cola: ColaSombra) -> None:
        self._cola = cola

    def send_file(self, msg: OutboundFile, media_id: str) -> str:
        return f"{PREFIJO_SOMBRA}{self._cola.registrar_archivo(msg)}"


class CapturaSombra:
    """Pasa las respuestas pendientes del outbox a ops_sugerencias. Solo corre con mode=shadow."""

    def __init__(self, store: Store, cola: ColaSombra, *, clock: Callable[[], datetime] | None = None, lote: int = 50) -> None:
        self._store = store
        self._cola = cola
        self._clock = clock or ahora_utc
        self._lote = lote

    def capturar(self) -> int:
        """Registra todo lo pendiente y devuelve cuántas respuestas se capturaron."""
        if self._cola.modo != "shadow":
            raise RuntimeError("la captura solo corre con mode=shadow; en live enviaría respuestas sin revisión")
        capturadas = 0
        for tipo in ("text", "file"):
            while True:
                pendientes = self._store.due_outbox(tipo, self._clock(), limit=self._lote)
                if not pendientes:
                    break
                for item in pendientes:
                    if tipo == "text":
                        sid = self._cola.registrar_texto(
                            OutboundText(item.chat_id, str(item.payload["body"]), item.reply_to),
                            creado=item.created_at,
                            outbox_id=item.id,
                        )
                    else:
                        archivo = OutboundFile(
                            item.chat_id,
                            str(item.payload["asset_key"]),
                            str(item.payload.get("caption", "")),
                            item.reply_to,
                        )
                        sid = self._cola.registrar_archivo(archivo, creado=item.created_at, outbox_id=item.id)
                    self._store.mark_sent(item.id, f"{PREFIJO_SOMBRA}{sid}", self._clock())
                    capturadas += 1
        return capturadas

    async def bucle(self, intervalo: float = 2.0) -> None:
        """Corre capturar() cada `intervalo` segundos hasta que la tarea se cancele."""
        while True:
            await asyncio.to_thread(self.capturar)
            await asyncio.sleep(intervalo)


def metricas_sombra(
    conexion: Any,
    inferior: str | None = None,
    superior: str | None = None,
    *,
    meta: float = META_SIN_CAMBIOS,
    muestra: int = MUESTRA_CONVERSACIONES,
) -> MetricasSombra:
    """Métrica de control sobre las sugerencias creadas en [inferior, superior) (texto UTC)."""
    if not existe_tabla(conexion, "ops_sugerencias"):
        return MetricasSombra(0, 0, 0, 0, 0, 0, None, False)
    condicion, parametros = clausula_fecha("creado", inferior, superior)
    conteo = {
        fila["estado"]: int(fila["n"])
        for fila in conexion.execute(
            f"SELECT estado, COUNT(*) AS n FROM ops_sugerencias WHERE {condicion} GROUP BY estado", parametros
        )
    }
    conversaciones = int(
        conexion.execute(
            "SELECT COUNT(DISTINCT chat_id) FROM ops_sugerencias "
            f"WHERE estado IN ('enviada', 'editada', 'descartada') AND {condicion}",
            parametros,
        ).fetchone()[0]
    )
    enviadas = conteo.get("enviada", 0)
    editadas = conteo.get("editada", 0)
    descartadas = conteo.get("descartada", 0)
    decididas = enviadas + editadas + descartadas
    porcentaje = enviadas / decididas if decididas else None
    cumple = porcentaje is not None and porcentaje >= meta and conversaciones >= muestra
    return MetricasSombra(
        total=sum(conteo.values()),
        pendientes=conteo.get("pendiente", 0),
        enviadas=enviadas,
        editadas=editadas,
        descartadas=descartadas,
        conversaciones=conversaciones,
        porcentaje_sin_cambios=porcentaje,
        cumple_control=cumple,
    )


def leer_metricas(db_path: str, desde: date | None = None, hasta: date | None = None) -> MetricasSombra:
    """Métrica de control leída de la base, por días de Lima. Sin fechas, toda la historia."""
    inferior, superior = limites_utc(desde, hasta)
    with closing(abrir_lectura(db_path)) as conexion:
        return metricas_sombra(conexion, inferior, superior)


def _imprimir_sugerencia(sugerencia: Sugerencia) -> None:
    cuerpo = sugerencia.contenido if sugerencia.tipo == "texto" else f"[archivo {sugerencia.asset_key}] {sugerencia.contenido}"
    cuerpo = " ".join(cuerpo.split())[:120]
    print(f"{sugerencia.id:>5}  {hora_lima(sugerencia.creado)}  {sugerencia.tipo:<7} {sugerencia.estado:<10} {sugerencia.chat_id}  {cuerpo}")


def _cargar_remitentes(spec: str | None) -> tuple[Any, Any, Any]:
    """--remitentes modulo:funcion. La función devuelve (texto, archivo, subidor) reales."""
    if not spec:
        return None, None, None
    modulo, _, funcion = spec.partition(":")
    if not modulo or not funcion:
        raise ValueError("--remitentes debe tener la forma modulo:funcion")
    fabrica = getattr(importlib.import_module(modulo), funcion)
    texto, archivo, subidor = fabrica()
    return texto, archivo, subidor


def _remitentes_para_envio(settings: Settings, spec: str | None) -> tuple[Any, Any, Any]:
    """Remitentes reales para aprobar o editar. Solo se cargan en live y con credenciales de Meta (H-04).

    En shadow, off o sin --remitentes devuelve (None, None, None): ColaSombra rechaza el envío sin llamar a nada.
    """
    if not spec or settings.mode != "live":
        return None, None, None
    faltan = load_meta_config().faltantes()
    if faltan:
        raise RemitenteNoConfigurado(
            "no se envía: faltan " + ", ".join(faltan) + ". Configúralas en el entorno antes de aprobar o editar."
        )
    return _cargar_remitentes(spec)


def _opciones_comunes() -> argparse.ArgumentParser:
    """--db va antes o después del subcomando. SUPPRESS evita que el subcomando borre el valor del padre."""
    comun = argparse.ArgumentParser(add_help=False)
    comun.add_argument(
        "--db", default=argparse.SUPPRESS, help="ruta de la base (por defecto CHATBOT_DB_PATH o runs/chatbot.db)"
    )
    return comun


def main(argv: Sequence[str] | None = None) -> int:
    comun = _opciones_comunes()
    parser = argparse.ArgumentParser(
        prog="python -m chatbot.ops.shadow",
        description="Modo sombra: revisión de respuestas antes de enviarlas.",
        parents=[comun],
    )
    ordenes = parser.add_subparsers(dest="orden", required=True)
    captura = ordenes.add_parser("capturar", parents=[comun], help="pasa las respuestas pendientes a la cola de revisión")
    captura.add_argument("--cada", type=float, help="repite la captura cada N segundos")
    ordenes.add_parser("listar", parents=[comun], help="lista las sugerencias pendientes")
    for nombre in ("aprobar", "editar", "descartar"):
        sub = ordenes.add_parser(nombre, parents=[comun], help=f"{nombre} una sugerencia")
        sub.add_argument("id", type=int)
        if nombre == "editar":
            sub.add_argument("texto", help="texto corregido")
        if nombre != "descartar":
            sub.add_argument("--remitentes", help="modulo:funcion que devuelve (texto, archivo, subidor) reales")
    metricas = ordenes.add_parser("metricas", parents=[comun], help="porcentaje de sugerencias enviadas sin cambios")
    metricas.add_argument("--desde", type=date.fromisoformat)
    metricas.add_argument("--hasta", type=date.fromisoformat)
    args = parser.parse_args(argv)

    db = getattr(args, "db", None)
    settings = load_settings(**({"db_path": db} if db else {}))
    try:
        if args.orden == "metricas":
            m = leer_metricas(settings.db_path, args.desde, args.hasta)
            porcentaje = "sin decisiones" if m.porcentaje_sin_cambios is None else f"{m.porcentaje_sin_cambios:.1%}"
            print(f"Sugerencias: {m.total} (pendientes {m.pendientes}). Enviadas sin cambios: {m.enviadas}; "
                  f"editadas: {m.editadas}; descartadas: {m.descartadas}.")
            print(f"Conversaciones decididas: {m.conversaciones}. Porcentaje sin cambios: {porcentaje}.")
            print(f"Control (meta {META_SIN_CAMBIOS:.0%} con {MUESTRA_CONVERSACIONES} conversaciones): "
                  f"{'CUMPLE' if m.cumple_control else 'NO CUMPLE'}")
            return 0

        if args.orden == "capturar":
            if settings.mode != "shadow":
                print("capturar solo corre con CHATBOT_MODE=shadow", file=sys.stderr)
                return 1
            store = Store(settings.db_path)
            try:
                captura = CapturaSombra(store, ColaSombra(settings))
                if args.cada:
                    asyncio.run(captura.bucle(args.cada))
                    return 0
                print(f"Respuestas capturadas: {captura.capturar()}")
            finally:
                store.close()
            return 0

        if args.orden == "listar":
            cola = ColaSombra(settings)
            pendientes = cola.listar_pendientes()
            for sugerencia in pendientes:
                _imprimir_sugerencia(sugerencia)
            print(f"Pendientes: {len(pendientes)}")
            return 0

        texto, archivo, subidor = _remitentes_para_envio(settings, getattr(args, "remitentes", None))
        cola = ColaSombra(settings, text_sender=texto, file_sender=archivo, uploader=subidor)
        if args.orden == "aprobar":
            _imprimir_sugerencia(cola.aprobar(args.id))
        elif args.orden == "editar":
            _imprimir_sugerencia(cola.editar(args.id, args.texto))
        else:
            _imprimir_sugerencia(cola.descartar(args.id))
        return 0
    except (
        ApagadoActivo,
        ModoNoLive,
        SugerenciaInexistente,
        SugerenciaYaAtendida,
        RemitenteNoConfigurado,
        ValueError,
        SendError,
        FileNotFoundError,
        ImportError,
        AttributeError,
    ) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
