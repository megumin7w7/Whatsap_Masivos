"""Cambios seguros en el catálogo (config/cursos.json) sin el número de WhatsApp.

Cada cambio lee el JSON, modifica una sola cosa, valida el resultado con catalog.py
(Catalog.from_dict) y reemplaza el archivo de forma atómica. Si algo no cuadra, no se escribe nada.
Se conservan las claves que empiezan con "_" y el orden de las claves.

Regla: una ficha nueva nace sin aprobar. Si un curso aprobado cambia lo que ve el cliente
(ficha, promociones vigentes, nombre, alias o archivos), vuelve a quedar sin aprobar.
Hoy ningún comando cambia el nombre ni los alias de un curso ya creado; si algún día lo hace, la regla aplica igual.
"""

from __future__ import annotations

import copy
import json
import re
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, datetime, time
from pathlib import Path
from typing import Any

from chatbot.catalog import (
    FICHA_CLAVES,
    LIMA,
    PLACEHOLDER,
    ROLES_ARCHIVO,
    Catalog,
    CatalogError,
    active_promotions,
    normalize,
)
from chatbot.contracts import CourseSheet
from chatbot.materiales import (
    AJUSTES,
    ErrorMaterial,
    SettingsMateriales,
    clave_valida,
    copiar_material,
    es_material_de_prueba,
    escribir_atomico,
    revisar_origen,
    ruta_de_material,
)

COMANDO = "python -m chatbot.admin"
# ASSUMPTION: "ubicacion" es opcional y la lee el motor (docs/SUPUESTOS.md #27). Si falta, el bot usa la FAQ.
CAMPOS_FICHA = FICHA_CLAVES + ("ubicacion",)
_ID_RE = re.compile(r"[a-z0-9][a-z0-9-]*")
_FECHA_RE = re.compile(r"\d{4}-\d{2}-\d{2}")


class ErrorEscritura(ValueError):
    """Cambio rechazado. El mensaje va en español, para Luis."""


@dataclass(frozen=True)
class Pendiente:
    curso_id: str
    texto: str


def hoy_lima() -> date:
    return datetime.now(LIMA).date()


def cargar_crudo(ruta: Path) -> Any:
    try:
        texto = ruta.read_text(encoding="utf-8")
    except FileNotFoundError as exc:
        raise ErrorEscritura(f"no existe el catálogo: {ruta}") from exc
    try:
        return json.loads(texto)
    except json.JSONDecodeError as exc:
        raise ErrorEscritura(f"JSON inválido en {ruta}: {exc}") from exc


def validar_datos(data: Any, origen: str) -> Catalog:
    """Valida con el mismo código que usa el bot. Si pasa, el archivo se puede leer en producción."""
    try:
        return Catalog.from_dict(data, origen=origen)
    except CatalogError as exc:
        raise ErrorEscritura(str(exc)) from exc


def cargar(ruta: Path) -> tuple[dict[str, Any], Catalog]:
    data = cargar_crudo(ruta)
    return data, validar_datos(data, str(ruta))


def _guardar(ruta: Path, data: dict[str, Any]) -> None:
    texto = json.dumps(data, ensure_ascii=False, indent=2) + "\n"
    escribir_atomico(ruta, texto.encode("utf-8"), modo=ruta.stat().st_mode & 0o777)


def _indice(data: dict[str, Any], course_id: str) -> int:
    for i, curso in enumerate(data["cursos"]):
        if str(curso.get("id", "")).strip() == course_id:
            return i
    ids = ", ".join(str(c.get("id")) for c in data["cursos"]) or "ninguno"
    raise ErrorEscritura(f"no existe el curso {course_id!r}. Cursos: {ids}")


def buscar_curso(catalogo: Catalog, course_id: str) -> CourseSheet:
    for curso in catalogo.all_courses():
        if curso.course_id == course_id:
            return curso
    raise ErrorEscritura(f"no existe el curso {course_id!r}")


def _claves_de(curso: dict[str, Any]) -> set[str]:
    return {str(v).strip() for k, v in curso.get("archivos", {}).items() if not k.startswith("_")}


def _visible(curso: CourseSheet, hoy: date) -> tuple[Any, ...]:
    """Lo que el cliente puede recibir de este curso. Si esto no cambia, la aprobación sigue."""
    ahora = datetime.combine(hoy, time(12), tzinfo=LIMA)
    vigentes = tuple(p.text for p in active_promotions(curso, ahora))
    return (
        curso.name,
        curso.aliases,
        tuple(sorted(curso.facts.items())),
        vigentes,
        tuple(sorted(curso.assets.items())),
    )


def _preparar(
    origen: str, antes: Catalog, nuevo: dict[str, Any], course_id: str, hoy: date, forzar: bool
) -> tuple[dict[str, Any], bool]:
    """Valida el cambio. Si un curso aprobado cambia lo que ve el cliente, lo deja sin aprobar.

    Devuelve (datos a escribir, si el curso quedó sin aprobar). Con forzar=True, cualquier
    cambio de archivo también cuenta.
    """
    idx = _indice(nuevo, course_id)
    sin_aprobar = copy.deepcopy(nuevo)
    sin_aprobar["cursos"][idx]["aprobado"] = False
    despues = buscar_curso(validar_datos(sin_aprobar, origen), course_id)
    previo = buscar_curso(antes, course_id)
    if previo.approved and (forzar or _visible(previo, hoy) != _visible(despues, hoy)):
        return sin_aprobar, True
    validar_datos(nuevo, origen)  # el curso conserva su aprobación: se valida tal cual
    return nuevo, False


def sugerir_id(texto: str) -> str:
    return "-".join(normalize(texto).split())


def agregar_curso(ruta: Path, course_id: str, nombre: str, alias: Sequence[str] = ()) -> None:
    """Agrega un curso con todos los campos de la ficha en 'por definir' y sin aprobar."""
    data, _ = cargar(ruta)
    course_id = course_id.strip()
    if not _ID_RE.fullmatch(course_id):
        sugerido = sugerir_id(course_id)
        pista = f"; por ejemplo: {sugerido}" if _ID_RE.fullmatch(sugerido) else ""
        raise ErrorEscritura(f"id no válido {course_id!r}: use minúsculas, números y guiones{pista}")
    if any(str(c.get("id", "")).strip() == course_id for c in data["cursos"]):
        raise ErrorEscritura(f"ya existe un curso con id {course_id!r}")
    nombre = nombre.strip()
    if not nombre:
        raise ErrorEscritura("el nombre no puede estar vacío")
    aliases = [a.strip() for a in alias if a.strip()] or [nombre]
    nuevo = copy.deepcopy(data)
    nuevo["cursos"].append(
        {
            "id": course_id,
            "nombre": nombre,
            "alias": aliases,
            "ficha": {campo: PLACEHOLDER for campo in FICHA_CLAVES},
            "promociones": [],
            "archivos": {},
            "aprobado": False,
        }
    )
    validar_datos(nuevo, str(ruta))
    _guardar(ruta, nuevo)


def poner_campo_ficha(ruta: Path, course_id: str, campo: str, valor: str, hoy: date | None = None) -> bool:
    """Cambia un campo de la ficha. Devuelve True si el curso quedó sin aprobar."""
    if campo not in CAMPOS_FICHA:
        raise ErrorEscritura(f"{campo!r} no es un campo de la ficha. Campos: {', '.join(CAMPOS_FICHA)}")
    valor = valor.strip()
    if not valor:
        raise ErrorEscritura("el valor no puede estar vacío; para dejarlo pendiente use 'por definir'")
    if "\n" in valor or "\r" in valor:
        raise ErrorEscritura("el valor debe ir en un solo renglón")
    data, catalogo = cargar(ruta)
    idx = _indice(data, course_id)
    nuevo = copy.deepcopy(data)
    nuevo["cursos"][idx]["ficha"][campo] = valor
    final, quedo = _preparar(str(ruta), catalogo, nuevo, course_id, hoy or hoy_lima(), forzar=False)
    _guardar(ruta, final)
    return quedo


def agregar_promocion(ruta: Path, course_id: str, texto: str, vence: str, hoy: date | None = None) -> bool:
    """Agrega una promoción con fecha de vencimiento. Devuelve True si el curso quedó sin aprobar."""
    texto = texto.strip()
    if not texto:
        raise ErrorEscritura("el texto de la promoción no puede estar vacío")
    if not _FECHA_RE.fullmatch(vence):
        raise ErrorEscritura(f"la fecha de vencimiento debe ser AAAA-MM-DD, no {vence!r}")
    try:
        fecha = date.fromisoformat(vence)
    except ValueError as exc:
        raise ErrorEscritura(f"fecha inexistente: {vence!r}") from exc
    hoy = hoy or hoy_lima()
    if fecha < hoy:
        raise ErrorEscritura(f"esa promoción ya venció ({vence}); use una fecha de hoy en adelante")
    data, catalogo = cargar(ruta)
    idx = _indice(data, course_id)
    nuevo = copy.deepcopy(data)
    nuevo["cursos"][idx].setdefault("promociones", []).append({"texto": texto, "vence": vence})
    final, quedo = _preparar(str(ruta), catalogo, nuevo, course_id, hoy, forzar=False)
    _guardar(ruta, final)
    return quedo


def quitar_promocion(ruta: Path, course_id: str, texto: str, hoy: date | None = None) -> bool:
    """Quita la promoción con ese texto. Una promoción ya vencida no cambia lo que ve el cliente."""
    data, catalogo = cargar(ruta)
    idx = _indice(data, course_id)
    promos = data["cursos"][idx].get("promociones", [])
    objetivo = normalize(texto)
    hits = [i for i, p in enumerate(promos) if normalize(str(p.get("texto", ""))) == objetivo]
    if not hits:
        textos = "; ".join(str(p.get("texto")) for p in promos) or "ninguna"
        raise ErrorEscritura(f"no hay una promoción con ese texto en {course_id}. Promociones: {textos}")
    if len(hits) > 1:
        raise ErrorEscritura(f"hay {len(hits)} promociones con ese texto; no se quita ninguna")
    nuevo = copy.deepcopy(data)
    del nuevo["cursos"][idx]["promociones"][hits[0]]
    final, quedo = _preparar(str(ruta), catalogo, nuevo, course_id, hoy or hoy_lima(), forzar=False)
    _guardar(ruta, final)
    return quedo


def problemas_para_aprobar(curso: CourseSheet, carpeta: Path, ajustes: SettingsMateriales = AJUSTES) -> list[str]:
    """Lo que impide aprobar el curso. Lista vacía = se puede aprobar."""
    problemas: list[str] = []
    for campo in FICHA_CLAVES:
        valor = curso.facts.get(campo, "")
        if not valor.strip() or normalize(valor) == PLACEHOLDER:
            problemas.append(f"falta el dato '{campo}' de la ficha (sigue 'por definir' o vacío)")
    if "brochure" not in curso.assets:
        problemas.append(
            f"falta el brochure: {COMANDO} materiales agregar {curso.course_id} --rol brochure --archivo RUTA"
        )
    for rol, clave in curso.assets.items():
        try:
            ruta = ruta_de_material(clave, carpeta, rol=rol, ajustes=ajustes)
        except ErrorMaterial as exc:
            problemas.append(f"{rol}: {exc}")
            continue
        if es_material_de_prueba(ruta):
            problemas.append(f"{rol}: {ruta.name} es material de prueba y no se puede usar con clientes")
    return problemas


def aprobar_curso(ruta: Path, course_id: str, carpeta: Path, ajustes: SettingsMateriales = AJUSTES) -> None:
    """Aprueba el curso solo si la ficha y los archivos están completos y sin material de prueba."""
    data, catalogo = cargar(ruta)
    idx = _indice(data, course_id)
    problemas = problemas_para_aprobar(buscar_curso(catalogo, course_id), carpeta, ajustes)
    if problemas:
        detalle = "\n".join(f"  - {p}" for p in problemas)
        raise ErrorEscritura(f"el curso {course_id} no está listo para aprobar:\n{detalle}")
    nuevo = copy.deepcopy(data)
    nuevo["cursos"][idx]["aprobado"] = True
    validar_datos(nuevo, str(ruta))
    _guardar(ruta, nuevo)


def agregar_material(
    ruta: Path,
    course_id: str,
    rol: str,
    origen: Path,
    carpeta: Path,
    ajustes: SettingsMateriales = AJUSTES,
    hoy: date | None = None,
) -> tuple[Path, bool]:
    """Copia el brochure o el video a la carpeta y lo registra en archivos.

    Devuelve (ruta copiada, si el curso quedó sin aprobar). Reemplazar un archivo siempre
    deja sin aprobar a un curso aprobado.
    """
    if rol not in ROLES_ARCHIVO:
        raise ErrorEscritura(f"rol desconocido {rol!r}; use brochure o video")
    data, catalogo = cargar(ruta)
    idx = _indice(data, course_id)
    revisar_origen(origen, rol, ajustes)  # rechaza el archivo antes de tocar el catálogo
    actual = data["cursos"][idx].get("archivos", {}).get(rol)
    clave = str(actual).strip() if actual is not None else f"{rol}-{course_id}"
    clave_valida(clave)
    for j, otro in enumerate(data["cursos"]):
        if j != idx and clave in _claves_de(otro):
            raise ErrorEscritura(
                f"la clave {clave!r} ya la usa el curso {otro.get('id')}; no se comparte un archivo desde aquí"
            )
    nuevo = copy.deepcopy(data)
    nuevo["cursos"][idx].setdefault("archivos", {})[rol] = clave
    final, quedo = _preparar(str(ruta), catalogo, nuevo, course_id, hoy or hoy_lima(), forzar=True)
    destino = copiar_material(origen, carpeta, clave, rol, ajustes)
    _guardar(ruta, final)
    return destino, quedo


def pendientes(
    catalogo: Catalog, carpeta: Path, ajustes: SettingsMateriales = AJUSTES, hoy: date | None = None
) -> list[Pendiente]:
    """La única lista de pendientes para Luis, en el orden del catálogo."""
    hoy = hoy or hoy_lima()
    salida: list[Pendiente] = []
    for curso in catalogo.all_courses():
        cid = curso.course_id
        if not curso.approved:
            salida.append(
                Pendiente(cid, f"ficha sin aprobar. Cuando esté completa: {COMANDO} cursos aprobar {cid} --confirmar")
            )
        por_definir = [c for c in FICHA_CLAVES if normalize(curso.facts.get(c, "")) in ("", PLACEHOLDER)]
        if por_definir:
            salida.append(
                Pendiente(
                    cid,
                    f"campos por definir ({len(por_definir)}): {', '.join(por_definir)}. "
                    f"Complete cada uno con: {COMANDO} cursos ficha {cid} --campo CAMPO --valor TEXTO",
                )
            )
        if "brochure" not in curso.assets:
            salida.append(
                Pendiente(
                    cid,
                    f"sin brochure. Cárguelo con: {COMANDO} materiales agregar {cid} --rol brochure --archivo RUTA",
                )
            )
        for rol, clave in curso.assets.items():
            cargar_cmd = f"{COMANDO} materiales agregar {cid} --rol {rol} --archivo RUTA"
            try:
                ruta = ruta_de_material(clave, carpeta, rol=rol, ajustes=ajustes)
            except ErrorMaterial as exc:
                salida.append(Pendiente(cid, f"{rol}: {exc}. Cárguelo con: {cargar_cmd}"))
                continue
            if es_material_de_prueba(ruta):
                salida.append(
                    Pendiente(cid, f"{rol}: {ruta.name} es material de prueba, no usar con clientes. Cargue el real con: {cargar_cmd}")
                )
            elif rol == "video" and ruta.suffix.lower() != ".mp4":
                salida.append(
                    Pendiente(cid, f"video: {ruta.name} es PDF; para enviarlo como video cargue un MP4 con: {cargar_cmd}")
                )
        for promo in curso.promotions:
            if promo.expires_on is not None and date.fromisoformat(promo.expires_on) < hoy:
                salida.append(
                    Pendiente(
                        cid,
                        f"promoción vencida el {promo.expires_on}: \"{promo.text}\". "
                        f"Quítela con: {COMANDO} cursos promocion-quitar {cid} --texto \"{promo.text}\"",
                    )
                )
    return salida
