"""Catálogo de cursos: carga, validación y búsqueda.

Regla de producto: solo las fichas con aprobado=true se usan para responder.
Toda cifra, fecha u hora que sale del bot viene de un texto de la ficha.
"""

from __future__ import annotations

import json
import re
import unicodedata
from collections.abc import Iterable
from datetime import date, datetime
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

from chatbot.contracts import CourseSheet, Promotion, Referral

LIMA = ZoneInfo("America/Lima")
FICHA_CLAVES = ("precio", "inicio", "horario", "modalidad", "duracion", "certificado", "requisitos")
ETIQUETAS = {
    "precio": "Precio",
    "inicio": "Inicio",
    "horario": "Horario",
    "modalidad": "Modalidad",
    "duracion": "Duración",
    "certificado": "Certificado",
    "requisitos": "Requisitos",
}
PLACEHOLDER = "por definir"
MARCA_DE_PRUEBA = "datos de prueba"  # forma normalizada de "DATOS DE PRUEBA" (H-16)
ROLES_ARCHIVO = ("brochure", "video")
_CAMPOS_CURSO = {"id", "nombre", "alias", "ficha", "promociones", "archivos", "aprobado"}
_CAMPOS_PROMO = {"texto", "vence"}
_ID_RE = re.compile(r"^[a-z0-9][a-z0-9-]*$")
_NO_ALFANUMERICO = re.compile(r"[^a-z0-9]+")


class CatalogError(ValueError):
    """Dato del catálogo inválido. El mensaje indica la ruta exacta del error."""


def normalize(text: str) -> str:
    """Minúsculas, sin acentos ni signos, espacios colapsados: 'Devolución  ' -> 'devolucion'."""
    descompuesto = unicodedata.normalize("NFKD", text)
    sin_acentos = "".join(c for c in descompuesto if not unicodedata.combining(c))
    return " ".join(_NO_ALFANUMERICO.sub(" ", sin_acentos.lower()).split())


def lima_now(now: datetime) -> datetime:
    """Convierte un datetime aware a hora de Lima. Falla si es naive."""
    if now.tzinfo is None:
        raise ValueError("el datetime debe tener zona horaria")
    return now.astimezone(LIMA)


def active_promotions(course: CourseSheet, now: datetime) -> tuple[Promotion, ...]:
    """Promociones vigentes: sin vencimiento o con vence >= hoy (hora de Lima)."""
    hoy = lima_now(now).date()
    vigentes = []
    for promo in course.promotions:
        if promo.expires_on is None or date.fromisoformat(promo.expires_on) >= hoy:
            vigentes.append(promo)
    return tuple(vigentes)


def render_course_info(course: CourseSheet, now: datetime) -> str:
    """Texto con la información del curso, armado solo con cadenas de la ficha."""
    if not course.approved:
        raise CatalogError(f"no se muestra información de un curso no aprobado: {course.course_id}")
    lineas = [course.name]
    for clave, valor in course.facts.items():
        etiqueta = ETIQUETAS.get(clave, clave.replace("_", " ").capitalize())
        lineas.append(f"• {etiqueta}: {valor}")
    for promo in active_promotions(course, now):
        lineas.append(f"Promoción: {promo.text}")
    return "\n".join(lineas)


class Catalog:
    def __init__(self, courses: Iterable[CourseSheet], *, de_prueba: bool = False) -> None:
        self._courses = tuple(courses)
        self._approved = tuple(c for c in self._courses if c.approved)
        self._by_id = {c.course_id: c for c in self._courses}
        self._de_prueba = de_prueba

    @property
    def es_de_prueba(self) -> bool:
        """True si el archivo lleva "de_prueba": true. Solo ese catálogo puede tener cursos aprobados con marcas de prueba."""
        return self._de_prueba

    @classmethod
    def from_dict(cls, data: Any, origen: str = "<dict>") -> Catalog:
        if not isinstance(data, dict):
            raise CatalogError(f"{origen}: la raíz debe ser un objeto JSON")
        for clave in data:
            if not clave.startswith("_") and clave not in ("cursos", "de_prueba"):
                raise CatalogError(f"{origen}: clave desconocida en la raíz: {clave!r}")
        de_prueba = data.get("de_prueba", False)
        if not isinstance(de_prueba, bool):
            raise CatalogError(f"{origen}: 'de_prueba' debe ser true o false")
        cursos = data.get("cursos")
        if not isinstance(cursos, list):
            raise CatalogError(f"{origen}: falta la lista 'cursos'")
        courses = [_parse_course(item, f"cursos[{i}]", origen, de_prueba) for i, item in enumerate(cursos)]
        _check_unique(courses, origen)
        return cls(courses, de_prueba=de_prueba)

    def all_courses(self) -> tuple[CourseSheet, ...]:
        """Todos los cursos, aprobados o no. No usar para responder."""
        return self._courses

    def approved_courses(self) -> tuple[CourseSheet, ...]:
        return self._approved

    def approved_by_id(self, course_id: str | None) -> CourseSheet | None:
        if course_id is None:
            return None
        course = self._by_id.get(course_id)
        return course if course is not None and course.approved else None

    # ASSUMPTION (SUPUESTOS #33): solo cursos aprobados; gana el alias más largo; dos cursos distintos no eligen curso.
    def find_by_text(self, text: str) -> CourseSheet | None:
        """Curso aprobado nombrado en el texto. Alias más largo gana; dos cursos distintos -> None."""
        return _match(text, self._approved)

    def find_by_referral(self, referral: Referral | None) -> CourseSheet | None:
        """Curso aprobado cuyo alias coincide con el titular del anuncio."""
        if referral is None or not referral.headline:
            return None
        return self.find_by_text(referral.headline)


def _match(text: str, courses: tuple[CourseSheet, ...]) -> CourseSheet | None:
    padded = f" {normalize(text)} "
    hits: list[tuple[int, int, int, CourseSheet]] = []  # (largo, inicio, fin, curso)
    for course in courses:
        for alias in course.aliases:
            if not alias:
                continue
            needle = f" {alias} "
            pos = padded.find(needle)
            while pos != -1:
                inicio = pos + 1
                hits.append((len(alias), inicio, inicio + len(alias), course))
                pos = padded.find(needle, pos + 1)
    hits.sort(key=lambda h: (-h[0], h[1]))
    elegidos: list[tuple[int, int, CourseSheet]] = []
    for _largo, inicio, fin, course in hits:
        if any(inicio < e and fin > s for s, e, _ in elegidos):
            continue  # se solapa con un alias más largo ya elegido
        elegidos.append((inicio, fin, course))
    ids = {course.course_id for _, _, course in elegidos}
    if len(ids) != 1:
        return None
    return elegidos[0][2]


def load_catalog(path: str | Path) -> Catalog:
    ruta = Path(path)
    try:
        raw = json.loads(ruta.read_text(encoding="utf-8"))
    except FileNotFoundError as exc:
        raise CatalogError(f"no existe el catálogo: {ruta}") from exc
    except json.JSONDecodeError as exc:
        raise CatalogError(f"JSON inválido en {ruta}: {exc}") from exc
    return Catalog.from_dict(raw, origen=str(ruta))


def _fail(origen: str, ruta: str, mensaje: str) -> CatalogError:
    return CatalogError(f"{origen}: {ruta}: {mensaje}")


def _texto(valor: Any, origen: str, ruta: str, obligatorio: bool = True) -> str:
    if not isinstance(valor, str) or (obligatorio and not valor.strip()):
        raise _fail(origen, ruta, "debe ser texto no vacío")
    return valor.strip()


def _parse_course(item: Any, ruta: str, origen: str, de_prueba: bool = False) -> CourseSheet:
    if not isinstance(item, dict):
        raise _fail(origen, ruta, "debe ser un objeto")
    for clave in item:
        if not clave.startswith("_") and clave not in _CAMPOS_CURSO:
            raise _fail(origen, f"{ruta}.{clave}", "clave desconocida")
    for requerido in ("id", "nombre", "alias", "ficha", "aprobado"):
        if requerido not in item:
            raise _fail(origen, ruta, f"falta '{requerido}'")

    course_id = _texto(item["id"], origen, f"{ruta}.id")
    if not _ID_RE.match(course_id):
        raise _fail(origen, f"{ruta}.id", "use minúsculas, números y guiones")
    nombre = _texto(item["nombre"], origen, f"{ruta}.nombre")

    alias_crudos = item["alias"]
    if not isinstance(alias_crudos, list) or not alias_crudos:
        raise _fail(origen, f"{ruta}.alias", "debe ser una lista con al menos un alias")
    aliases: list[str] = []
    for i, alias in enumerate(alias_crudos):
        norm = normalize(_texto(alias, origen, f"{ruta}.alias[{i}]"))
        if not norm:
            raise _fail(origen, f"{ruta}.alias[{i}]", "el alias no tiene letras ni números")
        if norm not in aliases:
            aliases.append(norm)

    ficha_cruda = item["ficha"]
    if not isinstance(ficha_cruda, dict):
        raise _fail(origen, f"{ruta}.ficha", "debe ser un objeto")
    for clave in FICHA_CLAVES:
        if clave not in ficha_cruda:
            raise _fail(origen, f"{ruta}.ficha", f"falta '{clave}'")
    ficha: dict[str, str] = {}
    for clave, valor in ficha_cruda.items():
        if clave.startswith("_"):
            continue
        ficha[clave] = _texto(valor, origen, f"{ruta}.ficha.{clave}")

    promos_crudas = item.get("promociones", [])
    if not isinstance(promos_crudas, list):
        raise _fail(origen, f"{ruta}.promociones", "debe ser una lista")
    promociones = tuple(_parse_promo(p, f"{ruta}.promociones[{i}]", origen) for i, p in enumerate(promos_crudas))

    archivos_crudos = item.get("archivos", {})
    if not isinstance(archivos_crudos, dict):
        raise _fail(origen, f"{ruta}.archivos", "debe ser un objeto")
    archivos: dict[str, str] = {}
    for rol, asset in archivos_crudos.items():
        if rol.startswith("_"):
            continue
        if rol not in ROLES_ARCHIVO:
            raise _fail(origen, f"{ruta}.archivos.{rol}", f"rol desconocido; use {ROLES_ARCHIVO}")
        archivos[rol] = _texto(asset, origen, f"{ruta}.archivos.{rol}")

    aprobado = item["aprobado"]
    if not isinstance(aprobado, bool):
        raise _fail(origen, f"{ruta}.aprobado", "debe ser true o false")
    if aprobado:
        if not de_prueba:
            _revisar_marcas(origen, ruta, nombre, aliases, ficha, promociones, archivos)
        if "brochure" not in archivos:
            raise _fail(origen, f"{ruta}.archivos", "curso aprobado sin archivo 'brochure'")

    return CourseSheet(
        course_id=course_id,
        name=nombre,
        aliases=tuple(aliases),
        facts=ficha,
        promotions=promociones,
        assets=archivos,
        approved=aprobado,
    )


def _revisar_marcas(
    origen: str,
    ruta: str,
    nombre: str,
    aliases: list[str],
    ficha: dict[str, str],
    promociones: tuple[Promotion, ...],
    archivos: dict[str, str],
) -> None:
    """Un curso aprobado no puede llevar "DATOS DE PRUEBA" ni "por definir" en ningún campo (H-16).

    Se busca por palabras en el texto normalizado: "S/ 350 (por definir)" también se rechaza.
    Solo un catálogo con "de_prueba": true (la demo) puede tenerlos.
    """
    campos: list[tuple[str, str]] = [(f"{ruta}.nombre", nombre)]
    campos += [(f"{ruta}.alias[{i}]", alias) for i, alias in enumerate(aliases)]
    campos += [(f"{ruta}.ficha.{clave}", valor) for clave, valor in ficha.items()]
    campos += [(f"{ruta}.promociones[{i}].texto", promo.text) for i, promo in enumerate(promociones)]
    campos += [(f"{ruta}.archivos.{rol}", asset) for rol, asset in archivos.items()]
    marcas = ((MARCA_DE_PRUEBA, "'DATOS DE PRUEBA'"), (PLACEHOLDER, "'por definir'"))
    for campo, valor in campos:
        texto = f" {normalize(valor)} "
        for marca, etiqueta in marcas:
            if f" {marca} " in texto:
                raise _fail(
                    origen,
                    campo,
                    f"curso aprobado con {etiqueta}; quítelo o use un catálogo de prueba con \"de_prueba\": true",
                )


def _parse_promo(item: Any, ruta: str, origen: str) -> Promotion:
    if not isinstance(item, dict):
        raise _fail(origen, ruta, "debe ser un objeto")
    for clave in item:
        if not clave.startswith("_") and clave not in _CAMPOS_PROMO:
            raise _fail(origen, f"{ruta}.{clave}", "clave desconocida")
    if "texto" not in item or "vence" not in item:
        raise _fail(origen, ruta, "debe tener 'texto' y 'vence'")
    texto = _texto(item["texto"], origen, f"{ruta}.texto")
    vence = item["vence"]
    if vence is not None:
        if not isinstance(vence, str):
            raise _fail(origen, f"{ruta}.vence", "debe ser null o fecha YYYY-MM-DD")
        try:
            date.fromisoformat(vence)
        except ValueError as exc:
            raise _fail(origen, f"{ruta}.vence", f"fecha inválida: {vence!r}") from exc
    return Promotion(text=texto, expires_on=vence)


def _check_unique(courses: list[CourseSheet], origen: str) -> None:
    vistos_id: set[str] = set()
    vistos_alias: dict[str, str] = {}
    for course in courses:
        if course.course_id in vistos_id:
            raise CatalogError(f"{origen}: id de curso repetido: {course.course_id}")
        vistos_id.add(course.course_id)
        for alias in course.aliases:
            if alias in vistos_alias and vistos_alias[alias] != course.course_id:
                raise CatalogError(
                    f"{origen}: el alias {alias!r} aparece en {vistos_alias[alias]} y en {course.course_id}"
                )
            vistos_alias[alias] = course.course_id
