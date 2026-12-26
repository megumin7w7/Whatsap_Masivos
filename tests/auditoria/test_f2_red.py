"""H-19: la suite no sale a la red. El bloqueo de tests/conftest.py (autouse) se prueba aquí: una conexión fuera
de loopback falla con "prueba sin red" antes de tocar la red, y el cliente de Meta sin transporte falla igual.
"""

from __future__ import annotations

import socket

import pytest

from chatbot.meta.client import MetaClient
from chatbot.meta.config import MetaConfig


def test_conectar_a_graph_facebook_se_bloquea_antes_de_resolver_el_nombre():
    with pytest.raises(RuntimeError, match="prueba sin red"):
        socket.create_connection(("graph.facebook.com", 443), timeout=1)


def test_conectar_a_una_ip_publica_se_bloquea_sin_enviar_nada():
    with socket.socket() as sock, pytest.raises(RuntimeError, match="prueba sin red"):
        sock.connect(("203.0.113.10", 443))  # rango de documentación (TEST-NET-3)


def test_el_loopback_sigue_permitido():
    servidor = socket.create_server(("127.0.0.1", 0))
    try:
        puerto = servidor.getsockname()[1]
        with socket.create_connection(("127.0.0.1", puerto), timeout=2):
            pass
    finally:
        servidor.close()


def test_el_cliente_de_meta_sin_transporte_no_llega_a_meta():
    cliente = MetaClient(
        MetaConfig(app_secret="s", verify_token="v", access_token="acceso-de-prueba", phone_number_id="111111111111111")
    )
    with pytest.raises(RuntimeError, match="prueba sin red"):
        cliente.send({"messaging_product": "whatsapp", "to": "+51999000001", "type": "text", "text": {"body": "x"}})
