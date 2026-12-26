"""El panel solo responde desde la red del centro (decisión de Luis, 2026-12-26; SUPUESTOS #72).

La dirección pública que Meta necesita para /webhook llega al mismo servidor, así que el corte va aquí y no
depende de cómo se configure el proxy o el túnel. Una petición a /panel pasa solo si se cumplen las tres:

1. La IP de la conexión (la que deja uvicorn tras aplicar los proxies confiables) es de una red permitida.
2. Toda IP que declaren las cabeceras de proxy también lo es. Un túnel en la misma PC conecta desde 127.0.0.1,
   pero declara la IP pública del visitante.
3. El nombre pedido (Host) es local: una IP permitida, localhost, un nombre sin puntos o uno terminado en
   .local, .lan, .home.arpa o .internal. Un dominio público no abre el panel aunque el proxy no declare IP.

Se revisa antes de leer el cuerpo. Todo lo que no se entiende se rechaza.
"""

import ipaddress
import json
import logging
import os
import re
from collections.abc import Mapping, Sequence
from typing import Any

logger = logging.getLogger(__name__)

ENV_REDES = "CHATBOT_PANEL_REDES"
FUERA_DE_LA_RED = "El panel solo se abre desde la red del centro."
Red = ipaddress.IPv4Network | ipaddress.IPv6Network

_LOOPBACK: tuple[Red, ...] = (ipaddress.ip_network("127.0.0.0/8"), ipaddress.ip_network("::1/128"))
_PRIVADAS: tuple[Red, ...] = tuple(
    ipaddress.ip_network(r) for r in ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16", "fc00::/7", "fe80::/10")
)
REDES_POR_DEFECTO: tuple[Red, ...] = _LOOPBACK + _PRIVADAS
_CABECERAS_DE_IP = (b"x-forwarded-for", b"x-real-ip", b"cf-connecting-ip", b"cf-connecting-ipv6", b"true-client-ip")
_SUFIJOS_LOCALES = (".local", ".lan", ".home.arpa", ".internal")
_FOR = re.compile(r"for=([^;,]*)", re.IGNORECASE)


def redes_del_panel(entorno: Mapping[str, str] | None = None) -> tuple[Red, ...]:
    """Redes que pueden abrir el panel. Sin CHATBOT_PANEL_REDES, cualquier red privada.

    La variable solo sirve para restringir más (por ejemplo "192.168.1.0/24"): una red pública se rechaza.
    La propia PC del servidor siempre entra.
    """
    valor = (os.environ if entorno is None else entorno).get(ENV_REDES, "").strip()
    if not valor:
        return REDES_POR_DEFECTO
    redes: list[Red] = list(_LOOPBACK)
    for parte in valor.split(","):
        texto = parte.strip()
        try:
            red = ipaddress.ip_network(texto)
        except ValueError:
            raise ValueError(f"{ENV_REDES}: {texto!r} no es una red válida; por ejemplo: 192.168.1.0/24") from None
        if not any(red.version == p.version and red.subnet_of(p) for p in REDES_POR_DEFECTO):  # type: ignore[arg-type]
            raise ValueError(f"{ENV_REDES}: {texto} no es una red privada; el panel no se abre a internet")
        redes.append(red)
    return tuple(redes)


def ip_permitida(texto: str, redes: Sequence[Red]) -> bool:
    limpio = texto.strip().strip('"')
    if limpio.startswith("["):  # [IPv6] o [IPv6]:puerto
        limpio = limpio[1:].partition("]")[0]
    try:
        ip = ipaddress.ip_address(limpio.partition("%")[0])
    except ValueError:
        return False
    if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped is not None:
        ip = ip.ipv4_mapped
    return any(ip in red for red in redes)


def host_local(host: str, redes: Sequence[Red]) -> bool:
    texto = host.strip().lower()
    if texto.startswith("["):
        return ip_permitida(texto, redes)
    nombre = texto.partition(":")[0].rstrip(".")
    if not nombre:
        return False
    if nombre.replace(".", "").isdigit():
        return ip_permitida(nombre, redes)
    return "." not in nombre or nombre.endswith(_SUFIJOS_LOCALES)


def desde_la_red(scope: Mapping[str, Any], redes: Sequence[Red]) -> bool:
    """¿La petición viene de una red permitida, sin haber pasado por internet?"""
    cliente = scope.get("client")
    if not cliente or not ip_permitida(str(cliente[0]), redes):
        return False
    hosts = 0
    for nombre, crudo in scope["headers"]:
        valor = crudo.decode("latin-1")
        if nombre in _CABECERAS_DE_IP:
            if not all(ip_permitida(ip, redes) for ip in valor.split(",")):
                return False
        elif nombre == b"forwarded":
            declaradas = _FOR.findall(valor)
            if not declaradas or not all(ip_permitida(ip, redes) for ip in declaradas):
                return False
        elif nombre == b"host":
            hosts += 1
            if not host_local(valor, redes):
                return False
    return hosts == 1


class SoloRedDelCentro:
    """Middleware ASGI: responde 403 a todo /panel pedido desde fuera de las redes permitidas."""

    def __init__(self, app: Any, redes: Sequence[Red]) -> None:
        self._app = app
        self._redes = redes

    async def __call__(self, scope: Any, receive: Any, send: Any) -> None:
        ruta = scope.get("path", "")
        es_panel = scope["type"] in ("http", "websocket") and (ruta == "/panel" or ruta.startswith("/panel/"))
        if not es_panel or desde_la_red(scope, self._redes):
            await self._app(scope, receive, send)
            return
        logger.warning("petición al panel desde fuera de la red del centro; se rechaza")
        if scope["type"] == "websocket":
            await send({"type": "websocket.close", "code": 1008})
            return
        cuerpo = json.dumps({"detail": FUERA_DE_LA_RED}, ensure_ascii=False).encode("utf-8")
        cabeceras = [(b"content-type", b"application/json"), (b"content-length", str(len(cuerpo)).encode())]
        await send({"type": "http.response.start", "status": 403, "headers": cabeceras})
        await send({"type": "http.response.body", "body": cuerpo})
