"""Aplicación web: webhook de Meta, salud y panel de asesores.

create_app(bot, meta_config) arma la app FastAPI. El ciclo de vida inicia y detiene el bot.
POST /webhook procesa los mensajes y responde 200 sin esperar a los envíos: las respuestas salen
por la cola de salida del bot, así que la respuesta a Meta no depende de WhatsApp.

Respuestas del webhook:
- Sin App Secret: 503, para que Meta reintente. Solo con CHATBOT_PERMITIR_WEBHOOK_SIN_FIRMA=1 (pruebas
  locales) se acepta sin firma, con un aviso en el log al arrancar.
- Firma inválida o ausente (con App Secret configurado): 403. Meta no debe recibir 200 de un atacante.
- JSON inválido: 200 y se registra el error, para que Meta no reintente sin fin.
- Un mensaje que el bot no pudo registrar: 500, para que Meta reintente. La deduplicación por id
  de mensaje evita procesarlo dos veces.

/panel (asesores y cursos) solo responde desde la red del centro: chatbot.web.red.

GET /salud responde solo {"estado": "ok"}. Con el token del panel, además el modo y los pendientes.
"""

import json
import logging
import os
from collections.abc import AsyncIterator, Callable, Mapping, Sequence
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from fastapi import Depends, FastAPI, Request
from fastapi.responses import PlainTextResponse, Response

from chatbot.meta.config import MetaConfig
from chatbot.meta.parse import parse_webhook
from chatbot.meta.signature import verify_signature
from chatbot.paths import ruta
from chatbot.web.cursos import build_cursos_router
from chatbot.web.panel import (
    LimitadorIntentos,
    build_panel_router,
    crear_autorizacion,
    token_de_cabecera,
    token_igual,
)
from chatbot.web.red import REDES_POR_DEFECTO, Red, SoloRedDelCentro, desde_la_red

logger = logging.getLogger(__name__)
TAMANO_MAXIMO_CUERPO = 5_000_000  # bytes; los lotes de Meta son mucho más pequeños
ENCABEZADO_FIRMA = "X-Hub-Signature-256"
ENV_PERMITIR_SIN_FIRMA = "CHATBOT_PERMITIR_WEBHOOK_SIN_FIRMA"
_VERDADERO = {"1", "true", "si", "sí", "yes", "on"}


def permitir_sin_firma_desde_entorno(entorno: Mapping[str, str] | None = None) -> bool:
    fuente = os.environ if entorno is None else entorno
    return fuente.get(ENV_PERMITIR_SIN_FIRMA, "").strip().lower() in _VERDADERO


def create_app(
    bot: Any,
    meta_config: MetaConfig,
    *,
    panel_token: str = "",
    clock: Callable[[], datetime] | None = None,
    permitir_sin_firma: bool | None = None,
    redes_panel: Sequence[Red] = REDES_POR_DEFECTO,
    catalogo: Path | None = None,
    materiales: Path | None = None,
) -> FastAPI:
    """App con webhook, /salud y /panel. `bot` cumple la forma de chatbot.bot.Bot.

    `permitir_sin_firma` (por defecto, la variable CHATBOT_PERMITIR_WEBHOOK_SIN_FIRMA) solo importa si
    no hay App Secret: acepta el webhook sin firma. Es para pruebas locales, nunca para un servidor expuesto.
    `redes_panel` son las redes que pueden abrir /panel. `catalogo` y `materiales` son el archivo y la carpeta
    que edita la sección de cursos (por defecto, los del proyecto).
    """
    reloj = clock if clock is not None else (lambda: datetime.now(timezone.utc))
    permitir = permitir_sin_firma_desde_entorno() if permitir_sin_firma is None else permitir_sin_firma
    limitador = LimitadorIntentos()

    @asynccontextmanager
    async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
        await bot.start()
        try:
            yield
        finally:
            await bot.stop()

    app = FastAPI(title="Chatbot de WhatsApp", lifespan=lifespan)
    if not meta_config.app_secret:
        if permitir:
            logger.warning(
                "%s=1 y sin CHATBOT_META_APP_SECRET: el webhook acepta mensajes SIN firma de Meta. "
                "Solo para pruebas locales.",
                ENV_PERMITIR_SIN_FIRMA,
            )
        else:
            logger.warning(
                "sin CHATBOT_META_APP_SECRET: el webhook responde 503 y no recibe mensajes hasta configurarlo"
            )

    @app.get("/webhook")
    async def verificar_webhook(request: Request) -> Response:
        """Verificación inicial de Meta: devuelve hub.challenge como texto plano."""
        modo = request.query_params.get("hub.mode", "")
        token = request.query_params.get("hub.verify_token", "")
        reto = request.query_params.get("hub.challenge", "")
        if modo == "subscribe" and reto and token_igual(token, meta_config.verify_token):
            return PlainTextResponse(reto)
        logger.warning("verificación del webhook rechazada")
        return PlainTextResponse("verificación rechazada", status_code=403)

    @app.post("/webhook")
    async def recibir_webhook(request: Request) -> Response:
        cuerpo = await request.body()
        if len(cuerpo) > TAMANO_MAXIMO_CUERPO:
            return PlainTextResponse("cuerpo demasiado grande", status_code=413)
        if not meta_config.app_secret and not permitir:
            logger.warning("webhook recibido sin App Secret configurado; se responde 503 y no se procesa")
            return PlainTextResponse("webhook no disponible: falta CHATBOT_META_APP_SECRET", status_code=503)
        if meta_config.app_secret and not verify_signature(
            meta_config.app_secret, cuerpo, request.headers.get(ENCABEZADO_FIRMA)
        ):
            logger.warning("webhook con firma inválida; se rechaza")
            return PlainTextResponse("firma inválida", status_code=403)
        try:
            payload = json.loads(cuerpo)
        except ValueError:
            logger.error("webhook con JSON inválido; se responde 200 para que Meta no reintente")
            return Response(status_code=200)

        resultado = parse_webhook(payload, phone_number_id=meta_config.phone_number_id or None)
        logger.info(
            "webhook: %d mensajes (%d sin teléfono, %d sin identificador), %d estados, %d omitidos, %d ajenos",
            len(resultado.messages),
            resultado.sin_telefono,
            resultado.sin_identificador,
            resultado.statuses,
            resultado.skipped,
            resultado.foreign,
        )
        fallos = 0
        for mensaje in resultado.messages:
            try:
                await bot.receive(mensaje)
            except Exception:
                fallos += 1
                logger.exception("no se pudo registrar un mensaje del webhook")
        if fallos:
            return PlainTextResponse("reintentar", status_code=500)
        return Response(status_code=200)

    @app.get("/salud")
    async def salud(request: Request) -> dict[str, Any]:
        """Sin el token del panel (o con uno incorrecto) solo dice que el servicio responde."""
        ip = request.client.host if request.client else "desconocida"
        cabecera = request.headers.get("authorization")
        en_la_red = desde_la_red(request.scope, redes_panel)
        if panel_token and cabecera is not None and en_la_red and limitador.espera_segundos(ip) == 0:
            if token_de_cabecera(cabecera, panel_token):
                limitador.limpiar(ip)
                return {"estado": "ok", "meta": meta_config.modo, "salidas_pendientes": bot.store.pending_count()}
            limitador.registrar_fallo(ip)
        return {"estado": "ok"}

    app.include_router(build_panel_router(bot, panel_token, reloj, limitador=limitador))
    app.include_router(
        build_cursos_router(
            bot,
            catalogo if catalogo is not None else ruta("config", "cursos.json"),
            materiales if materiales is not None else ruta("materiales"),
            [Depends(crear_autorizacion(panel_token, limitador))],
        )
    )
    app.add_middleware(SoloRedDelCentro, redes=redes_panel)
    return app
