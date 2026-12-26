"""Panel de asesores: casos abiertos, tomar un chat, ver lo que escribió el cliente durante la pausa,
devolverlo al bot y escribir a mano.

Acceso con token de portador (CHATBOT_PANEL_TOKEN). Sin token configurado, el panel queda cerrado
(403 en todas sus rutas). Tras 10 intentos fallidos desde una misma IP en un minuto, responde 429
(LimitadorIntentos). El texto de un asesor entra a la cola de salida, igual que las respuestas del bot.
Solo se encola si el chat está tomado, si el cliente tiene teléfono (un chat solo con BSUID no se puede
responder desde aquí: SUPUESTOS #46) y si siguen abiertas las 24 horas desde el último mensaje del cliente
(SUPUESTOS #14). Un texto con cifras exige confirmar_cifras=true (H-17).
"""

import hmac
import logging
import math
import os
import re
import threading
import time
import unicodedata
from collections import deque
from collections.abc import Callable, Mapping
from datetime import datetime, timedelta
from typing import Any

from fastapi import APIRouter, Depends, Header, HTTPException, Path, Request
from fastapi.responses import HTMLResponse
from pydantic import BaseModel, Field

from chatbot.contracts import OutboundText
from chatbot.store import from_db
from chatbot.web.cursos_pagina import HTML_CURSOS, JS_CURSOS

logger = logging.getLogger(__name__)

ENV_TOKEN = "CHATBOT_PANEL_TOKEN"
PATRON_CHAT = r"^(?:[0-9]{5,20}|[A-Za-z]{2}\.[A-Za-z0-9]{5,60}|sin-identificador-[0-9a-f]{16})$"
LIMITE_TEXTO = 1000
VENTANA_HORAS = 24  # ASSUMPTION/verificado: ventana de atención al cliente de Meta (SUPUESTOS #14)
SIN_TOKEN = "Panel cerrado: falta CHATBOT_PANEL_TOKEN."
INTENTOS_MAXIMOS = 10  # intentos fallidos de token por IP dentro de la ventana
VENTANA_INTENTOS_SEGUNDOS = 60.0
MENSAJES_POR_CHAT = 200  # mensajes recientes que devuelve GET /panel/chats/{id}/mensajes
CODIGO_CIFRAS = "cifras_sin_confirmar"
# Palabras de número en español (sin acentos). "uno" y "una" no cuentan: son demasiado comunes.
PALABRAS_NUMERO = frozenset(
    {
        "cero", "dos", "tres", "cuatro", "cinco", "seis", "siete", "ocho", "nueve", "diez", "once", "doce",
        "trece", "catorce", "quince", "dieciseis", "diecisiete", "dieciocho", "diecinueve", "veinte",
        "veintiuno", "veintiuna", "veintidos", "veintitres", "veinticuatro", "veinticinco", "veintiseis",
        "veintisiete", "veintiocho", "veintinueve", "treinta", "cuarenta", "cincuenta", "sesenta", "setenta",
        "ochenta", "noventa", "cien", "ciento", "cientos", "cientas", "doscientos", "doscientas",
        "trescientos", "trescientas", "cuatrocientos", "cuatrocientas", "quinientos", "quinientas",
        "seiscientos", "seiscientas", "setecientos", "setecientas", "ochocientos", "ochocientas",
        "novecientos", "novecientas", "mil", "millon", "millones",
    }
)


class MensajeManual(BaseModel):
    texto: str = Field(min_length=1, max_length=LIMITE_TEXTO)
    # El texto trae cifras: el asesor confirma que coinciden con la ficha aprobada del curso.
    confirmar_cifras: bool = False


def leer_token_panel(entorno: Mapping[str, str] | None = None) -> str:
    fuente = os.environ if entorno is None else entorno
    return fuente.get(ENV_TOKEN, "").strip()


def token_igual(recibido: str, esperado: str) -> bool:
    """Comparación en tiempo constante. Un token esperado vacío nunca coincide."""
    return bool(esperado) and hmac.compare_digest(recibido.encode("utf-8"), esperado.encode("utf-8"))


def token_de_cabecera(cabecera: str | None, esperado: str) -> bool:
    """True si la cabecera Authorization trae 'Bearer <token>' con el token esperado."""
    esquema, _, credencial = (cabecera or "").partition(" ")
    return esquema.lower() == "bearer" and token_igual(credencial.strip(), esperado)


def trae_cifras(texto: str) -> bool:
    """¿El texto trae cifras: dígitos o palabras de número ("novecientos", "cinco")?"""
    if re.search(r"\d", texto):
        return True
    sin_acentos = "".join(c for c in unicodedata.normalize("NFKD", texto.lower()) if not unicodedata.combining(c))
    return any(palabra in PALABRAS_NUMERO for palabra in re.findall(r"[a-z]+", sin_acentos))


class LimitadorIntentos:
    """Cuenta los intentos fallidos de token por IP. Con `maximo` fallos dentro de la ventana, la IP espera."""

    _PURGA_A_PARTIR_DE = 10_000  # IPs distintas con fallos antes de limpiar las vencidas de todas

    def __init__(
        self,
        maximo: int = INTENTOS_MAXIMOS,
        ventana: float = VENTANA_INTENTOS_SEGUNDOS,
        reloj: Callable[[], float] = time.monotonic,
    ) -> None:
        self._maximo = maximo
        self._ventana = ventana
        self._reloj = reloj
        self._fallos: dict[str, deque[float]] = {}
        self._lock = threading.Lock()

    def espera_segundos(self, ip: str) -> float:
        """Segundos que faltan para que la IP pueda intentarlo otra vez; 0 si puede."""
        with self._lock:
            fallos = self._purgar(ip)
            if len(fallos) < self._maximo:
                return 0.0
            return max(0.0, fallos[0] + self._ventana - self._reloj())

    def registrar_fallo(self, ip: str) -> None:
        with self._lock:
            self._purgar(ip)
            self._fallos.setdefault(ip, deque()).append(self._reloj())
            if len(self._fallos) > self._PURGA_A_PARTIR_DE:
                for otra in list(self._fallos):
                    self._purgar(otra)

    def limpiar(self, ip: str) -> None:
        """Un acceso correcto borra los fallos de esa IP."""
        with self._lock:
            self._fallos.pop(ip, None)

    def _purgar(self, ip: str) -> deque[float]:
        """Llamar con el lock tomado. Quita los fallos fuera de la ventana y devuelve los que quedan."""
        fallos = self._fallos.get(ip)
        if fallos is None:
            return deque()
        limite = self._reloj() - self._ventana
        while fallos and fallos[0] <= limite:
            fallos.popleft()
        if not fallos:
            del self._fallos[ip]
        return fallos


def _ip(request: Request) -> str:
    return request.client.host if request.client else "desconocida"


def _cerrar_casos(store: Any, chat_id: str) -> int:
    """Marca como cerrados los casos abiertos del chat y devuelve cuántos cerró."""
    return int(store.close_handoffs(chat_id))


def crear_autorizacion(token: str, intentos: LimitadorIntentos) -> Callable[..., None]:
    """Dependencia de FastAPI que exige el token del panel. La usan todas las rutas con datos."""

    def autorizar(request: Request, authorization: str | None = Header(default=None)) -> None:
        if not token:
            raise HTTPException(status_code=403, detail=SIN_TOKEN)
        ip = _ip(request)
        espera = intentos.espera_segundos(ip)
        if espera > 0:
            raise HTTPException(
                status_code=429,
                detail="Demasiados intentos fallidos desde esta conexión. Espere un minuto.",
                headers={"Retry-After": str(math.ceil(espera))},
            )
        if not token_de_cabecera(authorization, token):
            intentos.registrar_fallo(ip)
            raise HTTPException(
                status_code=401,
                detail="Token de asesor inválido.",
                headers={"WWW-Authenticate": "Bearer"},
            )
        intentos.limpiar(ip)

    return autorizar


def build_panel_router(
    bot: Any, token: str, reloj: Callable[[], datetime], *, limitador: LimitadorIntentos | None = None
) -> APIRouter:
    """Rutas del panel. `reloj` devuelve la hora actual aware (UTC). `limitador` se comparte con /salud."""
    router = APIRouter(prefix="/panel", tags=["panel"])
    protegida = [Depends(crear_autorizacion(token, limitador if limitador is not None else LimitadorIntentos()))]

    @router.get("/", response_class=HTMLResponse)
    async def pagina() -> HTMLResponse:
        if not token:
            raise HTTPException(status_code=403, detail=SIN_TOKEN)
        return HTMLResponse(PAGINA_PANEL, headers={"Cache-Control": "no-store"})

    @router.get("/casos", dependencies=protegida)
    async def casos() -> dict[str, Any]:
        lista = []
        for caso in bot.store.open_handoffs():
            estado = bot.store.load_state(caso["chat_id"])
            lista.append(
                {
                    "chat_id": caso["chat_id"],
                    "motivo": caso["reason"],
                    "resumen": caso["summary"],
                    "abierto_desde": caso["created_at"],
                    "curso": estado.course_id,
                    "tomado": estado.bot_paused,
                }
            )
        return {"casos": lista}

    @router.get("/pausados", dependencies=protegida)
    async def pausados() -> dict[str, Any]:
        """Chats que un asesor tomó, con cuántos mensajes llegaron del cliente desde la pausa."""
        lista = []
        for estado in bot.store.chats_pausados():
            lista.append(
                {
                    "chat_id": estado.chat_id,
                    "pausado_desde": estado.pausado_desde.isoformat() if estado.pausado_desde else None,
                    "mensajes_desde_pausa": bot.store.contar_mensajes_desde(estado.chat_id, estado.pausado_desde),
                }
            )
        return {"chats": lista}

    @router.get("/chats/{chat_id}/mensajes", dependencies=protegida)
    async def mensajes_del_chat(chat_id: str = Path(pattern=PATRON_CHAT)) -> dict[str, Any]:
        """Mensajes que el cliente envió desde que el asesor tomó el chat (los más recientes)."""
        estado = bot.store.load_state(chat_id)
        if not estado.bot_paused:
            return {"chat_id": chat_id, "tomado": False, "mensajes": []}
        filas = bot.store.mensajes_desde(chat_id, estado.pausado_desde, MENSAJES_POR_CHAT)
        return {
            "chat_id": chat_id,
            "tomado": True,
            "pausado_desde": estado.pausado_desde.isoformat() if estado.pausado_desde else None,
            "mensajes": [
                {
                    "id": fila["external_id"],
                    "recibido": from_db(fila["received_at"]).isoformat(),
                    "tipo": fila["kind"],
                    "texto": fila["text"],
                }
                for fila in filas
            ],
        }

    @router.post("/chats/{chat_id}/tomar", dependencies=protegida)
    async def tomar(chat_id: str = Path(pattern=PATRON_CHAT)) -> dict[str, Any]:
        estado = bot.store.load_state(chat_id)
        if not estado.bot_paused:
            estado.pausado_desde = reloj()
        estado.bot_paused = True
        bot.store.save_state(estado)
        logger.info("un asesor tomó un chat")
        return {"chat_id": chat_id, "bot_pausado": True}

    @router.post("/chats/{chat_id}/devolver", dependencies=protegida)
    async def devolver(chat_id: str = Path(pattern=PATRON_CHAT)) -> dict[str, Any]:
        estado = bot.store.load_state(chat_id)
        estado.bot_paused = False
        estado.pausado_desde = None
        estado.handoff_open = False
        bot.store.save_state(estado)
        cerrados = _cerrar_casos(bot.store, chat_id)
        logger.info("un chat volvió al bot; casos cerrados: %d", cerrados)
        return {"chat_id": chat_id, "bot_pausado": False, "casos_cerrados": cerrados}

    @router.post("/chats/{chat_id}/mensaje", dependencies=protegida)
    async def mensaje(cuerpo: MensajeManual, chat_id: str = Path(pattern=PATRON_CHAT)) -> dict[str, Any]:
        texto = cuerpo.texto.strip()
        if not texto:
            raise HTTPException(status_code=422, detail="El texto está vacío.")
        cifras = trae_cifras(texto)
        if cifras and not cuerpo.confirmar_cifras:
            raise HTTPException(
                status_code=422,
                detail={
                    "codigo": CODIGO_CIFRAS,
                    "mensaje": "El texto trae cifras. Revise que coincidan con la ficha aprobada del curso "
                    "y vuelva a enviarlo confirmándolo.",
                },
            )
        estado = bot.store.load_state(chat_id)
        if not estado.bot_paused:
            raise HTTPException(status_code=409, detail="Tome el chat antes de escribirle al cliente.")
        if not chat_id.isdigit():
            raise HTTPException(
                status_code=409,
                detail="Este cliente no tiene teléfono visible (solo identificador de usuario de Meta): "
                "el panel no puede escribirle.",
            )
        ahora = reloj()
        ultimo = estado.last_inbound_at
        if ultimo is None or ahora - ultimo > timedelta(hours=VENTANA_HORAS):
            raise HTTPException(
                status_code=409,
                detail="Pasaron más de 24 horas desde el último mensaje del cliente. "
                "Solo se puede escribir con una plantilla aprobada por Meta (todavía no implementado).",
            )
        bot.store.apply_batch(
            chat_id,
            estado,
            [],
            "asesor",
            [OutboundText(chat_id=chat_id, body=texto)],
            [],
            [],
            ahora,
        )
        if cifras:
            logger.info("texto manual con cifras encolado tras la confirmación del asesor")
        return {"chat_id": chat_id, "estado": "encolado"}

    return router


# Cadena "raw": sin la r, Python convierte los \n del JavaScript en saltos reales y el script no carga.
PAGINA_PANEL = (
    r"""<!doctype html>
<html lang="es">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="robots" content="noindex">
<title>Panel de asesores</title>
<style>
body { font-family: system-ui, sans-serif; margin: 0; padding: 16px; background: #f4f4f4; color: #1d1d1d; }
h1 { font-size: 20px; margin: 0 0 12px; }
.barra { display: flex; gap: 8px; align-items: center; flex-wrap: wrap; margin-bottom: 12px; }
.caso { background: #fff; border: 1px solid #d0d0d0; border-radius: 8px; padding: 12px; margin-bottom: 10px; }
.caso h2 { font-size: 16px; margin: 0 0 6px; }
.resumen { white-space: pre-wrap; margin: 6px 0; }
.detalle { color: #555; font-size: 13px; }
.mensaje { border-top: 1px solid #eee; padding: 4px 0; font-size: 14px; white-space: pre-wrap; }
.aviso { color: #a10000; min-height: 1.2em; position: sticky; top: 0; background: #f4f4f4; padding: 6px 0; margin: 0; }
textarea { width: 100%; box-sizing: border-box; min-height: 56px; margin-top: 6px; }
button { padding: 6px 10px; margin: 4px 4px 0 0; }
summary { cursor: pointer; font-size: 16px; }
h3 { font-size: 15px; margin: 16px 0 6px; }
.campo { display: block; margin: 8px 0 2px; font-size: 14px; }
.campo input { display: block; width: 100%; box-sizing: border-box; padding: 6px; margin-top: 2px; }
.ok { color: #17692c; }
.falta { color: #a10000; }
.reinicio { background: #fff3cd; border: 1px solid #e0c36a; border-radius: 6px; padding: 8px; }
.revision { background: #f4f4f4; border-radius: 6px; padding: 8px; overflow-wrap: anywhere; }
</style>
</head>
<body>
<div class="barra">
  <label>Token de asesor <input id="token" type="password" autocomplete="off"></label>
  <button id="cargar" type="button">Cargar</button>
  <button id="ver-chats" type="button">Chats</button>
  <button id="ver-cursos" type="button">Cursos</button>
</div>
<p id="aviso" class="aviso" role="status"></p>
<section id="vista-chats">
<h1>Casos abiertos</h1>
<div id="casos"></div>
<h1>Chats tomados: mensajes del cliente desde la pausa</h1>
<div id="pausados"></div>
</section>
@@HTML_CURSOS@@
<script>
(function () {
  "use strict";
  var tokenEl = document.getElementById("token");
  var avisoEl = document.getElementById("aviso");
  var casosEl = document.getElementById("casos");
  var pausadosEl = document.getElementById("pausados");

  function aviso(texto) { avisoEl.textContent = texto || ""; }

  function pedir(metodo, ruta, cuerpo) {
    var opciones = { method: metodo, headers: { "Authorization": "Bearer " + tokenEl.value } };
    if (cuerpo !== undefined) {
      var esArchivo = cuerpo instanceof Blob;
      opciones.headers["Content-Type"] = esArchivo ? "application/octet-stream" : "application/json";
      opciones.body = esArchivo ? cuerpo : JSON.stringify(cuerpo);
    }
    return fetch(ruta, opciones).then(function (r) {
      return r.json().catch(function () { return {}; }).then(function (datos) {
        if (!r.ok) {
          var error = new Error("No se pudo completar la acción.");
          if (typeof datos.detail === "string") {
            error.message = datos.detail;
          } else if (datos.detail && typeof datos.detail === "object") {
            error.message = datos.detail.mensaje || error.message;
            error.codigo = datos.detail.codigo;
          }
          throw error;
        }
        return datos;
      });
    });
  }

  function boton(texto, alHacerClic) {
    var b = document.createElement("button");
    b.type = "button";
    b.textContent = texto;
    b.addEventListener("click", alHacerClic);
    return b;
  }

  function accion(nombre, chatId) {
    pedir("POST", "/panel/chats/" + encodeURIComponent(chatId) + "/" + nombre)
      .then(function () { aviso(""); cargar(); })
      .catch(function (e) { aviso(e.message); });
  }

  function enviarTexto(chatId, area, confirmado) {
    var texto = area.value.trim();
    if (!texto) { aviso("Escriba un texto antes de enviar."); return; }
    var cuerpo = { texto: texto };
    if (confirmado) { cuerpo.confirmar_cifras = true; }
    pedir("POST", "/panel/chats/" + encodeURIComponent(chatId) + "/mensaje", cuerpo)
      .then(function () { area.value = ""; aviso("Mensaje encolado para el cliente."); })
      .catch(function (e) {
        if (e.codigo === "cifras_sin_confirmar" && !confirmado) {
          if (window.confirm(e.message + "\n\n¿Lo envío de todas formas?")) { enviarTexto(chatId, area, true); }
          return;
        }
        aviso(e.message);
      });
  }

  function renderCasos(lista) {
    casosEl.textContent = "";
    if (!lista.length) {
      var vacio = document.createElement("p");
      vacio.textContent = "No hay casos abiertos.";
      casosEl.appendChild(vacio);
      return;
    }
    lista.forEach(function (caso) {
      var div = document.createElement("div");
      div.className = "caso";
      var titulo = document.createElement("h2");
      titulo.textContent = "Chat " + caso.chat_id + (caso.tomado ? " (tomado por un asesor)" : "");
      var detalle = document.createElement("div");
      detalle.className = "detalle";
      detalle.textContent = "Motivo: " + caso.motivo + " | Curso: " + (caso.curso || "sin curso") + " | Desde: " + caso.abierto_desde;
      var resumen = document.createElement("div");
      resumen.className = "resumen";
      resumen.textContent = caso.resumen;
      var area = document.createElement("textarea");
      area.maxLength = 1000;
      area.placeholder = "Escriba el mensaje para el cliente";
      div.appendChild(titulo);
      div.appendChild(detalle);
      div.appendChild(resumen);
      div.appendChild(boton("Tomar chat", function () { accion("tomar", caso.chat_id); }));
      div.appendChild(boton("Devolver al bot", function () { accion("devolver", caso.chat_id); }));
      div.appendChild(area);
      div.appendChild(boton("Enviar", function () { enviarTexto(caso.chat_id, area, false); }));
      casosEl.appendChild(div);
    });
  }

  function verMensajes(chatId, contenedor) {
    pedir("GET", "/panel/chats/" + encodeURIComponent(chatId) + "/mensajes")
      .then(function (datos) {
        contenedor.textContent = "";
        if (!datos.mensajes.length) {
          contenedor.textContent = "Ningún mensaje nuevo del cliente desde que se tomó el chat.";
          return;
        }
        datos.mensajes.forEach(function (m) {
          var linea = document.createElement("div");
          linea.className = "mensaje";
          linea.textContent = m.recibido + " [" + m.tipo + "] " + (m.texto || "(sin texto)");
          contenedor.appendChild(linea);
        });
      })
      .catch(function (e) { aviso(e.message); });
  }

  function renderPausados(lista) {
    pausadosEl.textContent = "";
    if (!lista.length) {
      var vacio = document.createElement("p");
      vacio.textContent = "No hay chats tomados.";
      pausadosEl.appendChild(vacio);
      return;
    }
    lista.forEach(function (chat) {
      var div = document.createElement("div");
      div.className = "caso";
      var titulo = document.createElement("h2");
      titulo.textContent = "Chat " + chat.chat_id;
      var detalle = document.createElement("div");
      detalle.className = "detalle";
      detalle.textContent = "Mensajes del cliente desde que se tomó: " + chat.mensajes_desde_pausa;
      var contenedor = document.createElement("div");
      div.appendChild(titulo);
      div.appendChild(detalle);
      div.appendChild(contenedor);
      pausadosEl.appendChild(div);
      verMensajes(chat.chat_id, contenedor);
    });
  }

  function cargar() {
    pedir("GET", "/panel/casos")
      .then(function (datos) { renderCasos(datos.casos); aviso(""); })
      .catch(function (e) { aviso(e.message); });
    pedir("GET", "/panel/pausados")
      .then(function (datos) { renderPausados(datos.chats); })
      .catch(function (e) { aviso(e.message); });
  }

  document.getElementById("cargar").addEventListener("click", cargar);
  setInterval(function () {
    // Sin refrescar mientras un asesor escribe: al redibujar la lista se perdería su texto.
    var escribiendo = Array.prototype.some.call(casosEl.querySelectorAll("textarea"), function (a) { return a.value; });
    if (tokenEl.value && !escribiendo) { cargar(); }
  }, 20000);
@@JS_CURSOS@@
})();
</script>
</body>
</html>
""".replace("@@HTML_CURSOS@@", HTML_CURSOS).replace("@@JS_CURSOS@@", JS_CURSOS)
)
