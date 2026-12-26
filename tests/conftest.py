"""Configuración común de la suite.

H-19: ninguna prueba sale a la red. El fixture autouse bloquea toda conexión que no sea de loopback
(127.0.0.0/8, ::1, localhost) o de socket UNIX, y toda resolución de nombres fuera de esos hosts. Así una
prueba que llegara a graph.facebook.com falla con un mensaje claro y no toca Meta.

Todas las pruebas son archivos test_*.py: pyproject.toml las recoge sin ganchos de recolección especiales.
"""

from __future__ import annotations

import socket
from collections.abc import Iterator

import pytest


class ConexionBloqueada(RuntimeError):
    """Una prueba intentó salir a la red. Las pruebas usan MockTransport o servidores de loopback."""


_HOSTS_LOCALES = frozenset({"", "localhost", "::1", "0.0.0.0", "::"})


def _host_local(host: object) -> bool:
    if host is None:
        return True
    texto = str(host)
    return texto in _HOSTS_LOCALES or texto.startswith("127.")


def _destino_local(familia: int, direccion: object) -> bool:
    if familia == socket.AF_UNIX:
        return True
    if isinstance(direccion, tuple) and direccion:
        return _host_local(direccion[0])
    return True


@pytest.fixture(autouse=True)
def sin_red(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    # Sin proxy: un proxy local (127.0.0.1) dejaría pasar la conexión y el proxy saldría a Meta por su cuenta.
    for variable in ("HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY", "http_proxy", "https_proxy", "all_proxy"):
        monkeypatch.delenv(variable, raising=False)
    original_connect = socket.socket.connect
    original_connect_ex = socket.socket.connect_ex
    original_sendto = socket.socket.sendto
    original_getaddrinfo = socket.getaddrinfo

    def bloquear(destino: object) -> ConexionBloqueada:
        return ConexionBloqueada(f"prueba sin red: no se permite conectar a {destino!r} (solo loopback)")

    def connect(self: socket.socket, direccion: object) -> None:
        if not _destino_local(self.family, direccion):
            raise bloquear(direccion)
        return original_connect(self, direccion)

    def connect_ex(self: socket.socket, direccion: object) -> int:
        if not _destino_local(self.family, direccion):
            raise bloquear(direccion)
        return original_connect_ex(self, direccion)

    def sendto(self: socket.socket, *args: object) -> int:
        if not _destino_local(self.family, args[-1]):
            raise bloquear(args[-1])
        return original_sendto(self, *args)

    def getaddrinfo(host: object, *args: object, **kwargs: object):
        if not _host_local(host):
            raise bloquear(host)
        return original_getaddrinfo(host, *args, **kwargs)

    monkeypatch.setattr(socket.socket, "connect", connect)
    monkeypatch.setattr(socket.socket, "connect_ex", connect_ex)
    monkeypatch.setattr(socket.socket, "sendto", sendto)
    monkeypatch.setattr(socket, "getaddrinfo", getaddrinfo)
    yield
