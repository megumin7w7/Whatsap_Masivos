"""Validador de cifras: revisa una respuesta antes de enviarla al cliente.

ASSUMPTION: la comparación se hace solo contra la ficha aprobada del curso y sus
promociones. Una ficha con approved=False cuenta como "sin ficha".

Normalización (explícita; también está en docs/FASE2.md):
- minúsculas y sin tildes;
- "S/ 250", "S/250" y "s/. 250" son lo mismo: "s/250";
- "250.00" y "250" son iguales; "250,5" y "250.5" son iguales;
- "1,000" y "1.000" son 1000 (grupos de tres dígitos);
- "7:00 pm" y "19:00" son la misma hora;
- "15 de enero de 2027", "15/01/2027", "15-01-2027" y "2027-01-15" son la misma fecha;
  una fecha sin año ("15 de enero") coincide con cualquier año de la ficha;
- un marcador de lista (dígito del 1 al 9 seguido de "." o ")" al inicio de línea) no cuenta.

Qué se revisa:
- montos (S/, soles, $, US$, USD, €, euros, dólares): la moneda también debe coincidir;
- porcentajes, fechas, horas y duraciones (meses, semanas, horas, clases...): se comparan por tipo;
- cantidades: un número seguido de cupos, cuotas, personas o alumnos se compara con la ficha;
- cualquier otro número: debe aparecer en la ficha o en las promociones.

Cifras en palabras (de cero a millón, en español) se revisan igual que las cifras con dígitos.
Los artículos "un", "una" y "uno" no son cifras ("un mes", "una hora"); solo cuentan "un millón"
y "un mil". Toda cifra que no esté en la ficha se bloquea.

Limitaciones conocidas: "una cuota" o "un cupo" (artículo más sustantivo) no se revisan. Las cifras
seguidas de otros sustantivos ("250 pagos") solo se comparan con los números de la ficha.
"""

from __future__ import annotations

import re
import unicodedata
from datetime import date

from chatbot.contracts import CourseSheet

Hallazgo = tuple[str, object, str]  # (tipo, valor normalizado, texto original)

MESES = {
    "enero": 1, "febrero": 2, "marzo": 3, "abril": 4, "mayo": 5, "junio": 6,
    "julio": 7, "agosto": 8, "setiembre": 9, "septiembre": 9, "octubre": 10,
    "noviembre": 11, "diciembre": 12,
}

UNIDADES_DURACION = {
    "mes": "mes", "meses": "mes", "semana": "semana", "semanas": "semana",
    "dia": "dia", "dias": "dia", "hora": "hora", "horas": "hora",
    "clase": "clase", "clases": "clase", "sesion": "sesion", "sesiones": "sesion",
    "ano": "ano", "anos": "ano", "modulo": "modulo", "modulos": "modulo",
}

PALABRAS_NUMERO = {
    "cero": 0, "un": 1, "uno": 1, "una": 1, "dos": 2, "tres": 3, "cuatro": 4,
    "cinco": 5, "seis": 6, "siete": 7, "ocho": 8, "nueve": 9, "diez": 10,
    "once": 11, "doce": 12, "trece": 13, "catorce": 14, "quince": 15,
    "dieciseis": 16, "diecisiete": 17, "dieciocho": 18, "diecinueve": 19,
    "veinte": 20, "veintiun": 21, "veintiuno": 21, "veintidos": 22,
    "veintitres": 23, "veinticuatro": 24, "veinticinco": 25, "veintiseis": 26,
    "veintisiete": 27, "veintiocho": 28, "veintinueve": 29, "treinta": 30,
    "cuarenta": 40, "cincuenta": 50, "sesenta": 60, "setenta": 70, "ochenta": 80,
    "noventa": 90, "cien": 100, "ciento": 100, "doscientos": 200, "doscientas": 200,
    "trescientos": 300, "trescientas": 300, "cuatrocientos": 400, "cuatrocientas": 400,
    "quinientos": 500, "quinientas": 500, "seiscientos": 600, "seiscientas": 600,
    "setecientos": 700, "setecientas": 700, "ochocientos": 800, "ochocientas": 800,
    "novecientos": 900, "novecientas": 900, "mil": 1000, "millon": 1_000_000, "millones": 1_000_000,
    "veintiuna": 21,
}
# Artículos: "un", "una" y "uno" no son cifras. Solo cuentan dentro de "un mil" y "un millón".
ARTICULOS = frozenset({"un", "una", "uno"})
MINUTOS_FRACCION = {"media": 30, "cuarto": 15}  # "siete y media de la noche"
# Sustantivos de cantidad -> nombre canónico. Un número antes de ellos se compara con la ficha.
CANTIDADES = {
    "cupo": "cupo", "cupos": "cupo", "plaza": "cupo", "plazas": "cupo", "vacante": "cupo", "vacantes": "cupo",
    "cuota": "cuota", "cuotas": "cuota",
    "persona": "persona", "personas": "persona", "alumno": "persona", "alumnos": "persona",
    "alumna": "persona", "alumnas": "persona", "estudiante": "persona", "estudiantes": "persona",
}
# Token de moneda (ya normalizado) -> código ISO. "s/" y los soles son PEN; el resto, USD o EUR.
MONEDAS = {
    "s/": "PEN", "sol": "PEN", "soles": "PEN",
    "usd": "USD", "us$": "USD", "$": "USD", "dolar": "USD", "dolares": "USD",
    "eur": "EUR", "euro": "EUR", "euros": "EUR", "€": "EUR",
}

_NUM = r"\d+(?:[.,]\d+)*"
_NUM_SUELTO = re.compile(r"(?<![\w.,])\d+(?:[.,]\d+)*")
_MARCADOR_LISTA = re.compile(r"^\s*[1-9][.)](?=\s|$)")
_UNIDADES_RE = "|".join(sorted(UNIDADES_DURACION, key=len, reverse=True))
_MESES_RE = "|".join(sorted(MESES, key=len, reverse=True))
_PALABRAS_RE = "|".join(sorted(PALABRAS_NUMERO, key=len, reverse=True))

_RE_FECHA_ISO = re.compile(r"(?<!\d)(\d{4})-(\d{1,2})-(\d{1,2})(?!\d)")
_RE_FECHA_TEXTO = re.compile(
    r"(?<!\w)(\d{1,2}) de (" + _MESES_RE + r")(?: (?:de|del) (\d{4}))?(?!\w)"
)
_RE_FECHA_BARRA = re.compile(r"(?<![\d.,/])(\d{1,2})/(\d{1,2})(?:/(\d{4}|\d{2}))?(?![\d/])")
_RE_FECHA_GUION = re.compile(r"(?<![\d.,-])(\d{1,2})-(\d{1,2})-(\d{4}|\d{2})(?![\d-])")
_RE_HORA_AMPM = re.compile(r"(?<![\d.,:])(\d{1,2})(?::(\d{2}))? ?(am|pm|a\.m\.?|p\.m\.?)(?![a-z])")
_RE_HORA_PERIODO = re.compile(
    r"(?<![\d.,:])(\d{1,2})(?::(\d{2}))? (?:de la|de las|en la) (manana|tarde|noche|madrugada)(?![a-z])"
)
_RE_HORA_24 = re.compile(r"(?<![\d.,:/])(\d{1,2}):(\d{2})(?!\d)")
_RE_MONEDA_PREFIJO = re.compile(r"(?<![a-z0-9])(s/|us\$|usd ?|eur ?|\$|€) ?(" + _NUM + ")")
_RE_MONEDA_SUFIJO = re.compile(
    r"(?<![\w.,])(" + _NUM + r") ?(?:nuevos? )?(soles?|sol|dolares?|dolar|usd|us\$|\$|euros?|euro|eur|€)(?![a-z])"
)
_SUSTANTIVOS_CANTIDAD = "|".join(sorted(CANTIDADES, key=len, reverse=True))
_RE_CANTIDAD = re.compile(r"(?<![\w.,])(" + _NUM + r") ?(" + _SUSTANTIVOS_CANTIDAD + r")(?![a-z])")
_RE_PORCENTAJE = re.compile(r"(?<![\w.,])(" + _NUM + r") ?(%|por ?ciento)")
_RE_DURACION = re.compile(r"(?<![\w.,])(" + _NUM + r") ?(" + _UNIDADES_RE + r")(?![a-z])")

_DECENAS_RE = "treinta|cuarenta|cincuenta|sesenta|setenta|ochenta|noventa"
_UNIDADES_PALABRAS_RE = "uno|una|un|dos|tres|cuatro|cinco|seis|siete|ocho|nueve"
# Una cifra en palabras es una o más palabras numéricas. " y " solo une una decena con una unidad.
_TOKEN_PALABRA = (
    r"(?:(?:" + _DECENAS_RE + r") y (?:" + _UNIDADES_PALABRAS_RE + r")(?![a-z])|" + _PALABRAS_RE + r")"
)
_RE_PALABRAS = re.compile(r"(?<![a-z])" + _TOKEN_PALABRA + r"(?: " + _TOKEN_PALABRA + r")*(?![a-z])")
_COLA_FECHA = re.compile(r" de (" + _MESES_RE + r")(?: (?:de|del) (\d{4}))?(?![a-z])")
_COLA_HORA = re.compile(r"(?: y (media|cuarto))? (?:de la|de las|en la) (manana|tarde|noche|madrugada)(?![a-z])")
_COLA_AMPM = re.compile(r" (am|pm|a\.m\.|p\.m\.)(?![a-z])")
_COLA_MONEDA = re.compile(r" ?(?:nuevos? )?(soles?|sol|dolares?|dolar|usd|euros?|euro|eur|€)(?![a-z])")
_COLA_PORCENTAJE = re.compile(r" ?(?:%|por ?ciento)")
_COLA_DURACION = re.compile(r" ?(" + _UNIDADES_RE + r")(?![a-z])")
_COLA_CANTIDAD = re.compile(r" ?(" + _SUSTANTIVOS_CANTIDAD + r")(?![a-z])")

_ETIQUETAS = {
    "fecha": "Fecha", "hora": "Hora", "moneda": "Monto",
    "porcentaje": "Porcentaje", "duracion": "Duración", "cantidad": "Cantidad", "numero": "Cifra",
}


def normalizar(texto: str) -> str:
    """Minúsculas, sin tildes, y 'S/ 250' pasa a 's/250'."""
    base = unicodedata.normalize("NFKD", texto.lower())
    base = "".join(c for c in base if not unicodedata.combining(c))
    base = re.sub(r"(?<![a-z0-9])s/\.?\s*(?=\d)", "s/", base)
    return re.sub(r"\s+", " ", base).strip()


def numero_normalizado(token: str) -> str:
    """'250.00' -> '250'; '250,5' -> '250.5'; '1,000' y '1.000' -> '1000'."""
    t = token.strip()
    if re.fullmatch(r"\d{1,3}(?:[.,]\d{3})+", t):
        t = re.sub(r"[.,]", "", t)
    else:
        t = t.replace(",", ".")
    entero, _, decimales = t.partition(".")
    decimales = decimales.rstrip("0")
    entero = entero.lstrip("0") or "0"
    return entero + (f".{decimales}" if decimales else "")


def _fecha(anio: int | None, mes: int, dia: int) -> tuple[int | None, int, int] | None:
    if not (1 <= mes <= 12 and 1 <= dia <= 31):
        return None
    return (anio, mes, dia)


def _anio(texto: str | None) -> int | None:
    if not texto:
        return None
    anio = int(texto)
    return anio + 2000 if len(texto) == 2 else anio


def _hora(h: int, minuto: int) -> str | None:
    if not (0 <= h <= 23 and 0 <= minuto <= 59):
        return None
    return f"{h:02d}:{minuto:02d}"


def _conv_fecha_iso(m: re.Match) -> tuple[str, object] | None:
    f = _fecha(int(m.group(1)), int(m.group(2)), int(m.group(3)))
    return ("fecha", f) if f else None


def _conv_fecha_texto(m: re.Match) -> tuple[str, object] | None:
    f = _fecha(_anio(m.group(3)), MESES[m.group(2)], int(m.group(1)))
    return ("fecha", f) if f else None


def _conv_fecha_barra(m: re.Match) -> tuple[str, object] | None:
    f = _fecha(_anio(m.group(3)), int(m.group(2)), int(m.group(1)))
    return ("fecha", f) if f else None


def _conv_fecha_guion(m: re.Match) -> tuple[str, object] | None:
    f = _fecha(_anio(m.group(3)), int(m.group(2)), int(m.group(1)))
    return ("fecha", f) if f else None


def _conv_hora_ampm(m: re.Match) -> tuple[str, object] | None:
    h, minuto = int(m.group(1)), int(m.group(2) or 0)
    if not 1 <= h <= 12:
        return None
    h24 = h % 12 + (12 if m.group(3).startswith("p") else 0)
    hora = _hora(h24, minuto)
    return ("hora", hora) if hora else None


def _conv_hora_periodo(m: re.Match) -> tuple[str, object] | None:
    h, minuto, periodo = int(m.group(1)), int(m.group(2) or 0), m.group(3)
    if not 1 <= h <= 12:
        return None
    h24 = h % 12 + (12 if periodo in ("tarde", "noche") else 0)
    hora = _hora(h24, minuto)
    return ("hora", hora) if hora else None


def _conv_hora_24(m: re.Match) -> tuple[str, object] | None:
    hora = _hora(int(m.group(1)), int(m.group(2)))
    return ("hora", hora) if hora else None


def _codigo_moneda(token: str) -> str:
    return MONEDAS[token.strip()]


def _conv_moneda_prefijo(m: re.Match) -> tuple[str, object]:
    return ("moneda", (_codigo_moneda(m.group(1)), numero_normalizado(m.group(2))))


def _conv_moneda_sufijo(m: re.Match) -> tuple[str, object]:
    return ("moneda", (_codigo_moneda(m.group(2)), numero_normalizado(m.group(1))))


def _conv_cantidad(m: re.Match) -> tuple[str, object]:
    return ("cantidad", (numero_normalizado(m.group(1)), CANTIDADES[m.group(2)]))


def _conv_porcentaje(m: re.Match) -> tuple[str, object]:
    return ("porcentaje", numero_normalizado(m.group(1)))


def _conv_duracion(m: re.Match) -> tuple[str, object]:
    return ("duracion", (numero_normalizado(m.group(1)), UNIDADES_DURACION[m.group(2)]))


def _sustituir(patron: re.Pattern, texto: str, salida: list[Hallazgo], convertir) -> str:
    """Registra cada coincidencia válida y la borra del texto (con espacios)."""

    def reemplazo(m: re.Match) -> str:
        hallazgo = convertir(m)
        if hallazgo is None:
            return m.group(0)
        tipo, valor = hallazgo
        salida.append((tipo, valor, m.group(0)))
        return " " * len(m.group(0))

    return patron.sub(reemplazo, texto)


def _valor_palabras(palabras: list[str]) -> int:
    """'novecientos noventa y nueve' -> 999; 'veinte mil' -> 20000; 'dos millones trescientos mil' -> 2300000."""
    total = bloque = actual = 0  # total: millones cerrados; bloque: miles cerrados dentro del millón actual
    for p in palabras:
        if p == "y":
            continue
        if p == "mil":
            bloque += (actual or 1) * 1000
            actual = 0
        elif p in ("millon", "millones"):
            total += ((bloque + actual) or 1) * 1_000_000
            bloque = actual = 0
        else:
            actual += PALABRAS_NUMERO[p]
    return total + bloque + actual


def _hora_de_palabras(valor: int, minuto: int, pm: bool) -> str | None:
    if not 1 <= valor <= 12:
        return None
    return _hora(valor % 12 + (12 if pm else 0), minuto)


def _cola_palabras(valor: int, resto: str) -> tuple[str, object, int] | None:
    """Unidad que sigue a una cifra en palabras: (tipo, valor tipado, largo de la unidad) o None."""
    cola = _COLA_FECHA.match(resto)
    if cola and 1 <= valor <= 31:
        return "fecha", _fecha(_anio(cola.group(2)), MESES[cola.group(1)], valor), cola.end()
    cola = _COLA_HORA.match(resto)
    if cola:  # "siete de la noche", "siete y media de la tarde"
        hora = _hora_de_palabras(valor, MINUTOS_FRACCION.get(cola.group(1) or "", 0), cola.group(2) in ("tarde", "noche"))
        if hora:
            return "hora", hora, cola.end()
    cola = _COLA_AMPM.match(resto)
    if cola:  # "siete pm"
        hora = _hora_de_palabras(valor, 0, cola.group(1).startswith("p"))
        if hora:
            return "hora", hora, cola.end()
    cola = _COLA_MONEDA.match(resto)
    if cola:
        return "moneda", (_codigo_moneda(cola.group(1)), str(valor)), cola.end()
    cola = _COLA_PORCENTAJE.match(resto)
    if cola:
        return "porcentaje", str(valor), cola.end()
    cola = _COLA_DURACION.match(resto)
    if cola:
        return "duracion", (str(valor), UNIDADES_DURACION[cola.group(1)]), cola.end()
    cola = _COLA_CANTIDAD.match(resto)
    if cola:
        return "cantidad", (str(valor), CANTIDADES[cola.group(1)]), cola.end()
    return None


def _tipar_palabras(texto: str, salida: list[Hallazgo]) -> str:
    """Cifras escritas en letras: con unidad, tipadas como las de dígitos; sueltas, como tipo 'numero'.

    Los artículos ("un mes", "una hora") no son cifras. "por ciento" no es "ciento" (cien).
    """
    partes: list[str] = []
    pos = 0
    for m in _RE_PALABRAS.finditer(texto):
        if m.start() < pos:
            continue
        palabras = m.group(0).split()
        if all(p in ARTICULOS for p in palabras):
            continue
        if palabras == ["ciento"] and texto[:m.start()].endswith("por "):
            continue
        valor = _valor_palabras(palabras)
        cola = _cola_palabras(valor, texto[m.end():])
        if cola is None:
            tipo, valor_tipado, largo = "numero", str(valor), 0
        else:
            tipo, valor_tipado, largo = cola[0], cola[1], cola[2]
        fin = m.end() + largo
        salida.append((tipo, valor_tipado, texto[m.start():fin]))
        partes.append(texto[pos:m.start()])
        partes.append(" " * (fin - m.start()))
        pos = fin
    partes.append(texto[pos:])
    return "".join(partes)


def _extraer(texto: str) -> tuple[list[Hallazgo], str]:
    """Texto ya normalizado. Devuelve las cifras tipadas y el texto que queda."""
    salida: list[Hallazgo] = []
    texto = _sustituir(_RE_FECHA_ISO, texto, salida, _conv_fecha_iso)
    texto = _sustituir(_RE_FECHA_TEXTO, texto, salida, _conv_fecha_texto)
    texto = _sustituir(_RE_FECHA_BARRA, texto, salida, _conv_fecha_barra)
    texto = _sustituir(_RE_FECHA_GUION, texto, salida, _conv_fecha_guion)
    texto = _sustituir(_RE_HORA_AMPM, texto, salida, _conv_hora_ampm)
    texto = _sustituir(_RE_HORA_PERIODO, texto, salida, _conv_hora_periodo)
    texto = _sustituir(_RE_HORA_24, texto, salida, _conv_hora_24)
    texto = _sustituir(_RE_MONEDA_PREFIJO, texto, salida, _conv_moneda_prefijo)
    texto = _sustituir(_RE_MONEDA_SUFIJO, texto, salida, _conv_moneda_sufijo)
    texto = _sustituir(_RE_PORCENTAJE, texto, salida, _conv_porcentaje)
    texto = _sustituir(_RE_DURACION, texto, salida, _conv_duracion)
    texto = _sustituir(_RE_CANTIDAD, texto, salida, _conv_cantidad)
    texto = _tipar_palabras(texto, salida)
    return salida, texto


def _hallazgos(texto: str, *, con_marcadores: bool) -> list[Hallazgo]:
    """Cifras de un texto con varias líneas. Los números sueltos van como tipo 'numero'."""
    resultado: list[Hallazgo] = []
    for linea in texto.splitlines() or [""]:
        if con_marcadores:
            linea = _MARCADOR_LISTA.sub(" ", linea)
        tipados, resto = _extraer(normalizar(linea))
        resultado.extend(tipados)
        for m in _NUM_SUELTO.finditer(resto):
            resultado.append(("numero", numero_normalizado(m.group(0)), m.group(0)))
    return resultado


def _numeros_de(tipo: str, valor: object) -> set[str]:
    """Números sueltos que afirma un dato tipado: 'doscientos soles' afirma 200, igual que '200 soles'."""
    if tipo in ("numero", "porcentaje"):
        return {str(valor)}
    if tipo == "moneda":
        return {str(valor[1])}  # type: ignore[index]
    if tipo in ("duracion", "cantidad"):
        return {str(valor[0])}  # type: ignore[index]
    if tipo == "fecha":
        anio, _, dia = valor  # type: ignore[misc]
        return {str(dia)} | ({str(anio)} if anio else set())
    return set()


def _datos_ficha(course: CourseSheet) -> tuple[set[str], list[Hallazgo]]:
    """Números y cifras tipadas que la ficha aprobada permite afirmar."""
    textos = [*course.facts.values(), *(p.text for p in course.promotions), course.name, *course.aliases]
    numeros: set[str] = set()
    tipadas: list[Hallazgo] = []
    for texto in textos:
        numeros.update(numero_normalizado(x) for x in _NUM_SUELTO.findall(normalizar(texto)))
        tipadas.extend(_hallazgos(texto, con_marcadores=False))
    for promo in course.promotions:
        if promo.expires_on:
            try:
                fecha = date.fromisoformat(promo.expires_on)
            except ValueError:
                continue
            tipadas.append(("fecha", (fecha.year, fecha.month, fecha.day), promo.expires_on))
            numeros.update({str(fecha.year), str(fecha.month), str(fecha.day)})
    for tipo, valor, _ in tipadas:  # las cifras de la ficha escritas en letras también afirman su número
        numeros.update(_numeros_de(tipo, valor))
    return numeros, tipadas


def _fechas_coinciden(body: tuple, ficha: tuple) -> bool:
    by, bm, bd = body
    fy, fm, fd = ficha
    return bm == fm and bd == fd and (by is None or by == fy)


def _coincide(tipo: str, valor: object, numeros: set[str], tipadas: list[Hallazgo]) -> bool:
    if tipo == "numero":
        return valor in numeros
    for tipo_f, valor_f, _ in tipadas:
        if tipo_f != tipo:
            continue
        if tipo == "fecha":
            if _fechas_coinciden(valor, valor_f):  # type: ignore[arg-type]
                return True
        elif valor == valor_f:
            return True
    return False


def validate_reply(body: str, course: CourseSheet | None) -> list[str]:
    """Violaciones en español. Lista vacía = el cuerpo puede enviarse en cuanto a cifras."""
    ficha = course if (course is not None and course.approved) else None
    numeros, tipadas = _datos_ficha(ficha) if ficha is not None else (set(), [])
    errores: list[str] = []
    for tipo, valor, original in _hallazgos(body, con_marcadores=True):
        if _coincide(tipo, valor, numeros, tipadas):
            continue
        etiqueta = _ETIQUETAS[tipo]
        if ficha is None:
            errores.append(f"{etiqueta} '{original.strip()}': no hay ficha aprobada, no se puede afirmar.")
        else:
            errores.append(
                f"{etiqueta} '{original.strip()}': no coincide con la ficha aprobada ni con sus promociones."
            )
    return list(dict.fromkeys(errores))

