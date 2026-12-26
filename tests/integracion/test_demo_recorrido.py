"""Recorrido de la demo de consola con config/cursos.demo.json: saludo, anuncio, brochure, asesor y pausa.

La hora se fija con /hora 10:00 sobre un "hoy" lunes, así la prueba no depende del día en que se corra.
"""

from __future__ import annotations

import io
from datetime import datetime, timezone

from chatbot import demo
from chatbot.config import RAIZ


class _LunesDeReloj(datetime):
    """Sustituye el 'ahora' de la demo por un lunes a las 10:00 de Lima (15:00 UTC)."""

    @classmethod
    def now(cls, tz=None):
        instante = datetime(2026, 12, 21, 15, 0, tzinfo=timezone.utc)
        return instante.astimezone(tz) if tz is not None else instante


def test_recorrido_saludo_anuncio_brochure_asesor_y_pausa(tmp_path, modelos, monkeypatch):
    monkeypatch.setattr(demo, "datetime", _LunesDeReloj)
    entrada = io.StringIO(
        "/hora 10:00\n"
        "hola\n"
        "/referido curso-a\n"
        "quiero información\n"
        "quiero hablar con un asesor\n"
        "/estado\n"
        "/salir\n"
    )
    salida = io.StringIO()
    codigo = demo.main(
        ["--catalogo", str(RAIZ / "config" / "cursos.demo.json"), "--modelos", str(modelos), "--db", str(tmp_path / "demo.db")],
        entrada=entrada,
        salida=salida,
    )
    texto = salida.getvalue()

    assert codigo == 0
    assert "Fichas aprobadas: 2." in texto
    assert "(hora fijada: 21/12 10:00 Lima)" in texto
    assert "bienvenido" in texto, "el saludo inicial"
    assert "(el siguiente mensaje llega desde el anuncio «curso-a»)" in texto
    assert "Curso ficticio A" in texto and "DATOS DE PRUEBA" in texto, "la ficha de prueba del curso del anuncio"
    assert "bot -> 51999000001: [archivo brochure-curso-a]" in texto, "el brochure sale como archivo"
    assert "[caso para asesor] chat 51999000001: pidio_asesor" in texto
    assert "(el bot calla en este chat hasta que un asesor lo devuelva: /reanudar)" in texto, "el bot queda en pausa"
    assert "caso abierto: sí" in texto
    assert "Fin. Envíos: 3 textos y 1 archivos. Casos para asesor: 1." in texto
