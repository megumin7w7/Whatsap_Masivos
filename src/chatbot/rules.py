"""Reglas del bot. Función pura: sin I/O.

decide(batch, state, catalog, now_utc, settings, fallback, frases) recibe los mensajes de UN chat
en orden de llegada y devuelve las acciones y el nuevo estado.

Orden de prioridad dentro de un lote:
0. Sticker y reacción: se guardan; no reciben respuesta ni cuentan como "no entendido".
1. Chat en pausa (bot_paused): no hay texto ni acciones (el asesor ve los mensajes en el panel).
2. Caso abierto (handoff_open): no hay texto; se registra un Handoff sin nuevo texto.
3. Mensajes con más de antiguedad_maxima (received_at): no se responden; un caso "mensaje_antiguo".
4. Palabras de traspaso (asesor, persona, humano, reclamo, queja, devolución), salvo cuando una
   negación las anula ("no tengo reclamo"): texto + Handoff.
5. Curso: anuncio; luego respuesta a la lista (número, letra, ordinal, nombre, sí / no / después);
   luego curso nombrado en el texto.
6. Pedido de información (o curso nombrado): texto con la ficha + brochure (+ video si lo pidió).
   Sin curso: lista numerada y se recuerda la pregunta (awaiting_course).
7. Fuera de horario sin piloto para el curso: solo el aviso de cuándo responde un asesor.
8. Saludo o agradecimiento.
9. Solo adjuntos o tipos no soportados sin texto: se pide texto; el segundo seguido pasa a asesor.
10. Texto no entendido: intención confiable (asesor, reclamo, brochure, video, dato del curso), luego
   FAQ y LLM; si nada sirve, una aclaración; el segundo seguido pasa a asesor.

Todo texto que sale viene del banco de frases (config/frases.json). Las cifras de cursos solo
vienen de la ficha aprobada o del horario del centro (configuración).
"""

from __future__ import annotations

import re
from dataclasses import dataclass, replace
from datetime import datetime, time as dtime, timedelta
from typing import Any, Sequence

from chatbot.catalog import FICHA_CLAVES, Catalog, active_promotions, lima_now, normalize
from chatbot.config import Frases, Settings, frases_por_defecto
from chatbot.contracts import (
    Action,
    ChatState,
    CourseSheet,
    Decision,
    Fallback,
    Handoff,
    InboundMessage,
    MessageKind,
    OutboundFile,
    OutboundText,
)
from chatbot.nlu.extraccion import extraer_fecha_interes, extraer_personas

# ASSUMPTION (SUPUESTOS #32): palabras de traspaso por palabra completa y sin acentos; "personalizado" no activa traspaso.
MOTIVOS_TRASPASO: tuple[tuple[re.Pattern[str], str], ...] = (
    (re.compile(r"\b(asesor|asesora|asesores|asesoras)\b"), "pidio_asesor"),
    (re.compile(r"\b(persona|personas)\b"), "pidio_asesor"),
    (re.compile(r"\b(humano|humana|humanos|humanas)\b"), "pidio_asesor"),
    (re.compile(r"\breclamos?\b"), "reclamo"),
    (re.compile(r"\bqueja(s)?\b"), "queja"),
    (re.compile(r"\bdevolu(cion|ciones)\b"), "devolucion"),
)
INFO_RE = re.compile(
    r"\b(info|informacion|informes?|precios?|costos?|cuesta|cuanto|brochure|folleto|video|videos|"
    r"horarios?|inicios?|inicia|empieza|empiezan|comienza|comienzan|arranca|arrancan|fechas?|duracion|modalidad|"
    r"certificados?|requisitos?|temario|silabo|vacantes?)\b"
)
VIDEO_RE = re.compile(r"\bvideos?\b")
SALUDO_RE = re.compile(r"\b(hola|holi|ola|buenas|buenos dias|buen dia|hey|saludos)\b")
GRACIAS_RE = re.compile(r"\b(gracias|grax|thanks|ok|okey|listo|perfecto|genial|chevere|bacan)\b")
# Respuestas a la lista de cursos (texto ya normalizado).
NO_RE = re.compile(r"no|no gracias|ninguno|ninguna|nada|no me interesa|no me interesa ninguno|no por ahora")
SI_RE = re.compile(r"si|sip|sii|claro|dale|ok si|si por favor|si gracias")
DESPUES_RE = re.compile(r"\b(despues|luego|mas tarde|al rato|en un rato|ahorita no|te escribo)\b")
ORDINALES = {
    "primero": 1, "primera": 1, "uno": 1, "una": 1,
    "segundo": 2, "segunda": 2, "dos": 2,
    "tercero": 3, "tercera": 3, "tres": 3,
    "cuarto": 4, "cuarta": 4, "cuatro": 4,
    "quinto": 5, "quinta": 5, "cinco": 5,
    "sexto": 6, "sexta": 6, "seis": 6,
    "septimo": 7, "septima": 7, "siete": 7,
    "octavo": 8, "octava": 8, "ocho": 8,
    "noveno": 9, "novena": 9, "nueve": 9,
}
_PREFIJOS_ELECCION = frozenset(
    {"el", "la", "los", "las", "opcion", "numero", "letra", "curso", "quiero", "elijo", "me", "interesa", "del", "de"}
)
TIPOS_ADJUNTO = {
    MessageKind.AUDIO: "audio",
    MessageKind.IMAGE: "imagen",
    MessageKind.VIDEO: "video",
    MessageKind.DOCUMENT: "documento",
}
# Intenciones del motor que pasan a un asesor con un caso (las reglas hacen el Handoff).
INTENCION_TRASPASO = {"asesor": "pidio_asesor", "reclamo": "reclamo"}
MATERIALES = ("brochure", "video")
# Intenciones que necesitan un curso para responder (las reglas piden la lista si no hay curso).
INTENCIONES_DEL_CURSO = frozenset({"precio", "horario", "modalidad", "duracion", "certificado", "requisitos", "inicio"})
# Mensajes que se guardan y no reciben respuesta.
SIN_RESPUESTA = frozenset({MessageKind.STICKER, MessageKind.REACTION})
# ASSUMPTION (SUPUESTOS #46 y revisión de Luis): un mensaje pendiente con más de estos minutos no se responde.
# Se usa settings.antiguedad_maxima_minutos si existe; si no, este valor.
ANTIGUEDAD_MAXIMA_MINUTOS = 30
# Palabras que niegan la palabra de traspaso que sigue: "no tengo reclamo", "sin quejas", "ningún reclamo".
# Una negación cuenta si está dentro de las PALABRAS_ANTES_DE_NEGACION palabras anteriores y en la misma cláusula.
NEGACIONES = frozenset({"no", "ni", "sin", "nunca", "jamas", "ningun", "ninguna", "ninguno", "ningunos", "ningunas"})
PALABRAS_ANTES_DE_NEGACION = 6
# Cláusulas: comas, puntos, ! ; ? (y : ¡ ¿) y los conectores adversativos "pero", "sino", "sin embargo" y "no obstante".
# Los conectores, fuera de la lista original, se añadieron en esta corrección: con una ventana de 6 palabras, sin ellos
# "no quiero info sino un asesor" y "no tengo reclamo sin embargo quiero asesor" bloquearían el traspaso.
_SEPARADORES_DE_CLAUSULA = re.compile(r"[.,;:!?¡¿]+|\b(?:pero|sino|sin\s+embargo|no\s+obstante)\b", re.IGNORECASE)


@dataclass(frozen=True)
class Eleccion:
    """Cómo interpretó el bot la respuesta del cliente a la lista de cursos."""

    tipo: str  # "curso" | "si" | "no" | "despues" | "desconocido"
    curso: CourseSheet | None = None


@dataclass(frozen=True)
class _Analisis:
    intencion: str | None
    confiable: bool
    respuesta: Any  # FallbackAnswer | None


@dataclass
class _Turno:
    st: ChatState
    catalog: Catalog
    settings: Settings
    fr: Frases
    fallback: Fallback | None
    chat_id: str
    responder_a: str
    lead: str  # saludo de inicio de sesión; "" si no es sesión nueva
    ahora: datetime  # hora de Lima
    now_utc: datetime
    textos: list[str]
    resumen: str
    datos: str  # fecha de interés y personas mencionadas, para el resumen del caso
    puede: bool = False  # True si el bot puede responder en este momento (horario o piloto)


def saludo(ahora: datetime, fr: Frases | None = None) -> str:
    """Saludo según la hora de Lima: días 05:00-11:59, tardes 12:00-18:59, noches 19:00-04:59."""
    frases = frases_por_defecto() if fr is None else fr
    hora = lima_now(ahora).time()
    if dtime(5, 0) <= hora < dtime(12, 0):
        return frases.texto("saludo_manana")
    if dtime(12, 0) <= hora < dtime(19, 0):
        return frases.texto("saludo_tarde")
    return frases.texto("saludo_noche")


def en_horario(ahora: datetime, settings: Settings) -> bool:
    local = lima_now(ahora)
    return local.weekday() in settings.business_days and settings.business_open <= local.time() < settings.business_close


def proxima_apertura(ahora: datetime, settings: Settings) -> datetime:
    local = lima_now(ahora)
    for desplazamiento in range(8):
        dia = (local + timedelta(days=desplazamiento)).date()
        if dia.weekday() in settings.business_days:
            apertura = datetime.combine(dia, settings.business_open, tzinfo=local.tzinfo)
            if apertura > local:
                return apertura
    raise ValueError("business_days no tiene días válidos")


def antiguedad_maxima(settings: Settings) -> timedelta:
    """Antigüedad máxima de un mensaje pendiente para responderlo: settings.antiguedad_maxima_minutos si existe."""
    minutos = getattr(settings, "antiguedad_maxima_minutos", ANTIGUEDAD_MAXIMA_MINUTOS)
    return timedelta(minutes=minutos)


def mensajes_caducados(batch: Sequence[InboundMessage], now_utc: datetime, settings: Settings) -> list[InboundMessage]:
    """Mensajes del lote recibidos hace más de antiguedad_maxima: no se responden (caducan)."""
    limite = antiguedad_maxima(settings)
    return [m for m in batch if now_utc - m.received_at > limite]


def pilot_allows(now: datetime, course_id: str | None, settings: Settings) -> bool:
    """¿Puede el bot responder normal ahora para este curso?

    Dentro del horario de atención, sí. Fuera de horario, solo si el piloto nocturno está activo
    y el curso está en piloto_cursos. Sin curso, fuera de horario, no.
    """
    if en_horario(now, settings):
        return True
    return settings.piloto_nocturno_activo and course_id is not None and course_id in settings.piloto_cursos


def texto_cuando(apertura: datetime, ahora: datetime, fr: Frases | None = None) -> str:
    frases = frases_por_defecto() if fr is None else fr
    dias = (apertura.date() - lima_now(ahora).date()).days
    hora = apertura.strftime("%H:%M")
    if dias == 0:
        return frases.texto("cuando_hoy", hora=hora)
    if dias == 1:
        return frases.texto("cuando_manana", hora=hora)
    return frases.texto("cuando_dia", dia=frases.dias_semana()[apertura.weekday()], hora=hora)


# ASSUMPTION (SUPUESTOS #37): "el centro" da "al centro" y "del centro"; otro nombre da "a {nombre}" y "de {nombre}".
def a_centro(nombre: str) -> str:
    n = nombre.strip()
    if n.lower().startswith("el "):
        return "al " + n[3:]
    return "a " + n


def _de_centro(nombre: str) -> str:
    n = nombre.strip()
    if n.lower().startswith("el "):
        return "del " + n[3:]
    return "de " + n


def _unir(*partes: str) -> str:
    return "\n\n".join(p for p in partes if p)


def _saludo_inicial(ahora: datetime, settings: Settings, fr: Frases) -> str:
    return fr.texto(
        "bienvenida",
        saludo=saludo(ahora, fr),
        centro_al=a_centro(settings.center_name),
        centro_del=_de_centro(settings.center_name),
    )


def _cuando(t: _Turno) -> str:
    return texto_cuando(proxima_apertura(t.now_utc, t.settings), t.now_utc, t.fr)


def _texto_traspaso(t: _Turno) -> str:
    if en_horario(t.now_utc, t.settings):
        return t.fr.texto("traspaso_en_horario")
    return t.fr.texto("traspaso_fuera_horario", cuando=_cuando(t))


def _resumen_caso(motivo: str, curso: CourseSheet | None, ultimo: str, datos: str) -> str:
    nombre = curso.name if curso is not None else "sin definir"
    base = f"Motivo: {motivo}. Curso: {nombre}. Último mensaje: {ultimo}"
    return f"{base}. {datos}" if datos else base


def _datos_del_lote(textos: list[str], ahora: datetime) -> str:
    texto = " ".join(textos)
    partes: list[str] = []
    fecha = extraer_fecha_interes(texto, ahora.date())
    if fecha is not None:
        partes.append(f"Fecha de interés: {fecha.descripcion()}.")
    personas = extraer_personas(texto)
    if personas is not None:
        partes.append(f"Personas: {personas}.")
    return " ".join(partes)


def _negada(norm: str, inicio: int) -> bool:
    """¿Hay una negación en las PALABRAS_ANTES_DE_NEGACION palabras de justo antes de `inicio` (misma cláusula)?"""
    previas = norm[:inicio].split()[-PALABRAS_ANTES_DE_NEGACION:]
    return any(palabra in NEGACIONES for palabra in previas)


def _motivo_traspaso(textos: list[str]) -> str | None:
    """Motivo del primer traspaso pedido y no negado. Las negaciones se buscan por cláusula ("no, gracias. Una persona")."""
    for texto in textos:
        for clausula in _SEPARADORES_DE_CLAUSULA.split(texto):
            norm = normalize(clausula)
            for patron, motivo in MOTIVOS_TRASPASO:
                for coincidencia in patron.finditer(norm):
                    if not _negada(norm, coincidencia.start()):
                        return motivo
    return None


def _resumen_antiguos(viejos: Sequence[InboundMessage], settings: Settings) -> str:
    """Resumen para el asesor: cuántos mensajes caducaron y el último, con su hora de Lima."""
    minutos = int(antiguedad_maxima(settings).total_seconds() // 60)
    ultimo = viejos[-1]
    textos = [m.text.strip() for m in viejos if m.text and m.text.strip()]
    cuerpo = (textos[-1] if textos else ultimo.kind.value)[:120]
    hora = lima_now(ultimo.received_at).strftime("%d/%m %H:%M")
    cantidad = f"{len(viejos)} mensaje" + ("s" if len(viejos) != 1 else "")
    return f"{cantidad} de más de {minutos} min sin respuesta automática. Último ({hora}): {cuerpo}"


def _curso_de_anuncio(batch: list[InboundMessage], catalog: Catalog) -> CourseSheet | None:
    for msg in batch:
        if msg.referral is not None:
            curso = catalog.find_by_referral(msg.referral)
            if curso is not None:
                return curso
    return None


def _curso_en_textos(textos: list[str], catalog: Catalog) -> CourseSheet | None:
    for texto in textos:
        curso = catalog.find_by_text(texto)
        if curso is not None:
            return curso
    return None


def _indice_de_lista(norm: str, cantidad: int) -> int | None:
    """Posición (0 = primero) que nombra la respuesta: "2", "el 2", "B", "el primero", "curso a"."""
    fichas = norm.split()
    while fichas and fichas[0] in _PREFIJOS_ELECCION:
        fichas.pop(0)
    if len(fichas) != 1:
        return None
    ficha = fichas[0]
    if ficha.isdigit():
        numero = int(ficha)
    elif ficha in ORDINALES:
        numero = ORDINALES[ficha]
    elif len(ficha) == 1 and "a" <= ficha <= "i":
        numero = ord(ficha) - ord("a") + 1
    else:
        return None
    return numero - 1 if 1 <= numero <= cantidad else None


def interpretar_eleccion(texto: str, catalog: Catalog) -> Eleccion:
    """Interpreta una respuesta a la lista de cursos. Función pura.

    Orden: nombre o alias de un curso aprobado; número, letra u ordinal de la lista;
    "no"; "después"; "sí". Lo que no encaja es "desconocido".
    """
    norm = normalize(texto)
    if not norm:
        return Eleccion("desconocido")
    curso = catalog.find_by_text(texto)
    if curso is not None:
        return Eleccion("curso", curso)
    cursos = catalog.approved_courses()
    indice = _indice_de_lista(norm, len(cursos))
    if indice is not None:
        return Eleccion("curso", cursos[indice])
    if NO_RE.fullmatch(norm):
        return Eleccion("no")
    if DESPUES_RE.search(norm):
        return Eleccion("despues")
    if SI_RE.fullmatch(norm):
        return Eleccion("si")
    return Eleccion("desconocido")


def _elegir_curso(t: _Turno, batch: list[InboundMessage]) -> tuple[CourseSheet | None, Eleccion | None]:
    elegido = _curso_de_anuncio(batch, t.catalog)
    if elegido is not None:
        return elegido, None
    eleccion: Eleccion | None = None
    if t.st.awaiting_course and t.textos:
        cursos = t.catalog.approved_courses()
        eleccion = Eleccion("desconocido")
        for texto in t.textos:
            interpretado = interpretar_eleccion(texto, t.catalog)
            if interpretado.tipo != "desconocido":
                eleccion = interpretado
                break
        if eleccion.tipo == "curso" and eleccion.curso is not None:
            return eleccion.curso, eleccion
        if eleccion.tipo == "si" and len(cursos) == 1:
            return cursos[0], eleccion
    return _curso_en_textos(t.textos, t.catalog), eleccion


def _tipo_adjunto(batch: list[InboundMessage]) -> str:
    """Nombre del tipo para la frase "Recibí tu {tipo}". Un tipo no soportado se nombra "mensaje" (nunca "archivo")."""
    for msg in reversed(batch):
        if msg.kind in TIPOS_ADJUNTO:
            return TIPOS_ADJUNTO[msg.kind]
    return "mensaje"


def _lista_cursos(fr: Frases, cursos: Sequence[CourseSheet]) -> str:
    return "\n".join(fr.texto("item_curso", numero=i, nombre=c.name) for i, c in enumerate(cursos, start=1))


def _puede(t: _Turno, curso: CourseSheet | None) -> bool:
    return pilot_allows(t.now_utc, curso.course_id if curso is not None else None, t.settings)


def _responder(t: _Turno, cuerpo: str) -> Decision:
    return Decision((OutboundText(t.chat_id, _unir(t.lead, cuerpo), t.responder_a),), t.st)


def _avisar_fuera(t: _Turno) -> Decision:
    """Fuera de horario sin piloto: solo cuándo responde un asesor. No abre caso."""
    return _responder(t, t.fr.texto("traspaso_fuera_horario", cuando=_cuando(t)))


def _traspaso(t: _Turno, motivo: str, curso: CourseSheet | None, resumen_texto: str) -> Decision:
    t.st.handoff_open = True
    t.st.unknown_count = 0
    t.st.awaiting_course = False
    texto = OutboundText(t.chat_id, _unir(t.lead, _texto_traspaso(t)), t.responder_a)
    caso = Handoff(t.chat_id, motivo, _resumen_caso(motivo, curso, resumen_texto, t.datos))
    return Decision((texto, caso), t.st)


def _pedir_curso(t: _Turno, *, material: str | None = None, repregunta: bool = False) -> Decision:
    cursos = t.catalog.approved_courses()
    if not cursos:
        return _traspaso(t, "sin_fichas_aprobadas", None, t.resumen)
    lista = _lista_cursos(t.fr, cursos)
    if repregunta:
        cuerpo = t.fr.texto("repreguntar_curso", lista=lista)
    elif material is not None:
        cuerpo = t.fr.texto("pedir_curso_material", material=material, lista=lista)
    else:
        cuerpo = t.fr.texto("pedir_curso", lista=lista)
    t.st.awaiting_course = True
    return _responder(t, cuerpo)


def _texto_curso(t: _Turno, curso: CourseSheet) -> str:
    """Ficha del curso y sus promociones vigentes. Solo cifras de la ficha."""
    valores: dict[str, Any] = {"nombre": curso.name}
    valores.update({clave: curso.facts[clave] for clave in FICHA_CLAVES})
    partes = [t.fr.texto("info_curso", **valores)]
    partes += [t.fr.texto("promocion", texto=promo.text) for promo in active_promotions(curso, t.now_utc)]
    return "\n".join(partes)


def _material(t: _Turno, curso: CourseSheet, rol: str, *, con_texto: bool) -> tuple[list[Action], list[Handoff]]:
    """Brochure o video del curso. Si la ficha no tiene la clave, el bot promete el envío y abre un caso."""
    activo = curso.assets.get(rol)
    if not activo:
        aviso = OutboundText(t.chat_id, t.fr.texto("material_faltante", material=rol), t.responder_a)
        caso = Handoff(t.chat_id, "material_faltante", f"Falta el {rol} de {curso.name} en la ficha; un asesor debe enviarlo.")
        return [aviso], [caso]
    acciones: list[Action] = []
    if con_texto:
        clave = "envio_brochure" if rol == "brochure" else "envio_video"
        acciones.append(OutboundText(t.chat_id, t.fr.texto(clave, nombre=curso.name), t.responder_a))
    caption = t.fr.texto("caption_brochure" if rol == "brochure" else "caption_video", nombre=curso.name)
    acciones.append(OutboundFile(t.chat_id, activo, caption=caption, reply_to=t.responder_a))
    return acciones, []


def _responder_info(t: _Turno) -> Decision:
    if not t.catalog.approved_courses():
        return _traspaso(t, "sin_fichas_aprobadas", None, t.resumen)
    if not t.puede:
        return _avisar_fuera(t)
    t.st.unknown_count = 0
    curso = t.catalog.approved_by_id(t.st.course_id)
    if curso is None:
        return _pedir_curso(t)
    t.st.awaiting_course = False
    acciones: list[Action] = [OutboundText(t.chat_id, _unir(t.lead, _texto_curso(t, curso)), t.responder_a)]
    casos: list[Handoff] = []
    extra, pendientes = _material(t, curso, "brochure", con_texto=False)
    acciones += extra
    casos += pendientes
    if any(VIDEO_RE.search(normalize(texto)) for texto in t.textos):
        extra, pendientes = _material(t, curso, "video", con_texto=False)
        acciones += extra
        casos += pendientes
    return Decision(tuple(acciones) + tuple(casos), t.st)


def _solo_adjuntos(t: _Turno, batch: list[InboundMessage]) -> Decision:
    tipo = _tipo_adjunto(batch)
    t.st.unknown_count += len(batch)  # cada adjunto sin texto cuenta como mensaje no entendido
    if t.st.unknown_count >= 2:
        curso = t.catalog.approved_by_id(t.st.course_id)
        return _traspaso(t, "media_repetida", curso, f"Adjuntos sin texto ({tipo})")
    return _responder(t, t.fr.texto("adjunto", tipo=tipo))


def _analizar(fallback: Fallback | None, texto: str, curso: CourseSheet | None) -> _Analisis:
    if fallback is None:
        return _Analisis(None, False, None)
    analizar = getattr(fallback, "analizar", None)
    if callable(analizar):
        resultado = analizar(texto, curso)
        return _Analisis(resultado.intencion, bool(resultado.confiable), resultado.respuesta)
    respuesta = fallback.answer(texto, curso)  # fallback sin análisis: solo cuenta la respuesta
    return _Analisis(getattr(respuesta, "intent", None), False, respuesta)


def _no_entendido(t: _Turno, *, aclaracion_lista: bool) -> Decision:
    curso = t.catalog.approved_by_id(t.st.course_id)
    texto = " ".join(t.textos)
    an = _analizar(t.fallback, texto, curso)
    if an.confiable and an.intencion in INTENCION_TRASPASO:
        return _traspaso(t, INTENCION_TRASPASO[an.intencion], curso, texto[:200])
    if an.confiable and an.intencion in MATERIALES:
        if curso is None:
            return _pedir_curso(t, material=an.intencion)
        t.st.unknown_count = 0
        t.st.awaiting_course = False
        acciones, casos = _material(t, curso, an.intencion, con_texto=True)
        return Decision(tuple(acciones) + tuple(casos), t.st)
    if an.confiable and an.intencion in INTENCIONES_DEL_CURSO and curso is None:
        return _pedir_curso(t)
    if an.respuesta is not None and an.respuesta.body.strip():
        t.st.unknown_count = 0
        return _responder(t, an.respuesta.body.strip())
    t.st.unknown_count += len(t.textos)  # cada mensaje no entendido cuenta, aunque lleguen en el mismo lote
    if t.st.unknown_count >= 2:
        return _traspaso(t, "sin_respuesta", curso, texto[:200])
    if aclaracion_lista:
        return _pedir_curso(t, repregunta=True)
    return _responder(t, t.fr.texto("aclaracion"))


def decide(
    batch: list[InboundMessage],
    state: ChatState,
    catalog: Catalog,
    now_utc: datetime,
    settings: Settings,
    fallback: Fallback | None = None,
    frases: Frases | None = None,
) -> Decision:
    if not batch:
        raise ValueError("el lote no tiene mensajes")
    chat_id = state.chat_id
    if any(m.chat_id != chat_id for m in batch):
        raise ValueError("el lote mezcla mensajes de varios chats")
    if any(m.received_at.tzinfo is None for m in batch):
        raise ValueError("received_at debe tener zona horaria")

    fr = frases if frases is not None else frases_por_defecto()
    ahora = lima_now(now_utc)
    st = replace(state)
    anterior = state.last_inbound_at
    st.last_inbound_at = max([m.received_at for m in batch] + ([anterior] if anterior else []))

    if state.bot_paused:
        return Decision((), st)

    # Sticker y reacción: se guardan y no reciben respuesta. Solo cuentan como actividad del cliente (arriba).
    batch = [m for m in batch if m.kind not in SIN_RESPUESTA]
    if not batch:
        return Decision((), st)

    ultimo = batch[-1]
    responder_a = ultimo.external_id
    textos = [m.text.strip() for m in batch if m.text and m.text.strip()]
    resumen = (textos[-1] if textos else ultimo.kind.value)[:200]

    if state.handoff_open:
        caso = Handoff(chat_id, "mensaje_con_caso_abierto", f"Nuevo mensaje con caso abierto: {resumen}")
        return Decision((caso,), st)

    # Mensajes viejos (p. ej. pendientes tras un corte, o de cuando el bot estaba en off): no se responden.
    # Un solo caso por chat; el asesor los revisa y devuelve el chat al bot.
    viejos = mensajes_caducados(batch, now_utc, settings)
    if viejos:
        st.handoff_open = True
        return Decision((Handoff(chat_id, "mensaje_antiguo", _resumen_antiguos(viejos, settings)),), st)

    # ASSUMPTION (SUPUESTOS #29): tras session_gap_minutes sin mensajes del cliente, el siguiente vuelve a saludar.
    nueva_sesion = anterior is None or (now_utc - anterior) >= timedelta(minutes=settings.session_gap_minutes)
    lead = _saludo_inicial(ahora, settings, fr) if nueva_sesion else ""
    t = _Turno(
        st=st, catalog=catalog, settings=settings, fr=fr, fallback=fallback, chat_id=chat_id,
        responder_a=responder_a, lead=lead, ahora=ahora, now_utc=now_utc, textos=textos,
        resumen=resumen, datos=_datos_del_lote(textos, ahora),
    )

    motivo = _motivo_traspaso(textos)
    if motivo is not None:
        return _traspaso(t, motivo, catalog.approved_by_id(st.course_id), resumen)

    elegido, eleccion = _elegir_curso(t, batch)
    if elegido is not None:
        st.course_id = elegido.course_id
    t.puede = _puede(t, catalog.approved_by_id(st.course_id))

    if st.awaiting_course and elegido is None and eleccion is not None and eleccion.tipo in ("no", "despues"):
        st.awaiting_course = False
        if not t.puede:
            return _avisar_fuera(t)
        return _responder(t, fr.texto("no_gracias" if eleccion.tipo == "no" else "despues"))

    pide_info = elegido is not None or any(INFO_RE.search(normalize(texto)) for texto in textos)
    if pide_info:
        return _responder_info(t)
    if not t.puede:
        return _avisar_fuera(t)
    if not textos:
        return _solo_adjuntos(t, batch)

    normas = [normalize(texto) for texto in textos]
    if any(SALUDO_RE.search(n) for n in normas):
        st.unknown_count = 0
        return _responder(t, fr.texto("menu"))
    if any(GRACIAS_RE.search(n) for n in normas):
        st.unknown_count = 0
        return _responder(t, fr.texto("gracias"))
    return _no_entendido(t, aclaracion_lista=st.awaiting_course)
