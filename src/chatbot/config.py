"""Configuración del bot y banco de frases.

Cada campo de Settings tiene un valor por defecto. Se puede sobreescribir con variables de
entorno con prefijo CHATBOT_ (por ejemplo CHATBOT_DEBOUNCE_SECONDS=2.5). Los secretos nunca
van en este archivo ni en el repositorio: solo por variables de entorno.

Las rutas relativas cuelgan de la raíz del proyecto (CHATBOT_RAIZ o, si no existe, el repositorio), no de la
carpeta desde la que se ejecuta el comando (ruta_del_proyecto).
Las frases que ve el cliente viven en config/frases.json. Luis puede editarlas sin tocar código;
cargar_frases las valida al arrancar: un placeholder inexistente o una cifra escrita a mano es error.

Los valores marcados ASSUMPTION salen de docs/SUPUESTOS.md y se confirman con Luis.
"""

from __future__ import annotations

import json
import math
import os
import re
import string
from collections.abc import Mapping
from dataclasses import dataclass, fields
from datetime import time as dtime
from functools import lru_cache
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from chatbot import paths

# Carpeta del repositorio, donde está el código. Las pruebas la usan para sus archivos del repositorio.
# Las rutas de datos y de configuración salen de paths.raiz(), que respeta CHATBOT_RAIZ.
RAIZ = Path(__file__).resolve().parents[2]
ENV_PREFIX = "CHATBOT_"
MODES = ("off", "shadow", "live")
# El horario de atención es de Lima y no es configurable: CHATBOT_TIMEZONE solo puede valer esto.
ZONA_DEL_CENTRO = "America/Lima"
RUTA_FRASES_DEFECTO = "config/frases.json"
# Campos de Settings que son rutas: si vienen relativas, cuelgan de la raíz del proyecto.
CAMPOS_DE_RUTA = ("db_path", "catalog_path", "frases_path", "faq_path", "entrenamiento_path", "models_dir")
_TRUE = {"1", "true", "si", "sí", "yes", "on"}
_FALSE = {"0", "false", "no", "off", ""}
_TUPLAS_DE_TEXTO = frozenset({"piloto_cursos"})
_ID_CURSO = re.compile(r"^[a-z0-9][a-z0-9-]*$")
_TIPO_ESPERADO = {
    int: "un número entero",
    float: "un número, por ejemplo 3.0",
    dtime: "una hora HH:MM",
    tuple: "valores separados por coma",
}


@dataclass(frozen=True)
class Settings:
    # Fija: solo se acepta ZONA_DEL_CENTRO (ver validate).
    timezone: str = ZONA_DEL_CENTRO
    # ASSUMPTION (SUPUESTOS #6): "el centro" es un marcador hasta tener el nombre real.
    center_name: str = "el centro"
    # ASSUMPTION (SUPUESTOS #7): silencio que cierra un lote de mensajes seguidos.
    debounce_seconds: float = 3.0
    # ASSUMPTION (SUPUESTOS #7): tope desde el primer mensaje del lote.
    max_hold_seconds: float = 10.0
    # Intentos totales de envío de un texto antes de marcarlo fallido.
    text_retry_max: int = 5
    # Consumidores de archivos en paralelo (los textos tienen su propio consumidor).
    file_workers: int = 2
    # ASSUMPTION (SUPUESTOS #5): lunes a sábado; 0 = lunes, como datetime.weekday().
    business_days: tuple[int, ...] = (0, 1, 2, 3, 4, 5)
    # ASSUMPTION (SUPUESTOS #5): horario de atención, hora de Lima.
    business_open: dtime = dtime(9, 0)
    business_close: dtime = dtime(19, 0)
    # ASSUMPTION: tras este silencio (minutos) el siguiente mensaje vuelve a saludar.
    session_gap_minutes: int = 180
    # ASSUMPTION (SUPUESTOS #46 y revisión de Luis): un mensaje pendiente con más de estos minutos no se responde (caduca).
    antiguedad_maxima_minutos: int = 30
    # Las rutas por defecto salen de chatbot.paths: el mismo resultado desde cualquier carpeta.
    db_path: str = str(paths.ruta("runs", "chatbot.db"))
    # config/cursos.json es el catálogo activo. Sin fichas aprobadas el bot no da datos de cursos.
    catalog_path: str = str(paths.ruta("config", "cursos.json"))
    frases_path: str = str(paths.ruta("config", "frases.json"))
    faq_path: str = str(paths.ruta("data", "faq.json"))
    entrenamiento_path: str = str(paths.ruta("data", "entrenamiento", "intenciones.csv"))
    # Modelo de intenciones guardado. Si no existe, se entrena desde entrenamiento_path.
    models_dir: str = str(paths.ruta("models"))
    # ASSUMPTION: LLM local opcional (llama-server, API tipo OpenAI). Vacío = sin LLM.
    llm_url: str = ""
    # ASSUMPTION: piloto nocturno. Fuera de horario, el bot responde solo para los cursos de piloto_cursos.
    piloto_nocturno_activo: bool = False
    piloto_cursos: tuple[str, ...] = ()
    # off: solo registra mensajes. shadow: decide y guarda, no envía. live: envía.
    mode: str = "shadow"
    # Apagado de emergencia: no se envía nada y cada chat pasa a un asesor.
    kill_switch: bool = False


def _parse(name: str, raw: str, default: object) -> object:
    variable = f"{ENV_PREFIX}{name.upper()}"
    if isinstance(default, bool):
        valor = raw.strip().lower()
        if valor in _TRUE:
            return True
        if valor in _FALSE:
            return False
        raise ValueError(f"{variable}: booleano no válido: {raw!r}")
    if isinstance(default, str):
        return raw.strip()
    try:
        if isinstance(default, int):
            return int(raw)
        if isinstance(default, float):
            numero = float(raw)
            if not math.isfinite(numero):
                raise ValueError("no es un número finito")
            return numero
        if isinstance(default, dtime):
            return dtime.fromisoformat(raw.strip())
        if isinstance(default, tuple):
            if name in _TUPLAS_DE_TEXTO:
                return tuple(parte.strip() for parte in raw.split(",") if parte.strip())
            return tuple(int(parte) for parte in raw.split(",") if parte.strip())
    except ValueError as exc:
        raise ValueError(f"{variable}: valor no válido {raw!r} (se espera {_TIPO_ESPERADO[type(default)]})") from exc
    raise TypeError(f"tipo de configuración no soportado para {name}")


def validate(settings: Settings) -> None:
    """Falla en voz alta si la configuración no tiene sentido."""
    if settings.timezone != ZONA_DEL_CENTRO:
        raise ValueError(
            f"CHATBOT_TIMEZONE no se puede cambiar: el horario del centro es {ZONA_DEL_CENTRO} y no es configurable "
            f"(valor recibido: {settings.timezone!r}). Quita la variable o déjala en {ZONA_DEL_CENTRO}."
        )
    if settings.mode not in MODES:
        raise ValueError(f"mode debe ser uno de {MODES}, no {settings.mode!r}")
    if settings.debounce_seconds < 0 or settings.max_hold_seconds <= 0:
        raise ValueError("debounce_seconds >= 0 y max_hold_seconds > 0")
    if settings.max_hold_seconds < settings.debounce_seconds:
        raise ValueError("max_hold_seconds no puede ser menor que debounce_seconds")
    if settings.text_retry_max < 1 or settings.file_workers < 1:
        raise ValueError("text_retry_max y file_workers deben ser >= 1")
    if not settings.business_days or not set(settings.business_days) <= set(range(7)):
        raise ValueError("business_days debe contener días 0 a 6")
    if settings.business_open >= settings.business_close:
        raise ValueError("business_open debe ser anterior a business_close")
    if settings.session_gap_minutes < 0:
        raise ValueError("session_gap_minutes no puede ser negativo")
    try:
        ZoneInfo(settings.timezone)
    except ZoneInfoNotFoundError as exc:
        raise ValueError(f"zona horaria desconocida: {settings.timezone}") from exc
    for campo in ("db_path", "catalog_path", "frases_path", "faq_path", "entrenamiento_path", "models_dir"):
        if not str(getattr(settings, campo)).strip():
            raise ValueError(f"{campo} no puede estar vacío")
    for curso_id in settings.piloto_cursos:
        if not _ID_CURSO.match(curso_id):
            raise ValueError(f"id de curso del piloto no válido: {curso_id!r}")
    if settings.piloto_nocturno_activo and not settings.piloto_cursos:
        raise ValueError("piloto_nocturno_activo=true necesita piloto_cursos (ids de los cursos del piloto)")


def load_settings(environ: Mapping[str, str] | None = None, **overrides: object) -> Settings:
    """Construye Settings desde variables CHATBOT_* y argumentos explícitos (estos ganan).

    Las rutas relativas (de la variable o del argumento) cuelgan de la raíz del proyecto, igual que los valores
    por defecto, así que el resultado no depende de la carpeta desde la que se ejecute el comando.
    """
    entorno = os.environ if environ is None else environ
    valores: dict[str, object] = {}
    for campo in fields(Settings):
        clave = ENV_PREFIX + campo.name.upper()
        if clave in entorno:
            valores[campo.name] = _parse(campo.name, entorno[clave], campo.default)
    valores.update(overrides)
    for campo in CAMPOS_DE_RUTA:
        if campo in valores:
            valores[campo] = _ubicar(str(valores[campo]))
    settings = Settings(**valores)  # type: ignore[arg-type]
    validate(settings)
    return settings


def _ubicar(valor: str) -> str:
    texto = valor.strip()
    if not texto or texto == ":memory:":
        return texto  # vacío lo rechaza validate; :memory: es la base en memoria, no una ruta
    return str(ruta_del_proyecto(texto))


def ruta_del_proyecto(valor: str | Path) -> Path:
    """Ruta absoluta; las relativas cuelgan de la raíz del proyecto (CHATBOT_RAIZ o el repositorio)."""
    relativa = Path(valor)
    return relativa if relativa.is_absolute() else paths.raiz() / relativa


# --- banco de frases ----------------------------------------------------------------

class FrasesError(ValueError):
    """Banco de frases inválido. El mensaje indica el archivo y la clave."""


_CAMPOS_CURSO = ("nombre", "precio", "inicio", "horario", "modalidad", "duracion", "certificado", "requisitos")
# Placeholders que puede usar cada frase. Cualquier otro es error al arrancar.
_FRASES_SIMPLES: dict[str, frozenset[str]] = {
    "saludo_manana": frozenset(),
    "saludo_tarde": frozenset(),
    "saludo_noche": frozenset(),
    "bienvenida": frozenset({"saludo", "centro_al", "centro_del"}),
    "menu": frozenset(),
    "pedir_curso": frozenset({"lista"}),
    "pedir_curso_material": frozenset({"material", "lista"}),
    "repreguntar_curso": frozenset({"lista"}),
    "item_curso": frozenset({"numero", "nombre"}),
    "aclaracion": frozenset(),
    "gracias": frozenset(),
    "adjunto": frozenset({"tipo"}),
    "material_faltante": frozenset({"material"}),
    "traspaso_en_horario": frozenset(),
    "traspaso_fuera_horario": frozenset({"cuando"}),
    "cuando_hoy": frozenset({"hora"}),
    "cuando_manana": frozenset({"hora"}),
    "cuando_dia": frozenset({"dia", "hora"}),
    "no_gracias": frozenset(),
    "despues": frozenset(),
    "envio_brochure": frozenset({"nombre"}),
    "envio_video": frozenset({"nombre"}),
    "info_curso": frozenset(_CAMPOS_CURSO),
    "promocion": frozenset({"texto"}),
    "caption_brochure": frozenset({"nombre"}),
    "caption_video": frozenset({"nombre"}),
}
_NLU_CLAVES = {
    "precio": "precio", "horario": "horario", "modalidad": "modalidad", "duracion": "duracion",
    "certificado": "certificado", "requisitos": "requisitos", "inicio": "inicio", "ubicacion": "ubicacion",
}
_NLU_FIJAS: dict[str, frozenset[str]] = {"saludo": frozenset({"centro_al"}), "despedida": frozenset()}
_CLAVES_RAIZ = frozenset(_FRASES_SIMPLES) | {"dias_semana", "nlu", "nlu_fijas"}


def _revisar_texto(valor: Any, permitidos: frozenset[str], origen: str, ruta: str) -> str:
    if not isinstance(valor, str) or not valor.strip():
        raise FrasesError(f"{origen}: '{ruta}' debe ser texto no vacío")
    try:
        partes = list(string.Formatter().parse(valor))
    except ValueError as exc:
        raise FrasesError(f"{origen}: '{ruta}' tiene llaves mal cerradas: {exc}") from exc
    for literal, campo, spec, conversion in partes:
        if any(caracter.isdigit() for caracter in literal):
            raise FrasesError(
                f"{origen}: '{ruta}' tiene una cifra escrita a mano ({literal.strip()!r}). "
                "Las cifras solo pueden venir de la ficha: usa un placeholder."
            )
        if campo is None:
            continue
        if campo == "" or campo.isdigit():
            raise FrasesError(f"{origen}: '{ruta}' tiene un placeholder sin nombre; use uno de {sorted(permitidos)}")
        if spec or conversion:
            raise FrasesError(f"{origen}: '{ruta}' no admite formato en el placeholder {{{campo}}}")
        if campo not in permitidos:
            raise FrasesError(
                f"{origen}: '{ruta}' usa el placeholder {{{campo}}} que no existe; válidos: {sorted(permitidos)}"
            )
    return valor


class Frases:
    """Banco de frases validado. Los textos salen de config/frases.json, nunca de código."""

    def __init__(self, datos: Mapping[str, Any], origen: str = "<frases>") -> None:
        self._origen = origen
        self._datos = _validar(datos, origen)

    def texto(self, clave: str, **valores: Any) -> str:
        plantilla = self._datos[clave]
        try:
            return plantilla.format(**valores)
        except KeyError as exc:
            raise FrasesError(f"{self._origen}: falta el valor del placeholder {exc} en '{clave}'") from exc

    def dias_semana(self) -> tuple[str, ...]:
        return tuple(self._datos["dias_semana"])

    def nlu_plantillas(self) -> dict[str, str]:
        """Plantillas de respuesta por intención (con {nombre} y la clave de la ficha)."""
        return dict(self._datos["nlu"])

    def nlu_fijas(self, **valores: Any) -> dict[str, str]:
        return {clave: plantilla.format(**valores) for clave, plantilla in self._datos["nlu_fijas"].items()}


def _validar(datos: Any, origen: str) -> dict[str, Any]:
    if not isinstance(datos, dict):
        raise FrasesError(f"{origen}: la raíz debe ser un objeto JSON")
    for clave in datos:
        if not clave.startswith("_") and clave not in _CLAVES_RAIZ:
            raise FrasesError(f"{origen}: clave desconocida '{clave}' (revisa si hay un error de escritura)")
    resultado: dict[str, Any] = {}
    for clave, permitidos in _FRASES_SIMPLES.items():
        if clave not in datos:
            raise FrasesError(f"{origen}: falta la frase '{clave}'")
        resultado[clave] = _revisar_texto(datos[clave], permitidos, origen, clave)
    dias = datos.get("dias_semana")
    if not isinstance(dias, list) or len(dias) != 7 or not all(isinstance(d, str) and d.strip() for d in dias):
        raise FrasesError(f"{origen}: 'dias_semana' debe ser una lista de 7 nombres (lunes a domingo)")
    if any(any(c.isdigit() for c in d) for d in dias):
        raise FrasesError(f"{origen}: 'dias_semana' no puede tener cifras")
    resultado["dias_semana"] = [d.strip() for d in dias]
    nlu = datos.get("nlu")
    if not isinstance(nlu, dict):
        raise FrasesError(f"{origen}: falta el objeto 'nlu'")
    for intencion in _NLU_CLAVES:
        if intencion not in nlu:
            raise FrasesError(f"{origen}: falta la plantilla nlu.{intencion}")
    for intencion in nlu:
        if intencion.startswith("_"):
            continue
        if intencion not in _NLU_CLAVES:
            raise FrasesError(f"{origen}: intención desconocida en nlu: '{intencion}'")
        permitidos = frozenset({"nombre", _NLU_CLAVES[intencion]})
        _revisar_texto(nlu[intencion], permitidos, origen, f"nlu.{intencion}")
    resultado["nlu"] = {i: nlu[i] for i in _NLU_CLAVES}
    fijas = datos.get("nlu_fijas")
    if not isinstance(fijas, dict):
        raise FrasesError(f"{origen}: falta el objeto 'nlu_fijas'")
    for intencion, permitidos in _NLU_FIJAS.items():
        if intencion not in fijas:
            raise FrasesError(f"{origen}: falta la respuesta nlu_fijas.{intencion}")
        _revisar_texto(fijas[intencion], permitidos, origen, f"nlu_fijas.{intencion}")
    resultado["nlu_fijas"] = {i: fijas[i] for i in _NLU_FIJAS}
    return resultado


def cargar_frases(ruta: str | Path) -> Frases:
    ruta = Path(ruta)
    try:
        datos = json.loads(ruta.read_text(encoding="utf-8"))
    except FileNotFoundError as exc:
        raise FrasesError(f"no existe el banco de frases: {ruta}") from exc
    except json.JSONDecodeError as exc:
        raise FrasesError(f"JSON inválido en {ruta}: {exc}") from exc
    return Frases(datos, origen=str(ruta))


@lru_cache(maxsize=1)
def frases_por_defecto() -> Frases:
    """Banco de frases de config/frases.json (cacheado)."""
    return cargar_frases(ruta_del_proyecto(RUTA_FRASES_DEFECTO))
