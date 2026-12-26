"""Demo de consola: escribe como cliente y ve lo que respondería el bot. Sin red ni WhatsApp.

Uso (desde la raíz del repo):
  PYTHONPATH=src .venv/bin/python -m chatbot.demo --catalogo config/cursos.demo.json
  PYTHONPATH=src .venv/bin/python -m chatbot.demo --de-prueba
  printf 'hola\\n/salir\\n' | PYTHONPATH=src .venv/bin/python -m chatbot.demo --de-prueba

Recorrido con config/cursos.demo.json (datos de PRUEBA, no se usa con clientes):
  hola / /referido curso-a / quiero información / quiero hablar con un asesor / /estado

Sin --catalogo ni --de-prueba usa config/cursos.json. Ese archivo no tiene fichas aprobadas, así que el
bot deriva a un asesor en vez de dar datos de cursos. --de-prueba usa un catálogo SINTÉTICO.

La demo corre el pipeline real con CHATBOT_MODE=live y remitentes simulados (simulado=True): imprime lo
que saldría y no usa la red. El apagado (CHATBOT_APAGADO=1) sí se respeta: los envíos quedan en espera.

Comandos (empiezan con /):
  /referido TITULAR   el siguiente mensaje llega desde un anuncio con ese titular
  /hora HH:MM         fija la hora de Lima de hoy; /hora real vuelve al reloj real
  /pausar             un asesor toma el chat: el bot calla
  /reanudar           el bot vuelve a responder en este chat
  /nuevo              otro cliente (otro chat)
  /estado             muestra el estado del chat actual
  /ayuda              muestra esta lista
  /salir              termina
"""

from __future__ import annotations

import argparse
import asyncio
import json
import re
import sys
import tempfile
from dataclasses import dataclass, field, replace
from datetime import datetime
from pathlib import Path
from typing import TextIO
from zoneinfo import ZoneInfo

from chatbot.bot import Bot, RemitenteSimulado, SubidorSimulado, build_bot
from chatbot.config import Settings, load_settings
from chatbot.contracts import InboundMessage, MessageKind, Referral
from chatbot.rules import en_horario
from chatbot.simulator import CATALOGO_SINTETICO

ZONA_LIMA = ZoneInfo("America/Lima")
CHAT_INICIAL = "51999000001"  # número de prueba; no corresponde a un cliente real
_HORA = re.compile(r"^([01]?\d|2[0-3]):([0-5]\d)$")


@dataclass
class _Sesion:
    bot: Bot
    remitente: RemitenteSimulado
    salida: TextIO
    chat: str = CHAT_INICIAL
    clientes: int = 1
    secuencia: int = 0  # identificador único de cada mensaje de la demo
    referido: str | None = None  # titular del anuncio para el siguiente mensaje
    casos_vistos: set[int] = field(default_factory=set)


def _escribir(sesion: _Sesion, texto: str) -> None:
    print(texto, file=sesion.salida, flush=True)


def _hora_de_hoy(texto: str, ahora: datetime) -> datetime | None:
    coincidencia = _HORA.match(texto.strip())
    if coincidencia is None:
        return None
    return ahora.replace(hour=int(coincidencia.group(1)), minute=int(coincidencia.group(2)), second=0, microsecond=0)


def _mostrar_casos(sesion: _Sesion) -> int:
    """Imprime los casos nuevos para asesor. Devuelve cuántos son."""
    nuevos = 0
    for caso in sesion.bot.store.handoff_rows():
        if caso["id"] in sesion.casos_vistos:
            continue
        sesion.casos_vistos.add(caso["id"])
        nuevos += 1
        _escribir(sesion, f"  [caso para asesor] chat {caso['chat_id']}: {caso['reason']} | {caso['summary']}")
    return nuevos


async def _cliente(sesion: _Sesion, texto: str) -> None:
    sesion.secuencia += 1
    ext = f"demo-{sesion.secuencia}"
    referral = Referral(headline=sesion.referido) if sesion.referido else None
    sesion.referido = None
    antes = len(sesion.remitente.textos) + len(sesion.remitente.archivos)
    _escribir(sesion, f"  cliente {sesion.chat}: {texto}")
    msg = InboundMessage(
        external_id=ext,
        chat_id=sesion.chat,
        kind=MessageKind.TEXT,
        text=texto,
        received_at=sesion.bot.reloj(),
        referral=referral,
    )
    await sesion.bot.receive(msg)
    if not await sesion.bot.esperar([ext], timeout=10.0):
        if sesion.bot.store.pending_count():
            _escribir(sesion, "  (la respuesta quedó en cola: el apagado está activo o el envío espera)")
        else:
            _escribir(sesion, "  (el bot tardó demasiado en decidir este mensaje)")
    nuevos_casos = _mostrar_casos(sesion)
    if nuevos_casos and sesion.bot.estado(sesion.chat).handoff_open:
        _escribir(sesion, "  (el bot calla en este chat hasta que un asesor lo devuelva: /reanudar)")
    enviados = len(sesion.remitente.textos) + len(sesion.remitente.archivos) - antes
    if enviados == 0 and nuevos_casos == 0:
        _escribir(sesion, "  (sin respuesta del bot: el chat está pausado o tiene un caso abierto)")


def _estado(sesion: _Sesion) -> None:
    estado = sesion.bot.estado(sesion.chat)
    ahora = sesion.bot.reloj().astimezone(ZONA_LIMA)
    _escribir(sesion, f"  chat: {sesion.chat} | hora del bot (Lima): {ahora:%d/%m %H:%M}"
                      f"{' (fijada)' if sesion.bot.reloj.fijo else ''}")
    _escribir(sesion, f"  curso: {estado.course_id or '-'} | pausado: {'sí' if estado.bot_paused else 'no'}"
                      f" | caso abierto: {'sí' if estado.handoff_open else 'no'}"
                      f" | esperando elección de curso: {'sí' if estado.awaiting_course else 'no'}"
                      f" | no entendidos seguidos: {estado.unknown_count}")


def _ayuda(sesion: _Sesion) -> None:
    _escribir(sesion, "  /referido TITULAR  siguiente mensaje desde un anuncio con ese titular")
    _escribir(sesion, "  /hora HH:MM        hora de Lima de hoy (/hora real = reloj real)")
    _escribir(sesion, "  /pausar  /reanudar un asesor toma el chat / el bot vuelve a responder")
    _escribir(sesion, "  /nuevo             otro cliente (otro chat)   /estado   /ayuda   /salir")


def _comando(sesion: _Sesion, linea: str) -> bool:
    """Ejecuta un comando. False = terminar la demo."""
    nombre, _, resto = linea.partition(" ")
    resto = resto.strip()
    if nombre == "/salir":
        return False
    if nombre == "/ayuda":
        _ayuda(sesion)
    elif nombre == "/referido":
        if resto:
            sesion.referido = resto
            _escribir(sesion, f"  (el siguiente mensaje llega desde el anuncio «{resto}»)")
        else:
            _escribir(sesion, "  Uso: /referido TITULAR_DEL_ANUNCIO")
    elif nombre == "/hora":
        if resto == "real":
            sesion.bot.reloj.real()
            _escribir(sesion, "  (reloj real)")
        else:
            instante = _hora_de_hoy(resto, datetime.now(ZONA_LIMA))
            if instante is None:
                _escribir(sesion, "  Uso: /hora HH:MM (hora de Lima) o /hora real")
            else:
                sesion.bot.reloj.fijar(instante)
                _escribir(sesion, f"  (hora fijada: {instante:%d/%m %H:%M} Lima)")
    elif nombre == "/pausar":
        sesion.bot.pausar(sesion.chat)
        _escribir(sesion, "  (un asesor tomó el chat: el bot calla)")
    elif nombre == "/reanudar":
        cerrados = sesion.bot.reanudar(sesion.chat)
        _escribir(sesion, f"  (el chat vuelve al bot; casos cerrados: {cerrados})")
    elif nombre == "/nuevo":
        sesion.clientes += 1
        sesion.chat = f"51999{sesion.clientes:06d}"
        sesion.referido = None
        _escribir(sesion, f"  (nuevo cliente: chat {sesion.chat})")
    elif nombre == "/estado":
        _estado(sesion)
    else:
        _escribir(sesion, f"  Comando no conocido: {nombre}. Escribe /ayuda.")
    return True


async def _correr(sesion: _Sesion, entrada: TextIO) -> None:
    await sesion.bot.start()
    try:
        while True:
            linea = await asyncio.to_thread(entrada.readline)
            if linea == "":  # fin de la entrada
                break
            texto = linea.strip()
            if not texto:
                continue
            if texto.startswith("/"):
                if not _comando(sesion, texto):
                    break
                continue
            await _cliente(sesion, texto)
    finally:
        await sesion.bot.stop()


def _configuracion(args: argparse.Namespace, temporal: Path) -> Settings:
    cambios: dict[str, object] = {"mode": "live", "debounce_seconds": 0.2, "max_hold_seconds": 1.0}
    if args.de_prueba:
        ruta = temporal / "catalogo-sintetico.json"
        ruta.write_text(json.dumps(CATALOGO_SINTETICO, ensure_ascii=False, indent=2), encoding="utf-8")
        cambios["catalog_path"] = str(ruta)
    elif args.catalogo:
        cambios["catalog_path"] = args.catalogo
    if args.modelos:
        cambios["models_dir"] = args.modelos
    cambios["db_path"] = args.db if args.db else str(temporal / "demo.db")
    return replace(load_settings(), **cambios)


def _argumentos(argv: list[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="python -m chatbot.demo",
        description="Demo de consola del bot (sin red). Lee los mensajes del cliente desde stdin.",
    )
    parser.add_argument("--de-prueba", action="store_true", help="usa un catálogo SINTÉTICO de prueba")
    parser.add_argument("--catalogo", help="archivo de catálogo (por defecto config/cursos.json)")
    parser.add_argument("--modelos", help="carpeta de modelos (por defecto models/)")
    parser.add_argument("--db", help="base de datos SQLite (por defecto temporal, se borra al salir)")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None, *, entrada: TextIO | None = None, salida: TextIO | None = None) -> int:
    args = _argumentos(argv)
    entrada = sys.stdin if entrada is None else entrada
    salida = sys.stdout if salida is None else salida
    with tempfile.TemporaryDirectory(prefix="chatbot-demo-") as temporal:
        print("Preparando el bot (la primera vez entrena el modelo; tarda unos segundos)...", file=salida, flush=True)
        try:
            cfg = _configuracion(args, Path(temporal))
            remitente = RemitenteSimulado(salida)
            bot = build_bot(cfg, text_sender=remitente, file_sender=remitente, uploader=SubidorSimulado(), simulado=True)
        except (ValueError, OSError) as exc:
            print(f"No se pudo arrancar el bot: {exc}", file=salida)
            return 2
        sesion = _Sesion(bot=bot, remitente=remitente, salida=salida)
        try:
            _escribir(sesion, "Demo del bot de WhatsApp (consola, sin red).")
            _escribir(sesion, f"Chat de prueba: {sesion.chat}. Escribe como cliente. /ayuda para comandos, /salir para terminar.")
            if args.de_prueba:
                _escribir(sesion, "Catálogo SINTÉTICO de prueba: no son datos del centro.")
            _escribir(sesion, "Demo: nada sale a WhatsApp. Los textos y archivos que ves son de prueba.")
            dentro = en_horario(bot.reloj(), bot.settings)
            _escribir(
                sesion,
                f"Hora del bot (Lima): {bot.reloj().astimezone(ZONA_LIMA):%d/%m %H:%M}, "
                f"{'dentro' if dentro else 'fuera'} de horario. Con /hora HH:MM cambias la hora de prueba.",
            )
            if bot.apagado_activo():
                _escribir(sesion, "Apagado activo (CHATBOT_APAGADO): los envíos quedan en espera.")
            aprobados = len(bot.catalog.approved_courses())
            if aprobados:
                _escribir(sesion, f"Fichas aprobadas: {aprobados}.")
            else:
                _escribir(sesion, "Ninguna ficha aprobada: el bot deriva a un asesor en vez de dar datos de cursos.")
            asyncio.run(_correr(sesion, entrada))
            _escribir(sesion, f"Fin. Envíos: {len(remitente.textos)} textos y {len(remitente.archivos)} archivos. "
                              f"Casos para asesor: {len(bot.store.handoff_rows())}.")
            return 0
        except KeyboardInterrupt:
            return 130
        finally:
            bot.close()


if __name__ == "__main__":
    sys.exit(main())
