"""Firma X-Hub-Signature-256 de los webhooks de Meta."""

import pytest

from chatbot.meta.signature import expected_signature, verify_signature

SECRETO = "secreto-de-prueba"
CUERPO = b'{"object":"whatsapp_business_account","entry":[]}'
# Valor calculado fuera de Python: printf '%s' '<cuerpo>' | openssl dgst -sha256 -hmac 'secreto-de-prueba'
FIRMA_CONOCIDA = "sha256=7684209d20e98f747cbaa9c37e9dbcf89184b73c4b7be662da88d486fab52681"


def test_firma_correcta_coincide_con_valor_conocido():
    assert verify_signature(SECRETO, CUERPO, FIRMA_CONOCIDA) is True
    assert expected_signature(SECRETO, CUERPO) == FIRMA_CONOCIDA


def test_formato_de_la_firma_esperada():
    firma = expected_signature(SECRETO, CUERPO)
    assert firma.startswith("sha256=")
    hexadecimal = firma.removeprefix("sha256=")
    assert len(hexadecimal) == 64
    assert set(hexadecimal) <= set("0123456789abcdef")


def test_cuerpo_alterado_no_valida():
    alterado = CUERPO.replace(b"entry", b"entrY")
    assert verify_signature(SECRETO, alterado, FIRMA_CONOCIDA) is False


def test_un_solo_byte_de_diferencia_no_valida():
    assert verify_signature(SECRETO, CUERPO + b" ", FIRMA_CONOCIDA) is False


def test_secreto_distinto_no_valida():
    assert verify_signature("otro-secreto", CUERPO, FIRMA_CONOCIDA) is False


def test_sin_encabezado_no_valida():
    assert verify_signature(SECRETO, CUERPO, None) is False


def test_encabezado_vacio_no_valida():
    assert verify_signature(SECRETO, CUERPO, "") is False


def test_sin_app_secret_no_valida():
    assert verify_signature("", CUERPO, FIRMA_CONOCIDA) is False


@pytest.mark.parametrize(
    "encabezado",
    [
        FIRMA_CONOCIDA.removeprefix("sha256="),  # sin el prefijo
        "sha1=" + FIRMA_CONOCIDA.removeprefix("sha256="),  # algoritmo distinto
        FIRMA_CONOCIDA.upper().replace("SHA256=", "sha256="),  # hexadecimal en mayúsculas
        FIRMA_CONOCIDA[:-2],  # truncada
        FIRMA_CONOCIDA + "00",  # más larga
        "sha256=zz" + FIRMA_CONOCIDA.removeprefix("sha256=")[2:],  # caracteres que no son hexadecimal
        "sha256=ñandú",  # texto que no es hexadecimal ni ASCII
    ],
)
def test_formato_incorrecto_no_valida(encabezado):
    assert verify_signature(SECRETO, CUERPO, encabezado) is False


def test_encabezado_con_caracteres_no_ascii_no_lanza_error():
    assert verify_signature(SECRETO, CUERPO, "sha256=ñ" * 10) is False
