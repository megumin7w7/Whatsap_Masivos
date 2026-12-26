"""Cursos, promociones y materiales desde el panel: lo mismo que `python -m chatbot.admin`, en pantalla.

Cada ruta llama a la misma función de catalogo_escritura que usa la consola, así que las reglas son las mismas:
el curso nace sin aprobar, un cambio que ve el cliente lo desaprueba y aprobar exige pasar la misma revisión.
Aquí no se decide ninguna regla del catálogo. Nada de este módulo envía mensajes ni usa la cola de salida.

Dos diferencias con la consola, ambas más estrictas: los cambios hechos desde el panel van de uno en uno
(candado), y para aprobar hay que devolver la huella de la ficha revisada; si alguien la cambió, responde 409.

El bot carga el catálogo al arrancar. `pendiente_de_reinicio` dice si lo que está en uso difiere de lo guardado.
"""

import hashlib
import json
import logging
import tempfile
import threading
import time
from collections.abc import Callable, Iterator, Sequence
from contextlib import contextmanager
from datetime import date
from pathlib import Path
from typing import Annotated, Any

from fastapi import APIRouter, HTTPException, Query, Request
from fastapi import Path as EnRuta
from pydantic import BaseModel, Field
from starlette.concurrency import run_in_threadpool

from chatbot import catalogo_escritura as escritura
from chatbot.admin import formatear_ficha
from chatbot.catalog import PLACEHOLDER, ROLES_ARCHIVO, normalize
from chatbot.contracts import CourseSheet
from chatbot.materiales import (
    ErrorMaterial,
    es_material_de_prueba,
    extensiones_de,
    limite_de,
    ruta_de_material,
)

logger = logging.getLogger(__name__)
IdCurso = Annotated[str, EnRuta(pattern=r"^[a-z0-9][a-z0-9-]*$", max_length=80)]


class CursoNuevo(BaseModel):
    id: str = Field(max_length=80)
    nombre: str = Field(max_length=200)
    alias: list[Annotated[str, Field(max_length=200)]] = Field(default_factory=list, max_length=20)


class CampoFicha(BaseModel):
    campo: str
    valor: str = Field(max_length=2000)


class PromocionNueva(BaseModel):
    texto: str = Field(max_length=1000)
    vence: str


class PromocionTexto(BaseModel):
    texto: str


class Aprobacion(BaseModel):
    huella: str


def _sin_comando(texto: str) -> str:
    """Quita la parte 'python -m chatbot.admin ...' de un mensaje pensado para la consola."""
    return texto.partition(f": {escritura.COMANDO}")[0]


def _nombre_seguro(nombre: str, rol: str) -> str:
    """Nombre del archivo para el temporal. Rechaza la extensión antes de recibir el contenido."""
    base = "".join(c for c in nombre.replace("\\", "/").rpartition("/")[2] if c.isprintable()).strip()
    extension = Path(base).suffix.lower()
    permitidas = extensiones_de(rol)
    if extension not in permitidas:
        raise ErrorMaterial(f"para {rol} use un archivo {' o '.join(permitidas)}; {base or 'el archivo'} no lo es")
    return f"{Path(base).stem[:60]}{extension}"


def build_cursos_router(bot: Any, catalogo: Path, carpeta: Path, protegida: Sequence[Any]) -> APIRouter:
    """Rutas /panel/cursos. `protegida` son las dependencias de acceso del panel."""
    router = APIRouter(prefix="/panel/cursos", tags=["cursos"], dependencies=list(protegida))
    candado = threading.Lock()
    arranque = time.time()

    @contextmanager
    def operacion() -> Iterator[None]:
        """Un cambio a la vez, y los errores de la consola como respuestas en español."""
        try:
            with candado:
                yield
        except (escritura.ErrorEscritura, ErrorMaterial) as exc:
            texto = _sin_comando(str(exc)).replace(f"{catalogo}: ", "")
            raise HTTPException(status_code=422, detail=texto) from exc
        except OSError as exc:  # disco lleno, permisos, archivo en uso
            logger.exception("no se pudo leer o escribir el catálogo o los materiales")
            raise HTTPException(status_code=500, detail="No se pudo leer o escribir un archivo en el servidor.") from exc

    def material(curso: CourseSheet, rol: str) -> dict[str, Any] | None:
        clave = curso.assets.get(rol)
        if clave is None:
            return None
        try:
            ruta = ruta_de_material(clave, carpeta, rol=rol)
        except ErrorMaterial as exc:
            return {"nombre": clave, "problema": str(exc)}
        datos = ruta.stat()
        problema = None
        if es_material_de_prueba(ruta):
            problema = "es material de prueba, no se puede usar con clientes"
        elif rol == "video" and ruta.suffix.lower() != ".mp4":
            problema = "es un PDF, solo sirve como prueba; cargue un MP4"
        return {"nombre": ruta.name, "bytes": datos.st_size, "modificado": datos.st_mtime, "problema": problema}

    def huella(curso: CourseSheet, archivos: dict[str, Any]) -> str:
        """Cambia si cambia cualquier cosa de la ficha o de sus archivos."""
        partes = [curso.course_id, curso.name, curso.aliases, sorted(curso.facts.items()),
                  [(p.text, p.expires_on) for p in curso.promotions], sorted(curso.assets.items()), archivos]
        return hashlib.sha256(json.dumps(partes, ensure_ascii=False).encode("utf-8")).hexdigest()

    def reinicio(curso: CourseSheet, archivos: dict[str, Any]) -> str | None:
        """Aviso si el bot en marcha usa otra versión de este curso. None si no hace falta reiniciar."""
        en_uso = bot.catalog.approved_by_id(curso.course_id)
        if en_uso is None:
            return "Reinicie el servidor para que el bot empiece a usar este curso." if curso.approved else None
        if not curso.approved:
            return "El bot sigue usando la versión anterior, ya aprobada, hasta que se reinicie el servidor."
        cambio_archivo = any(a and a.get("modificado", 0) > arranque for a in archivos.values())
        if en_uso != curso or cambio_archivo:
            return "El bot sigue usando la versión anterior hasta que se reinicie el servidor."
        return None

    def resumen(curso: CourseSheet) -> dict[str, Any]:
        hoy = escritura.hoy_lima()
        archivos = {rol: material(curso, rol) for rol in ROLES_ARCHIVO}
        return {
            "id": curso.course_id,
            "nombre": curso.name,
            "alias": list(curso.aliases),
            "aprobado": curso.approved,
            "ficha": {campo: curso.facts.get(campo, "") for campo in escritura.CAMPOS_FICHA},
            "por_definir": [
                c for c in escritura.FICHA_CLAVES if normalize(curso.facts.get(c, "")) in ("", PLACEHOLDER)
            ],
            "promociones": [
                {
                    "texto": p.text,
                    "vence": p.expires_on,
                    "vigente": p.expires_on is None or date.fromisoformat(p.expires_on) >= hoy,
                }
                for p in curso.promotions
            ],
            "archivos": archivos,
            "problemas": [_sin_comando(p) for p in escritura.problemas_para_aprobar(curso, carpeta)],
            "pendiente_de_reinicio": reinicio(curso, archivos),
            "huella": huella(curso, archivos),
        }

    def leer(curso_id: str) -> CourseSheet:
        return escritura.buscar_curso(escritura.cargar(catalogo)[1], curso_id)

    def cambiar(curso_id: str, que: str, cambio: Callable[[], bool]) -> dict[str, Any]:
        with operacion():
            quedo = cambio()
            logger.info("panel: %s en %s%s", que, curso_id, " (quedó sin aprobar)" if quedo else "")
            return {"curso": resumen(leer(curso_id)), "quedo_sin_aprobar": quedo}

    # Las rutas son `def` y no `async def`: leen y escriben en disco, y así no frenan los chats.

    @router.get("")
    def listar() -> dict[str, Any]:
        with operacion():
            return {"cursos": [resumen(c) for c in escritura.cargar(catalogo)[1].all_courses()]}

    @router.post("", status_code=201)
    def agregar(cuerpo: CursoNuevo) -> dict[str, Any]:
        def crear() -> bool:
            escritura.agregar_curso(catalogo, cuerpo.id, cuerpo.nombre, cuerpo.alias)
            return False

        return cambiar(cuerpo.id.strip(), "curso agregado", crear)

    @router.post("/{curso_id}/ficha")
    def ficha(cuerpo: CampoFicha, curso_id: IdCurso) -> dict[str, Any]:
        return cambiar(
            curso_id, "ficha", lambda: escritura.poner_campo_ficha(catalogo, curso_id, cuerpo.campo, cuerpo.valor)
        )

    @router.post("/{curso_id}/promociones")
    def promocion_agregar(cuerpo: PromocionNueva, curso_id: IdCurso) -> dict[str, Any]:
        return cambiar(
            curso_id,
            "promoción agregada",
            lambda: escritura.agregar_promocion(catalogo, curso_id, cuerpo.texto, cuerpo.vence),
        )

    @router.post("/{curso_id}/promociones/quitar")
    def promocion_quitar(cuerpo: PromocionTexto, curso_id: IdCurso) -> dict[str, Any]:
        return cambiar(
            curso_id, "promoción quitada", lambda: escritura.quitar_promocion(catalogo, curso_id, cuerpo.texto)
        )

    @router.post("/{curso_id}/materiales/{rol}")
    async def cargar_material(
        request: Request, curso_id: IdCurso, rol: str, nombre: Annotated[str, Query(max_length=300)]
    ) -> dict[str, Any]:
        """El archivo es el cuerpo de la petición. Se corta apenas supera el límite del rol."""
        with tempfile.TemporaryDirectory(prefix="panel-material-") as temporal:
            try:
                origen = Path(temporal) / _nombre_seguro(nombre, rol)
                limite = limite_de(rol)
            except ErrorMaterial as exc:
                raise HTTPException(status_code=422, detail=str(exc)) from exc
            recibido = 0
            with origen.open("wb") as destino:
                async for trozo in request.stream():
                    recibido += len(trozo)
                    if recibido > limite:
                        raise HTTPException(
                            status_code=413, detail=f"El archivo pasa el límite de {limite // 1_000_000} MB para {rol}."
                        )
                    destino.write(trozo)
            return await run_in_threadpool(
                cambiar,
                curso_id,
                f"{rol} cargado",
                lambda: escritura.agregar_material(catalogo, curso_id, rol, origen, carpeta)[1],
            )

    @router.get("/{curso_id}/revision")
    def revision(curso_id: IdCurso) -> dict[str, Any]:
        """Lo mismo que `cursos aprobar` sin --confirmar: muestra la ficha y no aprueba nada."""
        with operacion():
            curso = leer(curso_id)
            datos = resumen(curso)
            return {
                "ficha": formatear_ficha(curso, carpeta),
                "problemas": datos["problemas"],
                "huella": datos["huella"],
            }

    @router.post("/{curso_id}/aprobar")
    def aprobar(cuerpo: Aprobacion, curso_id: IdCurso) -> dict[str, Any]:
        """Lo mismo que `cursos aprobar --confirmar`, solo sobre la ficha que se revisó."""
        with operacion():
            if resumen(leer(curso_id))["huella"] != cuerpo.huella:
                raise HTTPException(status_code=409, detail="La ficha cambió después de revisarla. Revísela otra vez.")
            escritura.aprobar_curso(catalogo, curso_id, carpeta)
            logger.info("panel: %s APROBADO", curso_id)
            return {"curso": resumen(leer(curso_id)), "quedo_sin_aprobar": False}

    return router
