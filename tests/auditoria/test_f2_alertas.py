"""H-07: las claves de apagado y silencio llevan la hora (una alerta nueva por hora, no una por día), y hay
alertas por mensajes de clientes sin procesar más de 10 minutos y por mensajes fallidos.

Antes del arreglo el segundo apagado del día no avisaba (Probe E15) y no había alerta por mensajes sin procesar.
"""

from __future__ import annotations

from contextlib import closing
from datetime import timedelta

from chatbot.ops.alertas import MINUTOS_MENSAJE_PENDIENTE, revisar
from chatbot.ops.base import abrir
from chatbot.ops.guards import APAGADO_ARCHIVO
from chatbot.store import Store
from ops.ayudas import LUNES_10_LIMA, ajustes, lote, recibir

A = "51999000001"
DIA = LUNES_10_LIMA  # lunes 10:00 en Lima, dentro del horario (9:00 a 19:00)
SIN_ENTORNO: dict[str, str] = {}


def _base(tmp_path, *, procesado: bool = True):
    settings = ajustes(tmp_path, mode="live")
    store = Store(settings.db_path)
    mensaje = recibir(store, "a1", A, "hola", at=DIA)
    if procesado:
        lote(store, A, [mensaje], ahora=DIA, outcome="respuesta", textos=())
    return settings, store


def _tipos(encontradas) -> list[str]:
    return sorted(alerta.tipo for alerta in encontradas)


def _revisar(settings, minutos: int):
    return revisar(settings.db_path, settings, ahora=DIA + timedelta(minutes=minutos), environ=SIN_ENTORNO)


def test_el_apagado_vuelve_a_avisar_en_otra_hora_del_mismo_dia(tmp_path):
    settings, store = _base(tmp_path)
    store.close()
    (tmp_path / "runs" / APAGADO_ARCHIVO).write_text("", encoding="utf-8")
    assert _tipos(_revisar(settings, 0)) == ["apagado"]
    assert _revisar(settings, 10) == []  # misma hora: no se repite
    assert _tipos(_revisar(settings, 60)) == ["apagado"]  # otra hora del mismo día: aviso nuevo


def test_el_silencio_avisa_una_vez_por_hora(tmp_path):
    settings, store = _base(tmp_path)
    store.close()
    assert _tipos(_revisar(settings, 180)) == ["silencio"]  # 13:00, tres horas sin mensajes
    assert _revisar(settings, 210) == []  # 13:30, misma hora
    assert _tipos(_revisar(settings, 360)) == ["silencio"]  # 16:00, hora distinta


def test_mensaje_sin_procesar_mas_de_diez_minutos_se_avisa_una_vez(tmp_path):
    assert MINUTOS_MENSAJE_PENDIENTE == 10
    settings, store = _base(tmp_path, procesado=False)
    store.close()
    assert _revisar(settings, 9) == []
    alertas_nuevas = _revisar(settings, 11)
    assert _tipos(alertas_nuevas) == ["mensaje_pendiente"]
    assert "***0001" in alertas_nuevas[0].mensaje  # el chat va enmascarado
    assert _revisar(settings, 30) == []  # no se repite


def test_mensaje_fallido_se_avisa_una_vez(tmp_path):
    settings, store = _base(tmp_path)
    store.close()
    with closing(abrir(settings.db_path)) as conexion:
        conexion.execute("UPDATE messages SET estado = 'fallido' WHERE external_id = ?", ("a1",))
    assert _tipos(_revisar(settings, 60)) == ["mensaje_fallido"]
    assert _revisar(settings, 120) == []


def test_base_sin_la_columna_estado_no_rompe_la_revision(tmp_path):
    settings, store = _base(tmp_path, procesado=False)
    store.close()
    with closing(abrir(settings.db_path)) as conexion:
        conexion.execute("ALTER TABLE messages RENAME COLUMN estado TO estado_anterior")
    assert _revisar(settings, 30) == []  # sin la columna no hay mensajes que revisar, y no falla
