"""Verificación de la firma de los webhooks de Meta.

Meta firma el cuerpo crudo de cada POST con HMAC-SHA256 usando el App Secret, y envía el
resultado en el encabezado X-Hub-Signature-256 con el prefijo "sha256=".
Fuente: https://developers.facebook.com/docs/graph-api/webhooks/getting-started (Validating Payloads).
"""

from __future__ import annotations

import hashlib
import hmac

PREFIJO_FIRMA = "sha256="


def expected_signature(app_secret: str, body: bytes) -> str:
    """Firma que Meta debería enviar para este cuerpo, con el prefijo sha256=."""
    digest = hmac.new(app_secret.encode("utf-8"), body, hashlib.sha256).hexdigest()
    return PREFIJO_FIRMA + digest


def verify_signature(app_secret: str, body: bytes, header: str | None) -> bool:
    """True solo si el encabezado coincide con el cuerpo. Comparación en tiempo constante.

    Sin App Secret o sin encabezado devuelve False. Meta envía hexadecimal en minúsculas;
    cualquier otro formato se rechaza.
    """
    if not app_secret or not header:
        return False
    recibida = header.strip()
    if not recibida.startswith(PREFIJO_FIRMA):
        return False
    esperada = expected_signature(app_secret, body)
    return hmac.compare_digest(esperada.encode("ascii"), recibida.encode("utf-8"))
