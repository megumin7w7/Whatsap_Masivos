"""Datos que el cliente menciona: fecha de interés y número de personas.

Funciones puras. Trabajan con el texto normalizado de chatbot.catalog.normalize (sin tildes,
en minúsculas, sin signos). Sirven para el resumen del caso que recibe el asesor; no cambian
lo que el bot responde.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date

from chatbot.catalog import normalize

MESES = {
    "enero": 1, "febrero": 2, "marzo": 3, "abril": 4, "mayo": 5, "junio": 6, "julio": 7,
    "agosto": 8, "setiembre": 9, "septiembre": 9, "octubre": 10, "noviembre": 11, "diciembre": 12,
}
DIAS = {"lunes": (0, "lunes"), "martes": (1, "martes"), "miercoles": (2, "miércoles"),
        "jueves": (3, "jueves"), "viernes": (4, "viernes"), "sabado": (5, "sábado"), "domingo": (6, "domingo")}
_PALABRAS_NUMERO = {
    "uno": 1, "una": 1, "dos": 2, "tres": 3, "cuatro": 4, "cinco": 5, "seis": 6, "siete": 7,
    "ocho": 8, "nueve": 9, "diez": 10, "once": 11, "doce": 12, "quince": 15, "veinte": 20,
}
_N = r"(\d{1,2}|" + "|".join(_PALABRAS_NUMERO) + r")"
_RE_SOMOS = re.compile(r"\b(?:somos|seremos|estamos|vamos a ser)\s+" + _N + r"\b")
_RE_CANTIDAD = re.compile(
    r"\b" + _N + r"\s+(?:personas|alumnos|participantes|estudiantes|integrantes|trabajadores|colaboradores|"
    r"amigos|companeros|chicos|ninos|hermanos)\b"
)
_MESES_RE = "|".join(sorted(MESES, key=len, reverse=True))
_RE_PASADO_MANANA = re.compile(r"\bpasado manana\b")
# "la manana" (por la mañana) no es "mañana" (el día siguiente).
_RE_MANANA = re.compile(r"(?<!la )(?<!de la )(?<!en la )\bmanana\b")
_RE_HOY = re.compile(r"\bhoy\b")
_RE_SEMANA = re.compile(r"\b(?:la )?(?:proxima|otra) semana\b|\bsemana que viene\b|\bla semana que viene\b")
_RE_DIA_SEMANA = re.compile(r"\b(?:el |este |del )?(lunes|martes|miercoles|jueves|viernes|sabado|domingo)\b")
_RE_DIA_MES = re.compile(r"\b(\d{1,2}) de (" + _MESES_RE + r")(?: (?:de |del )?(\d{4}))?\b")
_RE_MES = re.compile(r"\b(" + _MESES_RE + r")\b")


@dataclass(frozen=True)
class FechaInteres:
    etiqueta: str  # forma corta que usa el cliente, por ejemplo "mañana", "enero" o "el lunes"
    fecha: date | None = None  # fecha exacta cuando se puede calcular
    mes: int | None = None  # solo mes, cuando el cliente no dio día
    anio: int | None = None

    def descripcion(self) -> str:
        if self.fecha is not None:
            return f"{self.etiqueta} ({self.fecha.strftime('%d/%m/%Y')})"
        if self.mes is not None and self.anio is not None:
            return f"{self.etiqueta} {self.anio}"
        return self.etiqueta


def _numero(token: str) -> int | None:
    if token.isdigit():
        return int(token)
    return _PALABRAS_NUMERO.get(token)


def extraer_personas(texto: str) -> int | None:
    """Número de personas que el cliente menciona ("somos 3", "somos tres", "3 personas")."""
    norm = normalize(texto)
    for patron in (_RE_SOMOS, _RE_CANTIDAD):
        coincidencia = patron.search(norm)
        if coincidencia:
            valor = _numero(coincidencia.group(1))
            if valor is not None and 1 <= valor <= 50:
                return valor
    return None


def _proximo_dia_de_semana(hoy: date, dia: int) -> date:
    dias = (dia - hoy.weekday()) % 7 or 7  # el próximo, nunca hoy
    return date.fromordinal(hoy.toordinal() + dias)


def _anio_proximo(hoy: date, mes: int) -> int:
    return hoy.year if mes >= hoy.month else hoy.year + 1


def extraer_fecha_interes(texto: str, hoy: date) -> FechaInteres | None:
    """Fecha de interés que el cliente menciona, calculada desde la fecha de hoy en Lima."""
    norm = normalize(texto)
    if _RE_PASADO_MANANA.search(norm):
        return FechaInteres("pasado mañana", date.fromordinal(hoy.toordinal() + 2))
    if _RE_MANANA.search(norm):
        return FechaInteres("mañana", date.fromordinal(hoy.toordinal() + 1))
    if _RE_HOY.search(norm):
        return FechaInteres("hoy", hoy)
    if _RE_SEMANA.search(norm):
        return FechaInteres("la próxima semana")
    coincidencia = _RE_DIA_MES.search(norm)
    if coincidencia:
        mes = MESES[coincidencia.group(2)]
        dia = int(coincidencia.group(1))
        anio = int(coincidencia.group(3)) if coincidencia.group(3) else None
        try:
            if anio is None:
                fecha = date(_anio_proximo(hoy, mes), mes, dia)
                if fecha < hoy:
                    fecha = date(fecha.year + 1, mes, dia)
            else:
                fecha = date(anio, mes, dia)
        except ValueError:
            return None
        return FechaInteres(f"{dia} de {coincidencia.group(2)}", fecha)
    coincidencia = _RE_DIA_SEMANA.search(norm)
    if coincidencia:
        dia, etiqueta = DIAS[coincidencia.group(1)]
        return FechaInteres(f"el {etiqueta}", _proximo_dia_de_semana(hoy, dia))
    coincidencia = _RE_MES.search(norm)
    if coincidencia:
        mes = MESES[coincidencia.group(1)]
        return FechaInteres(coincidencia.group(1), None, mes, _anio_proximo(hoy, mes))
    return None
