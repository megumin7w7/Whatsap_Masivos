"""Arranque del servidor: python -m chatbot.web

Variables que se leen:
- CHATBOT_WEB_HOST (127.0.0.1 por defecto) y CHATBOT_WEB_PORT (8000 por defecto).
- CHATBOT_PROXIES_CONFIABLES: IP de los proxies cuyo X-Forwarded-For se acepta (127.0.0.1 y ::1 por defecto).
  Un proxy en otra máquina va aquí; sin él, el panel ve la IP del proxy y todos los asesores comparten el límite.
- CHATBOT_PANEL_TOKEN: sin él, el panel de asesores queda cerrado.
- CHATBOT_PANEL_REDES: redes que pueden abrir el panel (por defecto, cualquier red privada). Solo restringe.
- CHATBOT_META_*: credenciales de Meta (meta/config.py). Sin todas, el modo es simulado.
- CHATBOT_* del bot (config.py). El envío real requiere CHATBOT_MODE=live y las cuatro credenciales.

Con CHATBOT_MODE=live y credenciales incompletas el servidor no arranca (código de salida 2): no se
envía nada sin las cuatro credenciales. Con shadow u off no envía, aunque haya credenciales.
Sin CHATBOT_META_APP_SECRET el webhook responde 503 (CHATBOT_PERMITIR_WEBHOOK_SIN_FIRMA=1 solo para pruebas).
El log de acceso de uvicorn está apagado: la verificación de Meta lleva el token en la query string.
"""

import ipaddress
import logging
import os
import re
import sys
from collections.abc import Sequence
from datetime import datetime, timezone

import uvicorn

from chatbot.config import ruta_del_proyecto
from chatbot.contracts import SendError
from chatbot.meta.client import MetaClient, MetaFileSender, MetaTextSender
from chatbot.meta.config import load_meta_config
from chatbot.meta.media import MediaRegistry
from chatbot.meta.simulado import SimulatedFileSender, SimulatedTextSender, SimulatedUploader
from chatbot.web.app import create_app
from chatbot.web.panel import leer_token_panel
from chatbot.web.red import redes_del_panel

logger = logging.getLogger("chatbot.web")

ENV_PROXIES = "CHATBOT_PROXIES_CONFIABLES"
PROXIES_POR_DEFECTO = ("127.0.0.1", "::1")  # mismo valor que uvicorn usa por defecto
# Forma de nombre de host: letras, dígitos, puntos y guiones, con al menos una letra.
_PARECE_HOST = re.compile(r"(?=.*[A-Za-z])[A-Za-z0-9.-]+")


class _MediosDiferidos:
    """MediaUploader y tipo de archivo que se conectan al store del bot después de construirlo.

    build_bot necesita el uploader antes de crear el store, pero el registro de media usa
    ese mismo store (media_cache). Así solo hay una conexión a la base.
    """

    def __init__(self) -> None:
        self.registro: MediaRegistry | None = None

    def _listo(self) -> MediaRegistry:
        if self.registro is None:
            raise SendError("el registro de archivos todavía no está listo", retryable=True)
        return self.registro

    def ensure_uploaded(self, asset_key: str) -> str:
        return self._listo().ensure_uploaded(asset_key)

    def kind_of(self, asset_key: str) -> str:
        return self._listo().kind_of(asset_key)


def proxies_confiables(valor: str | None) -> list[str]:
    """Convierte CHATBOT_PROXIES_CONFIABLES en la lista de IP cuyo X-Forwarded-For se acepta (SUPUESTOS #71).

    Sin valor, o solo con espacios, vale 127.0.0.1 y ::1, como antes de existir la variable. Cada entrada
    debe ser una IP sola, IPv4 o IPv6. Se rechazan "*" (con él, cualquier cliente podría fingir su IP), las
    redes (CIDR) y los nombres de host: el servidor compara la IP de la conexión y no resuelve nombres.
    Un valor inválido lanza ValueError con el motivo.
    """
    if valor is None or not valor.strip():
        return list(PROXIES_POR_DEFECTO)
    lista: list[str] = []
    for entrada in valor.split(","):
        texto = entrada.strip()
        if not texto:
            raise ValueError("CHATBOT_PROXIES_CONFIABLES tiene una entrada vacía: revise las comas sobrantes.")
        if texto == "*":
            raise ValueError(
                "CHATBOT_PROXIES_CONFIABLES no acepta '*': con él, cualquier cliente podría fingir su IP. "
                "Liste la IP de cada proxy."
            )
        if "/" in texto:
            raise ValueError(
                f"CHATBOT_PROXIES_CONFIABLES no acepta redes ({texto!r}): liste IP sueltas, una por proxy."
            )
        try:
            lista.append(str(ipaddress.ip_address(texto)))
        except ValueError:
            if _PARECE_HOST.fullmatch(texto):
                raise ValueError(
                    f"CHATBOT_PROXIES_CONFIABLES no acepta nombres de host ({texto!r}): escriba la IP del proxy."
                ) from None
            raise ValueError(
                f"CHATBOT_PROXIES_CONFIABLES: {texto!r} no es una IP válida (IPv4 o IPv6)."
            ) from None
    return lista


def main(argv: Sequence[str] | None = None) -> int:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    # Import tardío: el bot se arma aquí, no al importar el paquete web.
    from chatbot.bot import build_bot
    from chatbot.config import load_settings

    try:
        settings = load_settings()
        meta = load_meta_config()
        proxies = proxies_confiables(os.environ.get(ENV_PROXIES))
        redes = redes_del_panel()
    except ValueError as exc:
        logger.error("configuración inválida, el servidor no arranca: %s", exc)
        return 2
    if settings.mode == "live" and meta.modo == "simulado":
        logger.error(
            "CHATBOT_MODE=live pero faltan %s. El servidor no arranca: sin las cuatro credenciales no hay envío real.",
            ", ".join(meta.faltantes()),
        )
        return 2

    medios = _MediosDiferidos()
    cliente: MetaClient | None = None
    if meta.modo == "real":
        cliente = MetaClient(meta)
        text_sender = MetaTextSender(cliente)
        file_sender = MetaFileSender(cliente, medios.kind_of)
        uploader = medios
    else:
        text_sender = SimulatedTextSender()
        file_sender = SimulatedFileSender()
        uploader = SimulatedUploader()

    try:
        bot = build_bot(settings, text_sender=text_sender, file_sender=file_sender, uploader=uploader)
    except ValueError as exc:
        logger.error("el bot no arranca: %s", exc)
        return 2
    if cliente is not None:
        medios.registro = MediaRegistry(
            bot.store,
            cliente,
            ruta_del_proyecto(meta.materiales_dir),
            lambda: datetime.now(timezone.utc),
        )
        medios.registro.olvidar_reemplazados()

    token = leer_token_panel()
    if not token:
        logger.warning("panel de asesores cerrado: falta CHATBOT_PANEL_TOKEN")
    if settings.mode != "live" or settings.kill_switch:
        logger.warning(
            "CHATBOT_MODE=%s, kill_switch=%s: el bot no envía mensajes en este modo",
            settings.mode,
            settings.kill_switch,
        )
    app = create_app(
        bot,
        meta,
        panel_token=token,
        redes_panel=redes,
        catalogo=ruta_del_proyecto(settings.catalog_path),
        materiales=ruta_del_proyecto(meta.materiales_dir),
    )
    host = os.environ.get("CHATBOT_WEB_HOST", "127.0.0.1").strip() or "127.0.0.1"
    port = int(os.environ.get("CHATBOT_WEB_PORT", "8000"))
    logger.info("servidor en http://%s:%d (Meta: %s)", host, port, meta.modo)
    # access_log=False: el acceso registraría la query string del webhook, con hub.verify_token (H-12).
    # Solo los proxies de la lista pueden declarar la IP del cliente con X-Forwarded-For (RG-1).
    uvicorn.run(
        app,
        host=host,
        port=port,
        log_level="info",
        access_log=False,
        proxy_headers=True,
        forwarded_allow_ips=",".join(proxies),
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
