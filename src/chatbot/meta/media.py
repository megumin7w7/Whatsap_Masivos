"""Archivos de materiales/ subidos a Meta (MediaUploader).

Meta conserva los archivos subidos durante 30 días
(https://developers.facebook.com/docs/whatsapp/cloud-api/reference/media). Por eso un identificador
se renueva cuando tiene más de 25 días. El resultado queda en la tabla media_cache del store
(la tabla ya está en store.SCHEMA, con CREATE TABLE IF NOT EXISTS).

La ficha solo trae la clave del archivo (asset_key). La ruta sale de la carpeta materiales/:
materiales/<asset_key>.<extensión>, con una sola coincidencia por clave.
Los enlaces simbólicos se rechazan y la ruta real debe quedar dentro de la carpeta (H-13).
"""

from __future__ import annotations

import logging
import threading
from collections.abc import Callable
from datetime import datetime, timedelta, timezone
from pathlib import Path

from chatbot.contracts import SendError
from chatbot.materiales import ErrorMaterial, SettingsMateriales, clave_valida, ruta_de_material
from chatbot.meta.client import MetaClient
from chatbot.paths import ruta
from chatbot.store import Store

logger = logging.getLogger(__name__)

DIAS_DE_VIGENCIA = 30
DIAS_PARA_RENOVAR = 25
# Límites de la tabla de tipos de Meta: video 16 MB; documentos 100 MB. Se usan bytes decimales (más estrictos).
TAMANO_MAXIMO_BYTES = {"video": 16_000_000, "document": 100_000_000}
# Formatos aceptados: extensión -> (tipo de mensaje, MIME). Tablas de tipos de media de Meta.
FORMATOS = {
    ".pdf": ("document", "application/pdf"),
    ".docx": ("document", "application/vnd.openxmlformats-officedocument.wordprocessingml.document"),
    ".xlsx": ("document", "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"),
    ".pptx": ("document", "application/vnd.openxmlformats-officedocument.presentationml.presentation"),
    ".mp4": ("video", "video/mp4"),
    ".3gp": ("video", "video/3gpp"),
}
# Para enviar se aceptan todos los formatos de FORMATOS, como documento o video (sin restringir por rol).
AJUSTES_DE_ENVIO = SettingsMateriales(extensiones_brochure=tuple(FORMATOS), extensiones_video=tuple(FORMATOS))


class MediaRegistry:
    def __init__(
        self,
        store: Store,
        client: MetaClient,
        materiales: str | Path | None,
        clock: Callable[[], datetime],
    ) -> None:
        self._store = store
        self._client = client
        self._materiales = materiales  # None o vacío: paths.ruta("materiales"); ver la propiedad _dir
        self._clock = clock  # siempre aware (UTC)
        self._candados: dict[str, threading.Lock] = {}
        self._guardia = threading.Lock()

    @property
    def _dir(self) -> Path:
        """Carpeta de materiales. Sin valor explícito, paths.ruta("materiales") (raíz del proyecto, CHATBOT_RAIZ).

        Se calcula al usarla, no al importar ni al crear el registro, como SettingsMateriales.carpeta.
        """
        return Path(self._materiales) if self._materiales else ruta("materiales")

    def ensure_uploaded(self, asset_key: str) -> str:
        """Devuelve un media_id vigente. Sube el archivo si no hay uno o si tiene más de 25 días."""
        vigente = self._vigente(asset_key)
        if vigente is not None:
            return vigente
        with self._candado(asset_key):
            vigente = self._vigente(asset_key)  # otro hilo pudo subirlo mientras esperábamos
            if vigente is not None:
                return vigente
            ruta = self.file_for(asset_key)
            _, mime = FORMATOS[ruta.suffix.lower()]
            media_id = self._client.upload(ruta, mime)
            subido = self._clock()
            self._store.media_put(asset_key, media_id, subido, subido + timedelta(days=DIAS_DE_VIGENCIA))
            logger.info("archivo %s subido a Meta", asset_key)
            return media_id

    def olvidar_reemplazados(self) -> list[str]:
        """Descarta los identificadores de archivos que se reemplazaron después de subirlos a Meta.

        La clave no cambia al reemplazar un brochure o un video, así que sin esto se enviaría el archivo
        anterior hasta 25 días. Se llama al arrancar, junto con la carga del catálogo: el archivo nuevo y su
        aprobación entran a la vez.
        """
        olvidados = []
        for clave, subido in self._store.media_subidas().items():
            try:
                cambiado = datetime.fromtimestamp(self.file_for(clave).stat().st_mtime, timezone.utc)
            except SendError:
                continue  # el archivo ya no está o no se puede usar: lo resuelve el envío
            if cambiado > subido:
                self._store.media_delete(clave)
                olvidados.append(clave)
                logger.info("archivo %s reemplazado: se subirá otra vez a Meta", clave)
        return olvidados

    def kind_of(self, asset_key: str) -> str:
        """Devuelve "document" o "video", según la extensión del archivo."""
        return FORMATOS[self.file_for(asset_key).suffix.lower()][0]

    def file_for(self, asset_key: str) -> Path:
        """Ruta del archivo de la clave. Falla con SendError definitivo si no se puede usar (H-13).

        materiales.ruta_de_material rechaza la clave insegura, el enlace simbólico, el archivo que falta y el
        duplicado. Aquí se revisan además el formato, el tamaño y que la ruta real siga dentro de la carpeta.
        """
        try:
            clave_valida(asset_key)
        except ErrorMaterial as exc:
            raise SendError(str(exc), retryable=False) from exc
        if not self._dir.is_dir():
            raise SendError(f"no existe la carpeta de materiales: {self._dir}", retryable=False)
        for existente in sorted(self._dir.iterdir()):
            if existente.stem == asset_key and existente.name[len(asset_key):] not in FORMATOS:
                raise SendError(
                    f"formato no soportado para {asset_key!r}: {existente.name} "
                    f"(use una extensión en minúsculas: {', '.join(FORMATOS)})",
                    retryable=False,
                )
        try:
            ruta = ruta_de_material(asset_key, self._dir, ajustes=AJUSTES_DE_ENVIO)
        except ErrorMaterial as exc:
            raise SendError(str(exc), retryable=False) from exc
        if not ruta.resolve().is_relative_to(self._dir.resolve()):
            raise SendError(f"el archivo {asset_key!r} queda fuera de la carpeta de materiales", retryable=False)
        tipo = FORMATOS[ruta.suffix][0]
        if ruta.stat().st_size > TAMANO_MAXIMO_BYTES[tipo]:
            raise SendError(f"el archivo {asset_key!r} supera el tamaño máximo para {tipo}", retryable=False)
        return ruta

    def _vigente(self, asset_key: str) -> str | None:
        fila = self._store.media_get(asset_key)
        if fila is None:
            return None
        media_id, expira = fila
        # Se subió a las (expira - 30 días). Sigue vigente hasta los 25 días inclusive.
        limite = expira - timedelta(days=DIAS_DE_VIGENCIA - DIAS_PARA_RENOVAR)
        return media_id if self._clock() <= limite else None

    def _candado(self, asset_key: str) -> threading.Lock:
        with self._guardia:
            return self._candados.setdefault(asset_key, threading.Lock())
