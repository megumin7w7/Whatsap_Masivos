"""Administración sin el número de WhatsApp: cursos, promociones, materiales y validación.

Ejecutar desde la carpeta del proyecto, por ejemplo:

    python -m chatbot.admin validar
    python -m chatbot.admin cursos listar

--catalogo: por defecto, settings.catalog_path (chatbot.config), relativo a la raíz del proyecto.
--materiales: por defecto, la carpeta materiales/ de la raíz del proyecto (chatbot.paths.ruta).
Así los comandos dan lo mismo desde cualquier carpeta de trabajo (H-admin).
Instrucciones para Luis: docs/ADMIN.md.
"""

from __future__ import annotations

import argparse
import sys
from collections.abc import Sequence
from datetime import date
from pathlib import Path

from chatbot.catalog import ETIQUETAS, FICHA_CLAVES, PLACEHOLDER, normalize
from chatbot.catalogo_escritura import (
    CAMPOS_FICHA,
    COMANDO,
    ErrorEscritura,
    agregar_curso,
    agregar_material,
    agregar_promocion,
    aprobar_curso,
    buscar_curso,
    cargar,
    cargar_crudo,
    hoy_lima,
    pendientes,
    poner_campo_ficha,
    problemas_para_aprobar,
    quitar_promocion,
    validar_datos,
)
from chatbot.config import load_settings
from chatbot.contracts import CourseSheet
from chatbot.materiales import (
    AJUSTES,
    ErrorMaterial,
    es_material_de_prueba,
    escribir_materiales_de_prueba,
    ruta_de_material,
)
from chatbot.paths import ruta as ruta_del_proyecto

RUTA_EJEMPLO = "data/cursos.ejemplo.json"


def _ruta_catalogo(args: argparse.Namespace) -> Path:
    if args.catalogo:
        return Path(args.catalogo)
    try:
        return ruta_del_proyecto(load_settings().catalog_path)
    except ValueError as exc:
        raise ErrorEscritura(f"configuración no válida: {exc}") from exc


def _carpeta_materiales(args: argparse.Namespace) -> Path:
    return Path(args.materiales) if args.materiales else ruta_del_proyecto(AJUSTES.carpeta)


def _aviso_sin_aprobar(curso_id: str) -> str:
    return (
        f"AVISO: {curso_id} estaba aprobado y el cambio afecta lo que ve el cliente, "
        f"así que QUEDÓ SIN APROBAR. Revise la ficha y apruebe otra vez con: "
        f"{COMANDO} cursos aprobar {curso_id} --confirmar"
    )


def formatear_ficha(curso: CourseSheet, carpeta: Path, hoy: date | None = None) -> str:
    hoy = hoy or hoy_lima()
    estado = "APROBADO" if curso.approved else "sin aprobar"
    lineas = [f"Ficha de {curso.course_id}: {curso.name} ({estado})", f"  Alias: {', '.join(curso.aliases)}"]
    for clave, valor in curso.facts.items():
        lineas.append(f"  {ETIQUETAS.get(clave, clave.capitalize())}: {valor}")
    if not curso.promotions:
        lineas.append("  Promociones: ninguna")
    for promo in curso.promotions:
        vigente = promo.expires_on is None or date.fromisoformat(promo.expires_on) >= hoy
        estado_promo = "vigente" if vigente else "VENCIDA"
        lineas.append(f"  Promoción: {promo.text} (vence {promo.expires_on or 'sin fecha'}; {estado_promo})")
    if "brochure" not in curso.assets:
        lineas.append("  Archivo brochure: no declarado")
    for rol, clave in curso.assets.items():
        try:
            ruta = ruta_de_material(clave, carpeta, rol=rol)
        except ErrorMaterial as exc:
            lineas.append(f"  Archivo {rol}: {clave} -> {exc}")
        else:
            marca = " (PRUEBA: no usar con clientes)" if es_material_de_prueba(ruta) else ""
            lineas.append(f"  Archivo {rol}: {ruta}{marca}")
    return "\n".join(lineas)


def _cmd_validar(args: argparse.Namespace) -> int:
    ruta, carpeta = _ruta_catalogo(args), _carpeta_materiales(args)
    try:
        crudo = cargar_crudo(ruta)
    except ErrorEscritura as exc:  # no existe o el JSON no se lee: no es un error de esquema
        print(f"ERROR: {exc}")
        return 1
    try:
        catalogo = validar_datos(crudo, str(ruta))
    except ErrorEscritura as exc:
        print(f"ERROR DE ESQUEMA en {ruta}: {exc}")
        print("Corrija este error primero; sin eso no se puede revisar el resto.")
        return 1
    print(
        f"Catálogo: {ruta}. Cursos: {len(catalogo.all_courses())}. "
        f"Aprobados: {len(catalogo.approved_courses())}. Materiales: {carpeta}/"
    )
    lista = pendientes(catalogo, carpeta)
    if not lista:
        print("No hay pendientes.")
        return 0
    print(f"PENDIENTES PARA LUIS ({len(lista)})")
    for n, pendiente in enumerate(lista, start=1):
        print(f"{n:>3}. [{pendiente.curso_id}] {pendiente.texto}")
    return 0


def _cmd_listar(args: argparse.Namespace) -> int:
    _, catalogo = cargar(_ruta_catalogo(args))
    cursos = catalogo.all_courses()
    if not cursos:
        print(f"No hay cursos. Agregue uno con: {COMANDO} cursos agregar --id ID --nombre NOMBRE")
        return 0
    filas = [("id", "nombre", "aprobado", "por definir")]
    for curso in cursos:
        faltan = sum(1 for clave in FICHA_CLAVES if normalize(curso.facts.get(clave, "")) in ("", PLACEHOLDER))
        filas.append((curso.course_id, curso.name, "sí" if curso.approved else "no", f"{faltan} de {len(FICHA_CLAVES)}"))
    anchos = [max(len(fila[i]) for fila in filas) for i in range(len(filas[0]))]
    for fila in filas:
        print("  ".join(celda.ljust(ancho) for celda, ancho in zip(fila, anchos)).rstrip())
    return 0


def _cmd_agregar(args: argparse.Namespace) -> int:
    agregar_curso(_ruta_catalogo(args), args.id, args.nombre, args.alias or ())
    print(
        f"Curso {args.id} agregado SIN APROBAR. Complete los campos de la ficha con: "
        f"{COMANDO} cursos ficha {args.id} --campo CAMPO --valor TEXTO"
    )
    return 0


def _cmd_ficha(args: argparse.Namespace) -> int:
    quedo = poner_campo_ficha(_ruta_catalogo(args), args.curso, args.campo, args.valor)
    print(f"Ficha de {args.curso}: {args.campo} guardado.")
    if quedo:
        print(_aviso_sin_aprobar(args.curso))
    return 0


def _cmd_promo_agregar(args: argparse.Namespace) -> int:
    quedo = agregar_promocion(_ruta_catalogo(args), args.curso, args.texto, args.vence)
    print(f"Promoción agregada a {args.curso} (vence {args.vence}).")
    if quedo:
        print(_aviso_sin_aprobar(args.curso))
    return 0


def _cmd_promo_quitar(args: argparse.Namespace) -> int:
    quedo = quitar_promocion(_ruta_catalogo(args), args.curso, args.texto)
    print(f"Promoción quitada de {args.curso}.")
    if quedo:
        print(_aviso_sin_aprobar(args.curso))
    return 0


def _cmd_aprobar(args: argparse.Namespace) -> int:
    ruta, carpeta = _ruta_catalogo(args), _carpeta_materiales(args)
    _, catalogo = cargar(ruta)
    curso = buscar_curso(catalogo, args.curso)
    print(formatear_ficha(curso, carpeta))
    problemas = problemas_para_aprobar(curso, carpeta)
    if problemas:
        print("Todavía no se puede aprobar:")
        for problema in problemas:
            print(f"  - {problema}")
        return 1
    if not args.confirmar:
        print(f"Revise la ficha de arriba. Para aprobar, repita con: {COMANDO} cursos aprobar {args.curso} --confirmar")
        return 1
    aprobar_curso(ruta, args.curso, carpeta)
    print(f"{args.curso} APROBADO. El bot ya puede responder con esta ficha.")
    return 0


def _cmd_material(args: argparse.Namespace) -> int:
    destino, quedo = agregar_material(
        _ruta_catalogo(args), args.curso, args.rol, Path(args.archivo), _carpeta_materiales(args)
    )
    print(f"Material {args.rol} de {args.curso} guardado en {destino}.")
    if quedo:
        print(_aviso_sin_aprobar(args.curso))
    return 0


def _cmd_demo(args: argparse.Namespace) -> int:
    ruta = Path(args.catalogo) if args.catalogo else ruta_del_proyecto(RUTA_EJEMPLO)
    _, catalogo = cargar(ruta)
    entradas = [
        (clave, rol, curso.name) for curso in catalogo.all_courses() for rol, clave in curso.assets.items()
    ]
    for aviso in escribir_materiales_de_prueba(entradas, _carpeta_materiales(args)):
        print(aviso)
    print("Listo. Estos archivos son solo de prueba: no los use con clientes. validar los marca como pendientes.")
    return 0


def construir_parser() -> argparse.ArgumentParser:
    comun = argparse.ArgumentParser(add_help=False)
    comun.add_argument("--catalogo", help="ruta de config/cursos.json (por defecto, la de la configuración)")
    comun.add_argument("--materiales", help=f"carpeta de materiales (por defecto: {AJUSTES.carpeta}/)")

    raiz = argparse.ArgumentParser(
        prog="python -m chatbot.admin",
        description="Cursos, promociones y materiales del chatbot. No necesita el número de WhatsApp.",
    )
    grupos = raiz.add_subparsers(dest="grupo", required=True)

    cursos = grupos.add_parser("cursos", help="listar y cambiar cursos")
    acciones = cursos.add_subparsers(dest="accion", required=True)
    a = acciones.add_parser("listar", parents=[comun], help="tabla de cursos")
    a.set_defaults(func=_cmd_listar)
    a = acciones.add_parser("agregar", parents=[comun], help="agrega un curso sin aprobar")
    a.add_argument("--id", required=True, help="minúsculas, números y guiones, por ejemplo excel-basico")
    a.add_argument("--nombre", required=True, help="nombre que ve el cliente")
    a.add_argument("--alias", action="append", help="repetible; si no se pone, se usa el nombre")
    a.set_defaults(func=_cmd_agregar)
    a = acciones.add_parser("ficha", parents=[comun], help="cambia un campo de la ficha")
    a.add_argument("curso", help="id del curso")
    a.add_argument("--campo", required=True, help=f"uno de: {', '.join(CAMPOS_FICHA)}")
    a.add_argument("--valor", required=True, help="texto tal como lo debe leer el cliente")
    a.set_defaults(func=_cmd_ficha)
    a = acciones.add_parser("promocion-agregar", parents=[comun], help="agrega una promoción con vencimiento")
    a.add_argument("curso", help="id del curso")
    a.add_argument("--texto", required=True)
    a.add_argument("--vence", required=True, help="fecha AAAA-MM-DD; la promoción vale hasta ese día")
    a.set_defaults(func=_cmd_promo_agregar)
    a = acciones.add_parser("promocion-quitar", parents=[comun], help="quita una promoción por su texto")
    a.add_argument("curso", help="id del curso")
    a.add_argument("--texto", required=True, help="texto exacto de la promoción")
    a.set_defaults(func=_cmd_promo_quitar)
    a = acciones.add_parser("aprobar", parents=[comun], help="aprueba el curso si está completo")
    a.add_argument("curso", help="id del curso")
    a.add_argument("--confirmar", action="store_true", help="sin esta opción solo muestra la ficha")
    a.set_defaults(func=_cmd_aprobar)

    materiales = grupos.add_parser("materiales", help="cargar brochure o video")
    acciones = materiales.add_subparsers(dest="accion", required=True)
    a = acciones.add_parser("agregar", parents=[comun], help="copia el archivo a materiales/")
    a.add_argument("curso", help="id del curso")
    a.add_argument("--rol", required=True, help="brochure (PDF) o video (MP4)")
    a.add_argument("--archivo", required=True, help="ruta del archivo en su computadora")
    a.set_defaults(func=_cmd_material)

    validar = grupos.add_parser("validar", parents=[comun], help="revisa el catálogo y muestra los pendientes")
    validar.set_defaults(func=_cmd_validar)
    demo = grupos.add_parser(
        "demo-materiales", parents=[comun], help="crea PDF de prueba (NO USAR CON CLIENTES) para cada rol"
    )
    demo.set_defaults(func=_cmd_demo)
    return raiz


def main(argv: Sequence[str] | None = None) -> int:
    try:
        args = construir_parser().parse_args(argv)
    except SystemExit as exc:  # --help, o uso incorrecto que argparse ya explicó
        return int(exc.code or 0)
    try:
        return args.func(args)
    except (ErrorEscritura, ErrorMaterial) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1
    except OSError as exc:  # disco lleno, permisos, archivo en uso
        print(f"ERROR al leer o escribir un archivo: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
