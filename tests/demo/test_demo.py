"""Demo de consola: corre desde stdin, sin red, con catálogo sintético y comandos de control."""

from __future__ import annotations

import io
import json
import os
import subprocess
import sys

from chatbot import demo
from chatbot.config import RAIZ
from fakes import CATALOGO_PRUEBA


def _demo(argv, entrada: str, tmp_path, modelos) -> tuple[int, str]:
    salida = io.StringIO()
    codigo = demo.main(
        [*argv, "--modelos", str(modelos), "--db", str(tmp_path / "demo.db")],
        entrada=io.StringIO(entrada),
        salida=salida,
    )
    return codigo, salida.getvalue()


def test_demo_desde_stdin_saluda_y_termina(tmp_path, modelos):
    codigo, texto = _demo(["--de-prueba"], "hola\n/salir\n", tmp_path, modelos)
    assert codigo == 0
    assert "bienvenido" in texto
    assert "Catálogo SINTÉTICO" in texto
    assert "Fin. Envíos:" in texto


def test_demo_comandos_de_control_y_entrada_invalida(tmp_path, modelos):
    entrada = "/hora 25:99\n/comando_inventado\n/referido\n/hora real\n/estado\n/salir\n"
    codigo, texto = _demo(["--de-prueba"], entrada, tmp_path, modelos)
    assert codigo == 0
    assert "Uso: /hora HH:MM" in texto
    assert "Comando no conocido: /comando_inventado" in texto
    assert "Uso: /referido" in texto
    assert "(reloj real)" in texto
    assert "curso:" in texto and "pausado: no" in texto


def test_demo_pausar_y_reanudar_cambian_la_respuesta(tmp_path, modelos):
    entrada = "/pausar\nhola\n/reanudar\nhola otra vez\n/salir\n"
    codigo, texto = _demo(["--de-prueba"], entrada, tmp_path, modelos)
    assert codigo == 0
    # Una sola respuesta del bot en toda la corrida: la que llega después de reanudar.
    # No depende de la hora: fuera de horario responde el aviso; dentro, el saludo.
    assert texto.count("  bot -> ") == 1, "solo el mensaje posterior a reanudar recibe respuesta"
    assert "(sin respuesta del bot: el chat está pausado o tiene un caso abierto)" in texto


def test_demo_con_catalogo_sin_fichas_aprobadas_lo_avisa(tmp_path, modelos):
    catalogo = tmp_path / "sin-aprobar.json"
    datos = json.loads(json.dumps(CATALOGO_PRUEBA))
    for curso in datos["cursos"]:
        curso["aprobado"] = False
    catalogo.write_text(json.dumps(datos, ensure_ascii=False), encoding="utf-8")
    codigo, texto = _demo(["--catalogo", str(catalogo)], "/salir\n", tmp_path, modelos)
    assert codigo == 0
    assert "Ninguna ficha aprobada" in texto


def test_demo_con_catalogo_inexistente_sale_con_codigo_2(tmp_path, modelos):
    codigo, texto = _demo(["--catalogo", str(tmp_path / "no-existe.json")], "/salir\n", tmp_path, modelos)
    assert codigo == 2
    assert "No se pudo arrancar el bot" in texto


def test_demo_se_ejecuta_como_modulo_con_stdin(tmp_path, modelos):
    entorno = {**os.environ, "PYTHONPATH": str(RAIZ / "src")}
    resultado = subprocess.run(
        [sys.executable, "-m", "chatbot.demo", "--de-prueba", "--modelos", str(modelos),
         "--db", str(tmp_path / "modulo.db")],
        input="hola\n/estado\n/salir\n",
        capture_output=True,
        text=True,
        env=entorno,
        cwd=str(tmp_path),
        timeout=240,
    )
    assert resultado.returncode == 0, resultado.stderr
    assert "Traceback" not in resultado.stderr
    assert "bienvenido" in resultado.stdout
    assert "curso:" in resultado.stdout
