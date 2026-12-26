"""Simulador de la fase 1: clientes sintéticos, entregas desordenadas, reinicio y verificación.

Todo corre sin red, con un catálogo sintético (aprobado solo para la prueba) y un directorio temporal.
Tiempo simulado: 1 s simulado = `scale` s reales. Las latencias se miden en segundos simulados.
La latencia de texto se mide desde que el bot decide la respuesta hasta el primer intento de envío;
el debounce es intencional y no cuenta.
"""

from __future__ import annotations

import argparse
import asyncio
import math
import random
import tempfile
import threading
import time
from collections import Counter
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Callable

from chatbot.catalog import Catalog
from chatbot.config import Settings
from chatbot.contracts import InboundMessage, MessageKind, OutboundFile, OutboundText, Referral, SendError
from chatbot.pipeline import Pipeline
from chatbot.store import Store, from_db

BASE_UTC = datetime(2026, 12, 22, 15, 0, tzinfo=timezone.utc)  # martes 10:00 en Lima: dentro de horario
FAILURE_RATE = 0.05  # fracción de intentos de envío que fallan con error retryable
HEAVY_PREFIX = "video-pesado"
HEAVY_SECONDS = 2.0  # duración simulada de la subida del video pesado
P95_LIMIT = 0.5  # segundos simulados
DELAY_LIMIT = 0.5  # segundos simulados
RESTART_TIMEOUT = 5.0  # segundos reales de espera máxima para el reinicio forzado
DRAIN_LIMIT_SIM = 120.0  # segundos simulados máximos para vaciar la cola al final
WATCH_SIM = 0.2  # intervalo del vigía del bucle de eventos (segundos simulados)
SCALE_DEFAULT = 0.1  # con escalas menores, el tiempo real de CPU del simulador pesa en los segundos simulados

# Catálogo SINTÉTICO. No son datos reales del centro; solo sirven para probar el código.
_FICHA = {
    "precio": "S/ 100 (dato de prueba)",
    "inicio": "fecha de prueba",
    "horario": "horario de prueba",
    "modalidad": "modalidad de prueba",
    "duracion": "duración de prueba",
    "certificado": "certificado de prueba",
    "requisitos": "requisitos de prueba",
}
CATALOGO_SINTETICO: dict[str, Any] = {
    "cursos": [
        {"id": "excel-basico", "nombre": "Excel básico", "alias": ["excel basico", "curso de excel"],
         "ficha": dict(_FICHA), "promociones": [{"texto": "Promoción de prueba", "vence": "2026-12-31"}],
         "archivos": {"brochure": "brochure-excel", "video": "video-curso-excel"}, "aprobado": True},
        {"id": "ingles-intermedio", "nombre": "Inglés intermedio", "alias": ["ingles intermedio", "curso de ingles"],
         "ficha": dict(_FICHA), "promociones": [],
         "archivos": {"brochure": "brochure-ingles"}, "aprobado": True},  # sin video: pedirlo da un aviso
        {"id": "gestion-proyectos", "nombre": "Gestión de proyectos", "alias": ["gestion de proyectos"],
         "ficha": dict(_FICHA), "promociones": [],
         "archivos": {"brochure": "brochure-gestion", "video": "video-pesado-gestion"}, "aprobado": True},
        {"id": "programacion-python", "nombre": "Programación en Python", "alias": ["programacion python"],
         "ficha": dict(_FICHA), "promociones": [],
         "archivos": {"brochure": "brochure-python", "video": "video-curso-python"}, "aprobado": False},
    ]
}
_CURSOS_APROBADOS = ("Excel básico", "Inglés intermedio", "Gestión de proyectos")
_CURSOS_CON_VIDEO_LIGERO = ("Excel básico", "Inglés intermedio")
_SALUDOS = ["hola", "buenas tardes", "buenos días", "holi", "buenas"]
_INFO = [
    "info del curso de {c}", "quiero información de {c}", "cuánto cuesta {c}?", "horario de {c}",
    "cuándo inicia {c}", "me interesa {c}, ¿qué precio tiene?", "brochure de {c} por favor",
]
_VIDEO = ["tienes video de {c}?", "video del {c}"]
_ASESOR = ["quiero hablar con un asesor", "me comunican con una persona", "tengo un reclamo",
           "quiero una devolución", "necesito un humano"]
_RUIDO = ["jajaja", "ya pagué", "mañana te escribo", "xd", "¿me llega un correo?"]
_GRACIAS = ["gracias", "ok gracias", "listo, gracias"]
_NO_APROBADO = ["info de programación en python", "cuánto cuesta el curso de python"]
_GAPS = (0.3, 0.6, 1.2, 4.0)  # 4.0 supera el debounce (3 s simulados): fuerza lotes distintos


@dataclass(frozen=True)
class Entrega:
    t: float  # segundos simulados desde BASE_UTC
    msg: InboundMessage


@dataclass
class SimReport:
    chats: int
    seed: int
    scale: float
    entregas: int = 0
    unicos: int = 0
    duplicados_rechazados: int = 0
    textos: int = 0
    archivos: int = 0
    casos: int = 0
    pendientes_reinicio: int = 0
    reinicio_forzado: bool = False
    checks: list[tuple[str, bool, str]] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return all(passed for _, passed, _ in self.checks)


class SimClock:
    """Reloj simulado basado en el monotónico real: now() y sleep() usan segundos simulados."""

    def __init__(self, scale: float) -> None:
        self.scale = scale
        self._t0 = time.monotonic()

    def sim_seconds(self) -> float:
        return (time.monotonic() - self._t0) / self.scale

    def now(self) -> datetime:
        return BASE_UTC + timedelta(seconds=self.sim_seconds())

    async def sleep(self, seconds: float) -> None:
        await asyncio.sleep(max(0.0, seconds) * self.scale)


async def _vigilar(clock: SimClock, retrasos: list[tuple[datetime, float]]) -> None:
    """Mide cuánto se atrasa el bucle de eventos. Una subida que lo bloquee aparece como retraso."""
    while True:
        inicio = time.monotonic()
        await asyncio.sleep(WATCH_SIM * clock.scale)
        exceso = (time.monotonic() - inicio) / clock.scale - WATCH_SIM
        retrasos.append((clock.now(), max(0.0, exceso)))


class FakeWhatsApp:
    """Implementa TextSender y FileSender. Falla ~5% de los intentos con error retryable."""

    def __init__(self, seed: int, now: Callable[[], datetime]) -> None:
        self._seed = seed
        self._now = now
        self._lock = threading.Lock()
        self._attempts: Counter[tuple[str, str, str]] = Counter()
        self._forced: set[str] = set()
        self.forced_hits = 0
        # Registro de envíos exitosos: tipo, chat, cuerpo o archivo, reply_to, hora simulada e id de proveedor.
        self.sends: list[dict[str, Any]] = []
        self.failures = 0

    def force_failure(self, chat_id: str) -> None:
        """La próxima respuesta de texto a este chat falla una vez (para probar el reinicio)."""
        with self._lock:
            self._forced.add(chat_id)

    def _maybe_fail(self, tipo: str, chat_id: str, identidad: str) -> None:
        clave = (tipo, chat_id, identidad)
        with self._lock:
            intento = self._attempts[clave]
            self._attempts[clave] += 1
            forzado = tipo == "text" and chat_id in self._forced
            if forzado:
                self._forced.discard(chat_id)
                self.forced_hits += 1
        azar = random.Random(f"{self._seed}|{clave}|{intento}").random()
        if forzado or azar < FAILURE_RATE:
            with self._lock:
                self.failures += 1
            raise SendError("fallo simulado de red", retryable=True)

    def _record(self, tipo: str, chat_id: str, detalle: dict[str, Any]) -> str:
        with self._lock:
            provider_id = f"wa-{tipo}-{len(self.sends) + 1}"
            self.sends.append({
                "kind": tipo, "chat_id": chat_id, "provider_message_id": provider_id,
                "time": self._now(), **detalle,
            })
        return provider_id

    def send_text(self, msg: OutboundText) -> str:
        self._maybe_fail("text", msg.chat_id, f"{msg.reply_to}|{msg.body}")
        return self._record("text", msg.chat_id, {"body": msg.body, "reply_to": msg.reply_to})

    def send_file(self, msg: OutboundFile, media_id: str) -> str:
        self._maybe_fail("file", msg.chat_id, f"{msg.asset_key}|{msg.reply_to}")
        return self._record("file", msg.chat_id, {"asset": msg.asset_key, "reply_to": msg.reply_to})


class FakeUploader:
    """Implementa MediaUploader con caché en memoria (30 días). La subida "pesada" tarda HEAVY_SECONDS simulados."""

    def __init__(self, clock: SimClock) -> None:
        self._clock = clock
        self._lock = threading.Lock()
        self._cache: dict[str, tuple[str, datetime]] = {}
        self.windows: list[tuple[datetime, datetime]] = []  # intervalos de subida pesada

    def ensure_uploaded(self, asset_key: str) -> str:
        with self._lock:
            cached = self._cache.get(asset_key)
        if cached is not None and cached[1] > self._clock.now():
            return cached[0]
        pesado = asset_key.startswith(HEAVY_PREFIX)
        inicio = self._clock.now()
        if pesado:
            time.sleep(HEAVY_SECONDS * self._clock.scale)
        fin = self._clock.now()
        with self._lock:
            if pesado:
                self.windows.append((inicio, fin))
            media_id = f"media-{asset_key}"
            self._cache[asset_key] = (media_id, fin + timedelta(days=30))
        return media_id


def _chat_id(indice: int) -> str:
    return f"519{indice:08d}"


def build_deliveries(chats: int, rng: random.Random) -> list[Entrega]:
    """Clientes sintéticos con 3 a 6 textos, algunos con audio, anuncio o video; entregas desordenadas."""
    entregas: list[Entrega] = []
    for indice in range(chats):
        chat_id = _chat_id(indice)
        if indice == 0:
            inicio, guiones = 1.0, [
                ("hola", None), ("quiero el video de Gestión de Proyectos", None),
                ("info de Gestión de Proyectos", None), ("gracias", None),
            ]
            pasos = [0.0, 0.5, 1.0, 1.0]
        else:
            inicio = rng.uniform(0.0, 12.0)
            guiones, arquetipo = _guion_cliente(rng)
            pasos = [0.0] + [rng.choice(_GAPS) for _ in range(len(guiones) - 1)]
            if arquetipo == "ruido":  # cada 'jajaja' va en su propio lote: dos seguidos pasan a asesor
                pasos = [0.0 if texto_guion in _SALUDOS else 4.0 for texto_guion, _ in guiones]
        t = inicio
        texto_idx = 0
        for paso, (texto, referral) in zip(pasos, guiones):
            t += paso
            tipo = MessageKind.TEXT
            if texto == "__audio__":
                tipo, texto = MessageKind.AUDIO, ""
            msg = InboundMessage(
                external_id=f"wamid.SIM{indice:03d}{texto_idx:02d}",
                chat_id=chat_id,
                kind=tipo,
                text=texto,
                received_at=BASE_UTC + timedelta(seconds=t),
                referral=Referral(headline=referral) if referral else None,
            )
            entregas.append(Entrega(t, msg))
            texto_idx += 1
    for entrega in list(entregas):
        if rng.random() < 0.15:
            for _ in range(rng.randint(1, 2)):
                entregas.append(Entrega(entrega.t + rng.uniform(0.0, 6.0), entrega.msg))
    entregas.sort(key=lambda e: e.t)
    return entregas


def _guion_cliente(rng: random.Random) -> tuple[list[tuple[str, str | None]], str]:
    cantidad = rng.randint(3, 6)
    curso = rng.choice(_CURSOS_APROBADOS)
    ligero = rng.choice(_CURSOS_CON_VIDEO_LIGERO)
    azar = rng.random()
    if azar < 0.35:
        arquetipo = "anuncio"
        guion: list[tuple[str, str | None]] = [(rng.choice(_SALUDOS), curso)]
        cola = [rng.choice(_INFO).format(c=curso)] + [rng.choice(_INFO + _GRACIAS + _SALUDOS).format(c=curso) for _ in range(cantidad)]
    elif azar < 0.60:
        arquetipo = "directo"
        guion = [(rng.choice(_INFO).format(c=curso), None)]
        cola = [rng.choice(_INFO + _GRACIAS + _SALUDOS + _RUIDO).format(c=curso) for _ in range(cantidad)]
    elif azar < 0.70:
        arquetipo = "asesor"
        guion = [(rng.choice(_SALUDOS), None), (rng.choice(_INFO).format(c=curso), None)]
        cola = [rng.choice(_ASESOR)] + [rng.choice(_INFO).format(c=curso) for _ in range(cantidad)]
    elif azar < 0.80:
        arquetipo = "ruido"
        guion = [(rng.choice(_SALUDOS), None), (rng.choice(_RUIDO), None), (rng.choice(_RUIDO), None)]
        cola = [rng.choice(_INFO).format(c=curso) for _ in range(cantidad - 2)]
    elif azar < 0.95:
        arquetipo = "audio"
        guion = [(rng.choice(_INFO).format(c=curso), None)]
        cola = [rng.choice(_INFO + _GRACIAS).format(c=curso) for _ in range(cantidad)]
    else:
        arquetipo = "video"
        guion = [(rng.choice(_SALUDOS), None)]
        cola = [rng.choice(_VIDEO).format(c=ligero)] + [rng.choice(_INFO + _GRACIAS).format(c=ligero) for _ in range(cantidad - 1)]
    if rng.random() < 0.1:
        guion.append((rng.choice(_NO_APROBADO), None))
        guion.append(("2", None))  # responde con el número de la lista: debe elegir Inglés intermedio
    resto = [(texto, None) for texto in cola]
    mensajes = (guion + resto)[:6]  # 3 a 6 textos por cliente
    if arquetipo == "audio":
        mensajes.insert(rng.randint(1, len(mensajes)), ("__audio__", None))  # el audio no cuenta como texto
    return mensajes, arquetipo


# ASSUMPTION (SUPUESTOS #35): la latencia se mide desde que el ítem podía salir, no desde el debounce ni desde un reintento ajeno.
def _elegibles(salidas: list[dict[str, Any]]) -> dict[int, datetime]:
    """Momento desde el que un ítem podía salir: su creación, o el envío del anterior del mismo chat.

    Así la espera detrás de un reintento de otro mensaje del mismo chat no cuenta como espera de cola.
    """
    anterior: dict[tuple[str, str], dict[str, Any]] = {}
    elegibles: dict[int, datetime] = {}
    for s in sorted(salidas, key=lambda row: row["id"]):
        clave = (s["kind"], s["chat_id"])
        base = from_db(s["created_at"])
        previo = anterior.get(clave)
        if previo is not None and previo["sent_at"]:
            base = max(base, from_db(previo["sent_at"]))
        elegibles[s["id"]] = base
        anterior[clave] = s
    return elegibles


def _p95(valores: list[float]) -> float:
    if not valores:
        return 0.0
    ordenados = sorted(valores)
    return ordenados[max(0, math.ceil(0.95 * len(ordenados)) - 1)]


def _settings(scale: float, db_path: Path) -> Settings:
    return Settings(
        debounce_seconds=3.0 * scale,
        max_hold_seconds=10.0 * scale,
        text_retry_max=5,
        file_workers=2,
        mode="live",
        db_path=str(db_path),
        catalog_path="(sintetico)",
    )


def _verificar(
    report: SimReport,
    store: Store,
    pipelines: list[Pipeline],
    fake: FakeWhatsApp,
    uploader: FakeUploader,
    chat_piloto: str,
    unicos_esperados: int,
    retrasos: list[tuple[datetime, float]],
) -> None:
    mensajes = store.messages_rows()
    salidas = store.outbox_rows()
    ids = [m["external_id"] for m in mensajes]
    chat_de = {m["external_id"]: m["chat_id"] for m in mensajes}
    orden = {m["external_id"]: i for i, m in enumerate(mensajes)}
    report.unicos = len(ids)

    conteo: Counter[str] = Counter()
    for p in pipelines:
        conteo.update(p.processed_counts)
    multiples = sum(1 for eid in ids if conteo[eid] > 1)
    sin_proc = sum(1 for eid in ids if conteo[eid] == 0)
    report.checks.append((
        "(1) Mensajes únicos procesados exactamente una vez; duplicados procesados = 0",
        multiples == 0 and sin_proc == 0 and len(ids) == unicos_esperados and len(ids) > 0,
        f"{len(ids)} únicos de {unicos_esperados} esperados; procesados más de una vez: {multiples}; sin procesar: {sin_proc}; "
        f"duplicados rechazados: {report.duplicados_rechazados}",
    ))

    sin_respuesta = sum(1 for m in mensajes if m["processed_at"] is None or m["outcome"] in (None, "silencio"))
    report.checks.append((
        "(2) Cada mensaje único tiene respuesta o traspaso a asesor; sin respuesta = 0",
        sin_respuesta == 0,
        f"sin respuesta: {sin_respuesta}",
    ))

    fugas = sum(1 for s in salidas if s["reply_to"] and chat_de.get(s["reply_to"]) != s["chat_id"])
    report.checks.append(("(3) Fugas entre chats (reply_to de otro chat) = 0", fugas == 0, f"fugas: {fugas}"))

    desorden = 0
    for tipo in ("text", "file"):
        por_chat: dict[str, list[dict[str, Any]]] = {}
        for s in sorted((s for s in salidas if s["kind"] == tipo and s["sent_at"]), key=lambda s: s["sent_at"]):
            por_chat.setdefault(s["chat_id"], []).append(s)
        for secuencia in por_chat.values():
            ids_envio = [s["id"] for s in secuencia]
            # (a) salen en el orden en que se crearon (también dentro de un mismo lote)
            desorden += sum(1 for a, b in zip(ids_envio, ids_envio[1:]) if b < a)
            # (b) cada respuesta corresponde a un mensaje igual o posterior al de la anterior
            indices = [orden.get(s["reply_to"], -1) for s in secuencia]
            desorden += sum(1 for a, b in zip(indices, indices[1:]) if b < a)
    report.checks.append((
        "(4) Orden por chat: las respuestas salen en el orden de sus mensajes; violaciones = 0",
        desorden == 0,
        f"violaciones: {desorden}",
    ))

    elegibles = _elegibles(salidas)
    espera = {
        s["id"]: max(0.0, (from_db(s["first_attempt_at"]) - elegibles[s["id"]]).total_seconds())
        for s in salidas
        if s["first_attempt_at"]
    }
    total_otros = [
        (from_db(s["first_attempt_at"]) - from_db(s["created_at"])).total_seconds()
        for s in salidas
        if s["kind"] == "text" and s["chat_id"] != chat_piloto and s["first_attempt_at"]
    ]
    esperas_otros = [espera[s["id"]] for s in salidas if s["kind"] == "text" and s["chat_id"] != chat_piloto and s["first_attempt_at"]]
    p95 = _p95(esperas_otros)
    report.checks.append((
        f"(5) p95 de espera de texto (otros chats) < {P95_LIMIT} s simulados",
        bool(esperas_otros) and p95 < P95_LIMIT,
        f"p95 = {p95:.3f} s simulados sobre {len(esperas_otros)} textos "
        f"(informativo: p95 total desde creación, con reintentos y orden por chat = {_p95(total_otros):.3f} s)",
    ))

    ventanas = uploader.windows
    retraso_bucle = max(
        (lag for fin_muestra, lag in retrasos if any(i <= fin_muestra <= f + timedelta(seconds=0.5) for i, f in ventanas)),
        default=0.0,
    )
    # Afectados: envíos de otros chats que estuvieron esperando mientras duró una subida pesada.
    afectados = [
        espera[s["id"]]
        for s in salidas
        if s["chat_id"] != chat_piloto and s["first_attempt_at"]
        and any(from_db(s["first_attempt_at"]) > inicio and elegibles[s["id"]] < fin for inicio, fin in ventanas)
    ]
    peor = max(afectados, default=0.0)
    report.checks.append((
        f"(6) Retraso por la subida pesada en otros chats < {DELAY_LIMIT} s simulados",
        bool(ventanas) and peor < DELAY_LIMIT and retraso_bucle < DELAY_LIMIT,
        f"subidas pesadas: {len(ventanas)}; envíos de otros chats que esperaron durante la subida: {len(afectados)}; "
        f"peor espera: {peor:.3f} s; retraso máximo del bucle de eventos durante la subida: {retraso_bucle:.3f} s",
    ))

    enviados = [s for s in salidas if s["status"] == "sent"]
    ids_fake = [envio["provider_message_id"] for envio in fake.sends]
    ids_db = [s["provider_message_id"] for s in enviados]
    exacto = (
        len(ids_fake) == len(set(ids_fake))
        and sorted(ids_fake) == sorted(ids_db)
        and store.pending_count() == 0
        and all(s["status"] != "failed" for s in salidas)
    )
    # Ningún lote con respuesta puede quedar sin envío: su último mensaje debe tener un ítem enviado.
    lotes: dict[tuple[str, str], list[str]] = {}
    for m in mensajes:
        if m["processed_at"] and m["outcome"] == "respuesta":
            lotes.setdefault((m["chat_id"], m["processed_at"]), []).append(m["external_id"])
    respondidos = {s["reply_to"] for s in enviados}
    sin_envio = sum(1 for ids_lote in lotes.values() if ids_lote[-1] not in respondidos)
    encolados = sum(sum(p.encolados.values()) for p in pipelines)
    report.checks.append((
        "(7) Reinicio: pendientes enviados exactamente una vez; nada perdido",
        report.reinicio_forzado and exacto and sin_envio == 0 and encolados == len(salidas),
        f"reinicio forzado: {report.reinicio_forzado}; pendientes al reiniciar: {report.pendientes_reinicio}; "
        f"encolados: {encolados}; filas en la cola: {len(salidas)}; envíos únicos: {len(ids_fake)}; "
        f"pendientes al final: {store.pending_count()}; lotes con respuesta sin envío: {sin_envio}",
    ))

    report.textos = sum(1 for s in enviados if s["kind"] == "text")
    report.archivos = sum(1 for s in enviados if s["kind"] == "file")
    report.casos = len(store.handoff_rows())


async def _simular(chats: int, seed: int, scale: float, directorio: Path) -> SimReport:
    rng = random.Random(seed)
    entregas = build_deliveries(chats, rng)
    report = SimReport(chats=chats, seed=seed, scale=scale, entregas=len(entregas))
    catalogo = Catalog.from_dict(CATALOGO_SINTETICO, origen="catalogo-sintetico")
    db_path = directorio / "simulacion.db"
    clock = SimClock(scale)
    fake = FakeWhatsApp(seed, clock.now)
    uploader = FakeUploader(clock)
    settings = _settings(scale, db_path)
    store = Store(db_path)

    def nuevo_pipeline() -> Pipeline:
        return Pipeline(store, catalogo, settings, clock.now, fake, fake, uploader, sleep=clock.sleep)

    pipeline = nuevo_pipeline()
    pipelines = [pipeline]
    await pipeline.start()
    retrasos: list[tuple[datetime, float]] = []
    vigia = asyncio.create_task(_vigilar(clock, retrasos))

    duplicados_entregados = len(entregas) - len({e.msg.external_id for e in entregas})
    primera_entrega: dict[str, int] = {}
    for i, entrega in enumerate(entregas):
        primera_entrega.setdefault(entrega.msg.external_id, i)
    # Reinicio en la mitad de la corrida, en el primer mensaje de un chat (siempre recibe respuesta).
    indice_reinicio = next(
        (
            i
            for i in range(len(entregas) // 2, len(entregas))
            if entregas[i].msg.external_id.endswith("00") and primera_entrega[entregas[i].msg.external_id] == i
        ),
        len(entregas) // 2,
    )
    for i, entrega in enumerate(entregas):
        restante = entrega.t - clock.sim_seconds()
        if restante > 0:
            await asyncio.sleep(restante * scale)
        if i == indice_reinicio:
            fake.force_failure(entrega.msg.chat_id)
        await pipeline.receive(entrega.msg)
        if i == indice_reinicio:
            limite = time.monotonic() + RESTART_TIMEOUT
            while fake.forced_hits == 0 and time.monotonic() < limite:
                await asyncio.sleep(0.001)
            report.reinicio_forzado = fake.forced_hits > 0
            await pipeline.stop()  # drena lo que está listo; lo pendiente queda en la base
            report.pendientes_reinicio = store.pending_count()
            store.close()  # "reinicio": se cierra la conexión y se abre otra a la misma base
            store = Store(db_path)
            pipeline = nuevo_pipeline()
            pipelines.append(pipeline)
            await pipeline.start()

    limite_sim = clock.sim_seconds() + DRAIN_LIMIT_SIM
    while store.pending_count() > 0 and clock.sim_seconds() < limite_sim:
        await asyncio.sleep(0.002)
    await pipeline.stop()
    vigia.cancel()
    await asyncio.gather(vigia, return_exceptions=True)

    report.duplicados_rechazados = sum(p.duplicates_rejected for p in pipelines)
    _verificar(report, store, pipelines, fake, uploader, _chat_id(0), len({e.msg.external_id for e in entregas}), retrasos)
    store.close()
    if report.duplicados_rechazados != duplicados_entregados:
        report.checks.append((
            "(0) Duplicados rechazados = duplicados entregados",
            False,
            f"rechazados {report.duplicados_rechazados} vs entregados {duplicados_entregados}",
        ))
    return report


def run_simulation(chats: int = 50, seed: int = 7, scale: float = SCALE_DEFAULT) -> SimReport:
    """Corre la simulación completa en un directorio temporal y devuelve el reporte."""
    if chats < 1:
        raise ValueError("chats debe ser al menos 1")
    with tempfile.TemporaryDirectory(prefix="chatbot-sim-") as temporal:
        return asyncio.run(_simular(chats, seed, scale, Path(temporal)))


def format_report(report: SimReport) -> str:
    lineas = [
        f"Simulación fase 1: chats={report.chats} seed={report.seed} escala={report.scale} "
        f"(1 s simulado = {report.scale} s reales)",
        f"Entregas: {report.entregas}; mensajes únicos: {report.unicos}; "
        f"textos enviados: {report.textos}; archivos: {report.archivos}; casos abiertos: {report.casos}",
        "",
    ]
    for nombre, paso, detalle in report.checks:
        lineas.append(f"[{'PASS' if paso else 'FAIL'}] {nombre}")
        lineas.append(f"       {detalle}")
    lineas.append("")
    lineas.append("RESULTADO: " + ("PASS" if report.ok else "FAIL"))
    return "\n".join(lineas)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m chatbot.simulate", description="Simulador de la fase 1.")
    parser.add_argument("--chats", type=int, default=50, help="número de clientes sintéticos (por defecto 50)")
    parser.add_argument("--seed", type=int, default=7, help="semilla (por defecto 7)")
    parser.add_argument("--scale", type=float, default=SCALE_DEFAULT, help="segundos reales por segundo simulado")
    args = parser.parse_args(argv)
    report = run_simulation(chats=args.chats, seed=args.seed, scale=args.scale)
    print(format_report(report))
    return 0 if report.ok else 1
