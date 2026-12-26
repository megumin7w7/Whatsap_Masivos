"""Materiales del catálogo: brochure (PDF) y video (MP4; un PDF solo como prueba).

Una clave de archivo, por ejemplo "brochure-curso-a", es el nombre del archivo sin
extensión dentro de la carpeta de materiales. La clave solo admite minúsculas, números
y guiones, así que ninguna ruta puede salir de la carpeta (sin "../", barras ni rutas
absolutas). Los enlaces simbólicos dentro de la carpeta también se rechazan.
"""

from __future__ import annotations

import os
import re
import tempfile
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

from chatbot.paths import ruta

MARCA_PRUEBA = "MATERIAL DE PRUEBA - NO USAR CON CLIENTES"
_CLAVE_RE = re.compile(r"[a-z0-9][a-z0-9-]{0,99}")
_BYTES_REVISION = 64 * 1024  # la marca de prueba se busca al principio del archivo
_MIME = {".pdf": "application/pdf", ".mp4": "video/mp4"}


class ErrorMaterial(ValueError):
    """Material o clave no válidos. El mensaje va en español, para Luis."""


@dataclass(frozen=True)
class SettingsMateriales:
    # Carpeta explícita. Vacía (por defecto) = materiales/ de la raíz del proyecto; ver la propiedad `carpeta`.
    carpeta_explicita: str = ""
    # ASSUMPTION: límites de la API de Meta para archivos enviados. Verificar en la
    # documentación de Meta antes de producción. Se usa MB = 10^6 bytes (criterio más estricto).
    max_bytes_brochure: int = 100_000_000  # documento: 100 MB
    max_bytes_video: int = 16_000_000  # video: 16 MB
    extensiones_brochure: tuple[str, ...] = (".pdf",)
    # Decisión (ver docs/ADMIN.md): el video es MP4. Un PDF en el rol video solo sirve
    # como prueba; validar lo marca como pendiente.
    extensiones_video: tuple[str, ...] = (".mp4", ".pdf")

    @property
    def carpeta(self) -> str:
        """Carpeta de materiales: por defecto paths.ruta("materiales"), es decir, de la raíz del proyecto
        (CHATBOT_RAIZ), no de la carpeta de trabajo. Se calcula al usarla y no al importar el módulo."""
        return self.carpeta_explicita or str(ruta("materiales"))


AJUSTES = SettingsMateriales()


def clave_valida(clave: str) -> str:
    if not _CLAVE_RE.fullmatch(clave):
        raise ErrorMaterial(f"clave de archivo no válida {clave!r}: use solo minúsculas, números y guiones")
    return clave


def extensiones_de(rol: str, ajustes: SettingsMateriales = AJUSTES) -> tuple[str, ...]:
    if rol == "brochure":
        return ajustes.extensiones_brochure
    if rol == "video":
        return ajustes.extensiones_video
    raise ErrorMaterial(f"rol de material desconocido: {rol!r}")


def limite_de(rol: str, ajustes: SettingsMateriales = AJUSTES) -> int:
    extensiones_de(rol, ajustes)  # valida el rol
    return ajustes.max_bytes_brochure if rol == "brochure" else ajustes.max_bytes_video


def _todas(ajustes: SettingsMateriales) -> tuple[str, ...]:
    return tuple(dict.fromkeys(ajustes.extensiones_brochure + ajustes.extensiones_video))


def ruta_de_material(
    clave: str, carpeta: Path, rol: str | None = None, ajustes: SettingsMateriales = AJUSTES
) -> Path:
    """Ruta del archivo de una clave dentro de la carpeta.

    Falla si la clave es insegura, si no existe, si es un enlace o si hay más de un archivo.
    Con rol, solo busca las extensiones de ese rol.
    """
    clave_valida(clave)
    exts = extensiones_de(rol, ajustes) if rol is not None else _todas(ajustes)
    encontrados: list[Path] = []
    for ext in exts:
        ruta = carpeta / f"{clave}{ext}"
        if ruta.is_symlink():
            raise ErrorMaterial(f"{ruta.name} es un enlace; el material debe ser un archivo dentro de {carpeta}/")
        if ruta.is_file():
            encontrados.append(ruta)
    if not encontrados:
        esperados = " o ".join(f"{clave}{ext}" for ext in exts)
        raise ErrorMaterial(f"falta {esperados} en {carpeta}/")
    if len(encontrados) > 1:
        nombres = ", ".join(p.name for p in encontrados)
        raise ErrorMaterial(f"hay más de un archivo para {clave!r} ({nombres}); deje solo uno")
    return encontrados[0]


def tipo_mime(ruta: Path) -> str:
    """Tipo MIME según la extensión real: un PDF se envía como documento y un MP4 como video."""
    try:
        return _MIME[ruta.suffix.lower()]
    except KeyError as exc:
        raise ErrorMaterial(f"tipo de archivo no soportado: {ruta.name}") from exc


def es_material_de_prueba(ruta: Path) -> bool:
    with ruta.open("rb") as f:
        return MARCA_PRUEBA.encode("ascii") in f.read(_BYTES_REVISION)


def revisar_origen(origen: Path, rol: str, ajustes: SettingsMateriales = AJUSTES) -> str:
    """Valida el archivo que Luis quiere cargar: extensión, tamaño y cabecera.

    Devuelve la extensión en minúsculas.
    """
    if not origen.is_file():
        raise ErrorMaterial(f"no existe el archivo: {origen}")
    permitidas = extensiones_de(rol, ajustes)
    ext = origen.suffix.lower()
    if ext not in permitidas:
        raise ErrorMaterial(f"para {rol} use un archivo {' o '.join(permitidas)}; {origen.name} no lo es")
    tamano = origen.stat().st_size
    if tamano == 0:
        raise ErrorMaterial(f"el archivo {origen.name} está vacío")
    limite = limite_de(rol, ajustes)
    if tamano > limite:
        raise ErrorMaterial(f"{origen.name} pesa {tamano / 1e6:.1f} MB; el límite para {rol} es {limite / 1e6:.0f} MB")
    with origen.open("rb") as f:
        cabecera = f.read(12)
    if ext == ".pdf" and not cabecera.startswith(b"%PDF-"):
        raise ErrorMaterial(f"{origen.name} no es un PDF válido")
    if ext == ".mp4" and cabecera[4:8] != b"ftyp":
        raise ErrorMaterial(f"{origen.name} no es un MP4 válido")
    return ext


def escribir_atomico(destino: Path, contenido: bytes, modo: int = 0o644) -> None:
    """Escribe en un temporal de la misma carpeta y lo pone en su sitio de una sola vez."""
    fd, tmp = tempfile.mkstemp(dir=destino.parent, prefix=f".{destino.name}.", suffix=".tmp")
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(contenido)
            f.flush()
            os.fsync(f.fileno())
        os.chmod(tmp, modo)
        os.replace(tmp, destino)
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise


def copiar_material(
    origen: Path, carpeta: Path, clave: str, rol: str, ajustes: SettingsMateriales = AJUSTES
) -> Path:
    """Copia un archivo ya validado a carpeta/clave.ext y quita las otras versiones del mismo rol."""
    clave_valida(clave)
    ext = origen.suffix.lower()
    carpeta.mkdir(parents=True, exist_ok=True)
    destino = carpeta / f"{clave}{ext}"
    escribir_atomico(destino, origen.read_bytes())
    for otra in extensiones_de(rol, ajustes):
        viejo = carpeta / f"{clave}{otra}"
        if otra != ext and viejo.is_file() and not viejo.is_symlink():
            viejo.unlink()
    return destino


def _texto_pdf(texto: str) -> bytes:
    crudo = texto.replace("\r", " ").replace("\n", " ").encode("cp1252", errors="replace")
    return crudo.replace(b"\\", b"\\\\").replace(b"(", b"\\(").replace(b")", b"\\)")


def pdf_de_prueba(lineas: Sequence[str]) -> bytes:
    """PDF de una página escrito a mano, sin dependencias.

    La primera línea va en 18 pt y las demás en 12 pt. La tabla xref tiene las posiciones
    exactas de cada objeto, así que el archivo se puede abrir con cualquier lector de PDF.
    """
    flujo: list[bytes] = [b"BT", b"/F1 18 Tf", b"72 740 Td"]
    for i, linea in enumerate(lineas):
        if i == 1:
            flujo.append(b"/F1 12 Tf")
        if i > 0:
            flujo.append(b"0 -22 Td")
        flujo.append(b"(" + _texto_pdf(linea) + b") Tj")
    flujo.append(b"ET")
    contenido = b"\n".join(flujo)
    objetos = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        (
            b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] "
            b"/Resources << /Font << /F1 5 0 R >> >> /Contents 4 0 R >>"
        ),
        b"<< /Length " + str(len(contenido)).encode("ascii") + b" >>\nstream\n" + contenido + b"\nendstream",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>",
    ]
    salida = bytearray(b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n")
    posiciones: list[int] = []
    for numero, cuerpo in enumerate(objetos, start=1):
        posiciones.append(len(salida))
        salida += f"{numero} 0 obj\n".encode("ascii") + cuerpo + b"\nendobj\n"
    inicio_xref = len(salida)
    total = len(objetos) + 1
    salida += f"xref\n0 {total}\n".encode("ascii") + b"0000000000 65535 f \n"
    for pos in posiciones:
        salida += f"{pos:010d} 00000 n \n".encode("ascii")
    salida += f"trailer\n<< /Size {total} /Root 1 0 R >>\nstartxref\n{inicio_xref}\n%%EOF\n".encode("ascii")
    return bytes(salida)


def escribir_materiales_de_prueba(
    entradas: Sequence[tuple[str, str, str]], carpeta: Path, ajustes: SettingsMateriales = AJUSTES
) -> list[str]:
    """Escribe un PDF de prueba por clave. entradas: (clave, rol, nombre del curso).

    Nunca reemplaza un archivo real: si la clave ya tiene material que no es de prueba, lo deja.
    """
    carpeta.mkdir(parents=True, exist_ok=True)
    avisos: list[str] = []
    hechas: set[str] = set()
    for clave, rol, nombre in entradas:
        clave_valida(clave)
        if clave in hechas:
            continue
        hechas.add(clave)
        destino = carpeta / f"{clave}.pdf"
        reales = [
            p
            for p in (carpeta / f"{clave}{ext}" for ext in _todas(ajustes))
            if p.is_file() and not (p == destino and es_material_de_prueba(p))
        ]
        if reales:
            avisos.append(f"no se toca {clave}: ya hay un archivo real ({reales[0].name})")
            continue
        contenido = pdf_de_prueba(
            [
                MARCA_PRUEBA,
                f"Curso: {nombre}",
                f"Rol: {rol}",
                f"Clave de archivo: {clave}",
                "Sustituya este archivo por el material real antes de aprobar el curso.",
            ]
        )
        escribir_atomico(destino, contenido)
        avisos.append(f"creado {destino} ({len(contenido)} bytes)")
    return avisos
