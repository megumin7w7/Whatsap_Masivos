"""Ensamblado del bot: configuración, catálogo, banco de frases, entendimiento, reglas y pipeline.

build_bot() arma todo a partir de Settings. Según settings.mode:
  off:    registra los mensajes; no decide ni envía.
  shadow: decide y guarda cada respuesta en la cola de revisión (ops_sugerencias); no sale nada.
  live:   envía por los remitentes de Meta. Exige CHATBOT_META_APP_SECRET y CHATBOT_META_ACCESS_TOKEN
          y remitentes reales, salvo simulado=True (solo para la demo y las pruebas).
El apagado (runs/APAGADO o CHATBOT_APAGADO=1) gana sobre cualquier modo; ver ops/guards.py.
Sin remitentes, los envíos son simulados: imprimen y registran, sin red.

Rutas relativas (catálogo, frases, FAQ, entrenamiento, modelos, base de datos) cuelgan de la raíz
del repositorio (config.ruta_del_proyecto). El modelo se carga de models/ si existe; si no, se
calibra el umbral y se entrena con data/entrenamiento (nunca con data/evaluacion).
"""

from __future__ import annotations

import asyncio
import logging
import sys
import threading
import time
from collections.abc import Iterable
from dataclasses import replace
from datetime import datetime, timezone
from pathlib import Path
from typing import TextIO

from chatbot.catalog import Catalog, load_catalog
from chatbot.config import Frases, Settings, cargar_frases, load_settings, ruta_del_proyecto, validate
from chatbot.contracts import (
    ChatState,
    CourseSheet,
    FileSender,
    InboundMessage,
    MediaUploader,
    OutboundFile,
    OutboundText,
    TextSender,
)
from chatbot.materiales import es_material_de_prueba
from chatbot.meta.config import MetaConfig, load_meta_config
from chatbot.nlu.calibracion import calibrar_umbral
from chatbot.nlu.engine import NluFallback
from chatbot.nlu.evaluate import hash_archivo
from chatbot.nlu.faq import FaqIndex
from chatbot.nlu.gate import MODELO_ACTUAL
from chatbot.nlu.intent import IntentModel, leer_intenciones
from chatbot.nlu.llm import LocalLlm
from chatbot.nlu.validator import validate_reply
from chatbot.ops.base import carpeta_runs
from chatbot.ops.guards import Remitentes, wrap_senders
from chatbot.pipeline import Pipeline, ReplyGuard
from chatbot.rules import a_centro
from chatbot.store import Store

logger = logging.getLogger(__name__)

HORARIO_CLAVE = "atencion"  # clave interna de la ficha virtual que lleva el horario del centro
# ASSUMPTION (SUPUESTOS #65): segundos entre dos pasadas de la captura del modo sombra del servidor.
INTERVALO_CAPTURA = 2.0


class RelojEditable:
    """Reloj del bot: el real por defecto; fijar() lo congela (demo y pruebas)."""

    def __init__(self) -> None:
        self._fijo: datetime | None = None

    def __call__(self) -> datetime:
        return self._fijo if self._fijo is not None else datetime.now(timezone.utc)

    def fijar(self, instante: datetime) -> None:
        if instante.tzinfo is None:
            raise ValueError("el instante debe tener zona horaria")
        self._fijo = instante.astimezone(timezone.utc)

    def real(self) -> None:
        self._fijo = None

    @property
    def fijo(self) -> bool:
        return self._fijo is not None


class RemitenteSimulado:
    """Envío de texto y de archivo sin red: imprime lo que se enviaría y lo guarda en listas."""

    def __init__(self, salida: TextIO | None = None) -> None:
        self._salida = salida
        self.textos: list[OutboundText] = []
        self.archivos: list[tuple[OutboundFile, str]] = []
        self._lock = threading.Lock()

    def send_text(self, msg: OutboundText) -> str:
        with self._lock:  # textos y archivos salen por consumidores distintos; el lock evita líneas mezcladas
            self.textos.append(msg)
            numero = len(self.textos)
            self._imprimir(f"  bot -> {msg.chat_id}: {msg.body}")
        return f"sim-txt-{numero}"

    def send_file(self, msg: OutboundFile, media_id: str) -> str:
        with self._lock:
            self.archivos.append((msg, media_id))
            numero = len(self.archivos)
            pie = f" ({msg.caption})" if msg.caption else ""
            self._imprimir(f"  bot -> {msg.chat_id}: [archivo {msg.asset_key}]{pie}")
        return f"sim-file-{numero}"

    def _imprimir(self, linea: str) -> None:
        """Llamar con el lock tomado."""
        if self._salida is not None:
            print(linea, file=self._salida, flush=True)


class SubidorSimulado:
    """Subida de archivos sin red: devuelve un media_id falso."""

    def __init__(self) -> None:
        self.llamadas: list[str] = []

    def ensure_uploaded(self, asset_key: str) -> str:
        self.llamadas.append(asset_key)
        return f"sim-media-{asset_key}"


def _ficha_conjunta(catalogo: Catalog, horario: str) -> CourseSheet:
    """Cifras afirmables sin curso: las de todas las fichas aprobadas y el horario del centro."""
    cursos = catalogo.approved_courses()
    facts: dict[str, str] = {HORARIO_CLAVE: horario}
    for curso in cursos:
        facts.update({f"{curso.course_id}.{clave}": valor for clave, valor in curso.facts.items()})
    return CourseSheet(
        course_id="(todas-las-fichas)",
        name="",
        aliases=tuple(c.name for c in cursos) + tuple(a for c in cursos for a in c.aliases),
        facts=facts,
        promotions=tuple(p for c in cursos for p in c.promotions),
        approved=True,
    )


def construir_guardia(catalogo: Catalog, settings: Settings) -> ReplyGuard:
    """Guardia de respuestas: validate_reply contra la ficha del curso, o contra las fichas aprobadas si no hay curso.

    ASSUMPTION (SUPUESTOS #49): el horario de atención del centro (configuración) también se acepta como cifra,
    porque el aviso fuera de horario lo menciona. Con curso, eso permite que una hora del centro justifique
    una hora del horario del curso; es un hueco estrecho y se documenta.
    """
    horario = f"{settings.business_open:%H:%M} a {settings.business_close:%H:%M}"

    def guardia(cuerpo: str, curso: CourseSheet | None) -> list[str]:
        if curso is not None and curso.approved:
            ficha = replace(curso, facts={**curso.facts, HORARIO_CLAVE: horario})
        else:
            ficha = _ficha_conjunta(catalogo, horario)
        return validate_reply(cuerpo, ficha)

    return guardia


def _modelo_intenciones(settings: Settings) -> IntentModel:
    """Carga models/ si existe; si no, calibra el umbral y el margen con validación cruzada y entrena."""
    ruta_modelo = ruta_del_proyecto(settings.models_dir) / MODELO_ACTUAL
    ruta_datos = ruta_del_proyecto(settings.entrenamiento_path)
    if ruta_modelo.exists():
        modelo = IntentModel.load(ruta_modelo)
        guardado = modelo.metadatos.get("hash_entrenamiento")
        if guardado and guardado != hash_archivo(ruta_datos):
            logger.warning(
                "el modelo %s se entrenó con otros datos; borra la carpeta de modelos para reentrenar", ruta_modelo
            )
        return modelo
    textos, etiquetas = leer_intenciones(ruta_datos)
    calibracion = calibrar_umbral(textos, etiquetas)  # solo entrenamiento; la evaluación no interviene
    modelo = IntentModel(threshold=calibracion.umbral, margen=calibracion.margen).train(textos, etiquetas)
    punto = calibracion.elegido
    modelo.metadatos = {
        "umbral": calibracion.umbral,
        "margen": calibracion.margen,
        "objetivo_error": calibracion.objetivo_error,
        "cumple_objetivo": calibracion.cumple_objetivo,
        "cv_respondidos": punto.respondidos,
        "cv_n": punto.n,
        "cv_error": punto.error,
        "pliegues": calibracion.pliegues,
        "semilla": calibracion.semilla,
        "n_entrenamiento": calibracion.n,
        "hash_entrenamiento": hash_archivo(ruta_datos),
        "origen_datos": "sintetico",  # ASSUMPTION: los datos del repo son sintéticos hasta reemplazarlos
    }
    modelo.save(ruta_modelo)
    logger.info("modelo entrenado y guardado en %s (umbral %.2f, margen %.2f)", ruta_modelo, calibracion.umbral, calibracion.margen)
    return modelo


def _ruta_db(valor: str) -> str:
    return valor if valor == ":memory:" else str(ruta_del_proyecto(valor))


def _exigir_envio_real(
    text_sender: TextSender | None, file_sender: FileSender | None, uploader: MediaUploader | None
) -> MetaConfig:
    """Modo live sin simulado: exige las credenciales de la app y del token, y remitentes de Meta.

    Falla en voz alta antes de cargar nada. Sin estas credenciales el bot no puede verificar el webhook
    ni enviar, así que no arranca en live. ASSUMPTION (SUPUESTOS #64).
    """
    meta = load_meta_config()
    faltan = [
        nombre
        for nombre, valor in (("CHATBOT_META_APP_SECRET", meta.app_secret), ("CHATBOT_META_ACCESS_TOKEN", meta.access_token))
        if not valor
    ]
    if faltan:
        raise ValueError(
            f"CHATBOT_MODE=live no arranca: faltan {' y '.join(faltan)}. Configúralas en el entorno del servidor, "
            "o usa CHATBOT_MODE=shadow para revisar las respuestas sin enviar."
        )
    if text_sender is None or file_sender is None or uploader is None:
        raise ValueError(
            "CHATBOT_MODE=live necesita remitentes de Meta (texto, archivo y subidor). Sin ellos no se envía nada: "
            "usa CHATBOT_MODE=shadow, o simulado=True solo en pruebas."
        )
    return meta


def _exigir_sin_material_de_prueba(catalogo: Catalog, carpeta: Path) -> None:
    """Modo live: ningún curso aprobado puede usar un archivo marcado como MATERIAL DE PRUEBA.

    ASSUMPTION (SUPUESTOS #64): el catálogo de demostración (config/cursos.demo.json) nunca sale a clientes.
    Si la carpeta no existe, no hay nada que revisar: el envío avisará que falta el archivo.
    """
    if not carpeta.is_dir():
        return
    for curso in catalogo.approved_courses():
        for clave in curso.assets.values():
            for ruta in sorted(carpeta.iterdir()):
                if ruta.is_file() and ruta.stem == clave and es_material_de_prueba(ruta):
                    raise ValueError(
                        f"el curso {curso.course_id} usa {ruta.name}, que es material de PRUEBA y no se envía a clientes. "
                        "Carga el material real con «python -m chatbot.admin materiales agregar» antes de CHATBOT_MODE=live."
                    )


def _ajustes_de_remitentes(cfg: Settings, ruta_db: str) -> Settings:
    """Settings que ven los remitentes (la cola de revisión y el apagado): la base como ruta absoluta.

    Así runs/ no depende del directorio de trabajo. Sin base en archivo (:memory:) el apagado se busca
    en runs/ del proyecto, porque la cola de revisión no puede existir en memoria (ver build_bot).
    """
    if ruta_db == ":memory:":
        return replace(cfg, db_path=str(ruta_del_proyecto("runs") / "chatbot.db"))
    return replace(cfg, db_path=ruta_db)


class Bot:
    """Bot armado: pipeline, almacén, piezas de decisión y remitentes con su apagado. Se crea con build_bot()."""

    def __init__(
        self,
        *,
        settings: Settings,
        store: Store,
        catalog: Catalog,
        frases: Frases,
        modelo: IntentModel,
        nlu: NluFallback,
        pipeline: Pipeline,
        reloj: RelojEditable,
        llm: LocalLlm | None = None,
        remitentes: Remitentes | None = None,
    ) -> None:
        self.settings = settings
        self.store = store
        self.catalog = catalog
        self.frases = frases
        self.modelo = modelo
        self.nlu = nlu
        self.pipeline = pipeline
        self.reloj = reloj
        self._llm = llm
        self._remitentes = remitentes
        # Modo sombra: la captura pasa las respuestas del outbox a la cola de revisión. Nada sale.
        self._captura = remitentes.capturador(clock=reloj) if remitentes is not None and remitentes.modo == "shadow" else None
        self._tarea_captura: asyncio.Task[None] | None = None
        self._parar_captura: asyncio.Event | None = None

    async def start(self) -> None:
        if self._remitentes is not None:
            self._remitentes.reabrir()  # una nueva puesta en marcha vuelve a permitir las esperas del apagado
        await self.pipeline.start()
        if self._captura is not None and self._tarea_captura is None:
            self._parar_captura = asyncio.Event()
            self._tarea_captura = asyncio.create_task(self._bucle_captura(), name="captura-sombra")

    async def stop(self) -> None:
        """Apagado ordenado. Primero cierra la espera de los envíos (quedan pendientes), luego la captura y el pipeline."""
        if self._remitentes is not None:
            self._remitentes.cerrar()
        try:
            if self._tarea_captura is not None and self._parar_captura is not None:
                self._parar_captura.set()
                await self._tarea_captura  # deja terminar la pasada en curso
                self._tarea_captura = None
        finally:
            await self.pipeline.stop()

    async def _bucle_captura(self) -> None:
        assert self._captura is not None and self._parar_captura is not None
        while not self._parar_captura.is_set():
            try:
                await asyncio.to_thread(self._captura.capturar)
            except Exception:
                logger.exception("la captura del modo sombra falló; se reintenta en la siguiente pasada")
            try:
                await asyncio.wait_for(self._parar_captura.wait(), timeout=INTERVALO_CAPTURA)
            except TimeoutError:
                pass

    def capturar_sombra(self) -> int:
        """Pasa las respuestas pendientes del outbox a la cola de revisión. Solo en modo shadow; en otros modos, 0."""
        return self._captura.capturar() if self._captura is not None else 0

    def apagado_activo(self) -> bool:
        """True si el apagado está activo: los envíos quedan en espera."""
        return self._remitentes is not None and self._remitentes.guardia.activo()

    async def receive(self, msg: InboundMessage) -> bool:
        """True si el mensaje es nuevo y se procesará; False si ya se había recibido."""
        return await self.pipeline.receive(msg)

    async def esperar(self, external_ids: Iterable[str], timeout: float = 10.0) -> bool:
        """Espera a que esos mensajes queden guardados (sin pendientes ni fallidos) y a que la cola de salida quede vacía.

        Un mensaje fallido no cuenta como procesado: la espera termina en False. En modo sombra la cola se vacía
        pasando las respuestas a la cola de revisión. Con el apagado activo los envíos siguen en cola: la espera
        termina en False al vencer el plazo.
        """
        ids = list(external_ids)
        limite = time.monotonic() + timeout
        while True:
            if self._captura is not None:
                await asyncio.to_thread(self._captura.capturar)
            if self.store.mensajes_sin_terminar(ids) == 0 and self.store.pending_count() == 0:
                return True
            if time.monotonic() >= limite:
                return False
            await asyncio.sleep(0.02)

    def estado(self, chat_id: str) -> ChatState:
        return self.store.load_state(chat_id)

    def pausar(self, chat_id: str) -> None:
        """Un asesor tomó el chat: el bot calla hasta que se reanude. Los mensajes que llegan después se ven en el panel."""
        estado = self.store.load_state(chat_id)
        if not estado.bot_paused:
            estado.pausado_desde = self.reloj()
        estado.bot_paused = True
        self.store.save_state(estado)

    def reanudar(self, chat_id: str) -> int:
        """El asesor devuelve el chat al bot: quita la pausa, quita el caso abierto y cierra sus casos.

        Igual que el panel (web/panel.py, ruta devolver). Devuelve cuántos casos cerró.
        """
        estado = self.store.load_state(chat_id)
        estado.bot_paused = False
        estado.pausado_desde = None
        estado.handoff_open = False
        self.store.save_state(estado)
        return self.store.close_handoffs(chat_id)

    def close(self) -> None:
        if self._llm is not None:
            self._llm.close()
        self.store.close()


def build_bot(
    settings: Settings | None = None,
    *,
    text_sender: TextSender | None = None,
    file_sender: FileSender | None = None,
    uploader: MediaUploader | None = None,
    simulado: bool = False,
) -> Bot:
    """Arma el bot. Lo que puede fallar al cargar (frases, catálogo, modelo, FAQ) falla antes de abrir la base.

    Sin remitentes, los envíos son simulados: imprimen y registran, sin red.
    Con settings.mode == "live" y simulado=False exige credenciales de Meta y remitentes de Meta; si faltan,
    falla con un mensaje claro. simulado=True es solo para la demo y las pruebas.
    """
    cfg = load_settings() if settings is None else settings
    validate(cfg)
    ruta_db = _ruta_db(cfg.db_path)
    meta = _exigir_envio_real(text_sender, file_sender, uploader) if cfg.mode == "live" and not simulado else None
    if ruta_db == ":memory:" and cfg.mode == "shadow":
        raise ValueError("CHATBOT_MODE=shadow necesita una base en archivo (CHATBOT_DB_PATH): la cola de revisión vive ahí")

    frases = cargar_frases(ruta_del_proyecto(cfg.frases_path))
    catalogo = load_catalog(ruta_del_proyecto(cfg.catalog_path))
    if meta is not None:
        _exigir_sin_material_de_prueba(catalogo, ruta_del_proyecto(meta.materiales_dir))
    modelo = _modelo_intenciones(cfg)
    faq = FaqIndex.from_file(ruta_del_proyecto(cfg.faq_path))
    llm = LocalLlm(base_url=cfg.llm_url) if cfg.llm_url else None
    guardia = construir_guardia(catalogo, cfg)
    nlu = NluFallback(
        modelo,
        faq,
        llm=llm,
        validator=guardia,
        confidence_threshold=modelo.threshold,
        plantillas=frases.nlu_plantillas(),
        respuestas_fijas=frases.nlu_fijas(centro_al=a_centro(cfg.center_name)),
    )
    simulado_remitente = RemitenteSimulado(sys.stdout)
    reloj = RelojEditable()
    store = Store(ruta_db)
    try:
        store.asegurar_referidos()
        remitentes = wrap_senders(
            text_sender if text_sender is not None else simulado_remitente,
            file_sender if file_sender is not None else simulado_remitente,
            store,
            _ajustes_de_remitentes(cfg, ruta_db),
            uploader if uploader is not None else SubidorSimulado(),
        )
        pipeline = Pipeline(
            store,
            catalogo,
            cfg,
            reloj,
            remitentes.text_sender,
            remitentes.file_sender,
            remitentes.uploader,
            fallback=nlu,
            reply_guard=guardia,
            frases=frases,
        )
    except BaseException:
        store.close()
        raise
    return Bot(
        settings=cfg,
        store=store,
        catalog=catalogo,
        frases=frases,
        modelo=modelo,
        nlu=nlu,
        pipeline=pipeline,
        reloj=reloj,
        llm=llm,
        remitentes=remitentes,
    )
