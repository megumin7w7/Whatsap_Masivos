"""Ayudas de las pruebas de administración. Todo se escribe en carpetas temporales."""

from __future__ import annotations

import json
from pathlib import Path

from chatbot.catalogo_escritura import (
    agregar_curso,
    agregar_material,
    aprobar_curso,
    poner_campo_ficha,
)
from chatbot.materiales import pdf_de_prueba

FECHA_FUTURA = "2099-12-31"
# Valores ficticios de prueba. No son datos del centro.
FICHA_PRUEBA = {
    "precio": "precio de prueba",
    "inicio": "inicio de prueba",
    "horario": "horario de prueba",
    "modalidad": "modalidad de prueba",
    "duracion": "duracion de prueba",
    "certificado": "certificado de prueba",
    "requisitos": "requisitos de prueba",
}


def escribir_json(ruta: Path, data: dict) -> None:
    ruta.parent.mkdir(parents=True, exist_ok=True)
    ruta.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def leer_json(ruta: Path) -> dict:
    return json.loads(ruta.read_text(encoding="utf-8"))


def pdf_sin_marca() -> bytes:
    return pdf_de_prueba(["Brochure de prueba", "Sin marca de prueba"])


def mp4_minimo() -> bytes:
    return b"\x00\x00\x00\x18ftypmp42" + b"\x00" * 64


def archivo_origen(carpeta: Path, nombre: str, contenido: bytes) -> Path:
    """Archivo que Luis tendría en su computadora. Vive fuera de materiales/."""
    origen = carpeta.parent / "origen"
    origen.mkdir(exist_ok=True)
    ruta = origen / nombre
    ruta.write_bytes(contenido)
    return ruta


def llenar_ficha(ruta: Path, course_id: str) -> None:
    for campo, valor in FICHA_PRUEBA.items():
        poner_campo_ficha(ruta, course_id, campo, valor)


def preparar_curso_listo(ruta: Path, carpeta: Path, course_id: str = "curso-excel", nombre: str = "Excel Básico") -> None:
    """Curso con ficha completa y brochure real, todavía sin aprobar."""
    agregar_curso(ruta, course_id, nombre)
    llenar_ficha(ruta, course_id)
    origen = archivo_origen(carpeta, f"brochure-{course_id}.pdf", pdf_sin_marca())
    agregar_material(ruta, course_id, "brochure", origen, carpeta)


def preparar_curso_aprobado(ruta: Path, carpeta: Path, course_id: str = "curso-excel", nombre: str = "Excel Básico") -> None:
    preparar_curso_listo(ruta, carpeta, course_id, nombre)
    aprobar_curso(ruta, course_id, carpeta)
