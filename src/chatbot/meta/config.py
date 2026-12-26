"""Configuración de la conexión con Meta (WhatsApp Cloud API).

Los secretos se leen solo de variables de entorno CHATBOT_META_*. No se escriben en el
repositorio ni en el log, y no aparecen en repr().

Modo "real": están las cuatro credenciales (App Secret, verify token, token de acceso e id del
número de teléfono). Modo "simulado": falta alguna. El bot no llama a Meta y el log lo avisa.
"""

from __future__ import annotations

import logging
import os
import re
from collections.abc import Mapping
from dataclasses import dataclass, field
from urllib.parse import urlsplit

from chatbot.paths import ruta

logger = logging.getLogger(__name__)

PREFIJO = "CHATBOT_META_"
# ASSUMPTION (SUPUESTOS #40 y #61): v26.0 es la versión más reciente de la tabla de Meta, publicada el
# 29 de julio de 2026 y sin fecha de vencimiento. Verificado el 24 de diciembre de 2026 en
# https://developers.facebook.com/docs/graph-api/changelog/versions. v23.0 vence el 8 de octubre de 2027.
VERSION_POR_DEFECTO = "v26.0"
URL_POR_DEFECTO = "https://graph.facebook.com"
CREDENCIALES = ("APP_SECRET", "VERIFY_TOKEN", "ACCESS_TOKEN", "PHONE_NUMBER_ID")
_VERSION_RE = re.compile(r"^v[0-9]+\.[0-9]+$")
_SOLO_DIGITOS = re.compile(r"^[0-9]+$")
_HOSTS_LOCALES = ("127.0.0.1", "localhost")


def materiales_por_defecto() -> str:
    """Carpeta de materiales por defecto: paths.ruta("materiales"), de la raíz del proyecto (CHATBOT_RAIZ).

    Se calcula al llamarla y no al importar el módulo, igual que SettingsMateriales.carpeta (materiales.py).
    Así no depende de la carpeta desde la que se ejecuta el comando.
    """
    return str(ruta("materiales"))


@dataclass(frozen=True)
class MetaConfig:
    app_secret: str = field(default="", repr=False)
    verify_token: str = field(default="", repr=False)
    access_token: str = field(default="", repr=False)
    phone_number_id: str = ""
    graph_version: str = VERSION_POR_DEFECTO
    base_url: str = URL_POR_DEFECTO
    materiales_dir: str = field(default_factory=materiales_por_defecto)

    def faltantes(self) -> tuple[str, ...]:
        """Nombres de las variables que faltan. Nunca devuelve valores."""
        presentes = {
            "APP_SECRET": bool(self.app_secret),
            "VERIFY_TOKEN": bool(self.verify_token),
            "ACCESS_TOKEN": bool(self.access_token),
            "PHONE_NUMBER_ID": bool(self.phone_number_id),
        }
        return tuple(PREFIJO + nombre for nombre in CREDENCIALES if not presentes[nombre])

    @property
    def modo(self) -> str:
        return "simulado" if self.faltantes() else "real"

    @property
    def raiz_graph(self) -> str:
        """Prefijo de la Graph API, por ejemplo https://graph.facebook.com/v26.0."""
        return f"{self.base_url.rstrip('/')}/{self.graph_version}"


def validate_meta_config(config: MetaConfig) -> None:
    """Falla en voz alta si la configuración no tiene sentido."""
    if not _VERSION_RE.match(config.graph_version):
        raise ValueError(f"CHATBOT_META_GRAPH_VERSION debe tener la forma v26.0, no {config.graph_version!r}")
    partes = urlsplit(config.base_url)
    es_https = partes.scheme == "https" and bool(partes.hostname)
    es_local = partes.scheme == "http" and partes.hostname in _HOSTS_LOCALES
    if not (es_https or es_local):
        raise ValueError("CHATBOT_META_BASE_URL debe usar https (http solo en 127.0.0.1 o localhost, para pruebas)")
    if config.phone_number_id and not _SOLO_DIGITOS.match(config.phone_number_id):
        raise ValueError("CHATBOT_META_PHONE_NUMBER_ID debe contener solo dígitos")
    if not config.materiales_dir:
        raise ValueError("CHATBOT_META_MATERIALES_DIR no puede estar vacío")


def load_meta_config(environ: Mapping[str, str] | None = None) -> MetaConfig:
    """Lee CHATBOT_META_* del entorno (o de un mapa de prueba) y avisa en el log si el modo es simulado."""
    entorno = os.environ if environ is None else environ

    def leer(nombre: str, defecto: str = "") -> str:
        return entorno.get(PREFIJO + nombre, "").strip() or defecto

    config = MetaConfig(
        app_secret=leer("APP_SECRET"),
        verify_token=leer("VERIFY_TOKEN"),
        access_token=leer("ACCESS_TOKEN"),
        phone_number_id=leer("PHONE_NUMBER_ID"),
        graph_version=leer("GRAPH_VERSION", VERSION_POR_DEFECTO),
        base_url=leer("BASE_URL", URL_POR_DEFECTO),
        materiales_dir=leer("MATERIALES_DIR", materiales_por_defecto()),
    )
    validate_meta_config(config)
    if config.modo == "simulado":
        logger.warning(
            "Meta en modo SIMULADO: faltan %s. El bot no llama a Meta ni envía mensajes por la API.",
            ", ".join(config.faltantes()),
        )
    else:
        logger.info("Meta en modo real con la Cloud API %s.", config.graph_version)
    return config
