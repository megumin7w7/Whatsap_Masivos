"""Reporte de la mañana (fase 5): cifras exactas sobre una base sembrada y filtro por días de Lima."""

from __future__ import annotations

from datetime import date, datetime, timedelta, timezone

import pytest

from chatbot.contracts import Handoff, OutboundText
from chatbot.ops import consultas
from chatbot.ops.reportes import escribir, generar, main, markdown
from chatbot.ops.shadow import ColaSombra
from chatbot.store import Store

from fakes import make_catalog
from ops.ayudas import LUNES_10_LIMA, ajustes, lote, recibir

A, B, C, D, E, F = (f"5199900000{n}" for n in range(1, 7))
DIA = LUNES_10_LIMA  # 2026-12-21 10:00 Lima
DIA_ANTERIOR = DIA - timedelta(days=1)  # fuera del periodo
HOY = date(2026, 12, 21)


def _sembrar(tmp_path):
    settings = ajustes(tmp_path)
    store = Store(settings.db_path)
    # A: pregunta por el curso de Excel; recibe ficha y brochure, pero un envío de texto falla.
    a1 = recibir(store, "a1", A, "info excel", at=DIA)
    lote(store, A, [a1], ahora=DIA, outcome="respuesta", textos=("Ficha de Excel",), archivos=("brochure-excel",), curso="excel-basico")
    texto_a = next(f for f in store.outbox_rows() if f["chat_id"] == A and f["kind"] == "text")
    store.mark_failed(texto_a["id"], "red caída (simulado)")
    # B: pide asesor.
    b1 = recibir(store, "b1", B, "quiero hablar con un asesor", at=DIA)
    lote(store, B, [b1], ahora=DIA, outcome="handoff", textos=("Te comunico con un asesor",),
         casos=(Handoff(B, "pidio_asesor", "Motivo: pidio_asesor"),))
    # C: no entendido dos veces seguidas: la segunda pasa a asesor.
    c1 = recibir(store, "c1", C, "blablabla", at=DIA)
    lote(store, C, [c1], ahora=DIA, outcome="respuesta", textos=(consultas.marcas_no_entendido()[0],))
    minuto_5 = DIA + timedelta(minutes=5)
    c2 = recibir(store, "c2", C, "Otra cosa rara", at=minuto_5)
    lote(store, C, [c2], ahora=minuto_5, outcome="handoff", textos=("Te comunico con un asesor",),
         casos=(Handoff(C, "sin_respuesta", "Dos mensajes sin entender"),))
    # D: chat en pausa (un asesor lo tomó): el bot calla.
    d1 = recibir(store, "d1", D, "hola", at=DIA)
    lote(store, D, [d1], ahora=DIA, outcome="silencio", pausado=True)
    # E: llegó y nunca se procesó.
    recibir(store, "e1", E, "hola?", at=DIA)
    # F: fuera del periodo, no debe contar.
    f1 = recibir(store, "f1", F, "info", at=DIA_ANTERIOR)
    lote(store, F, [f1], ahora=DIA_ANTERIOR, outcome="respuesta", textos=("Ficha",))
    store.close()
    return settings


def test_generar_cuenta_cada_medida_del_periodo(tmp_path):
    settings = _sembrar(tmp_path)
    reporte = generar(settings.db_path, HOY, HOY, catalogo=make_catalog(), ahora=datetime(2026, 12, 21, 13, tzinfo=timezone.utc))
    assert reporte.conversaciones == 5  # A-E; F queda fuera
    assert reporte.mensajes == 6
    assert reporte.sin_procesar == 1  # E
    assert reporte.silencio == 1  # D
    assert reporte.sin_respuesta == 2
    assert reporte.casos_por_motivo == (("pidio_asesor", 1), ("sin_respuesta", 1))
    assert reporte.casos == 2
    assert len(reporte.fallidos) == 1 and reporte.fallidos[0][1] == "***0001"  # chat enmascarado
    assert "red caída" in reporte.fallidos[0][3]
    assert reporte.no_entendidos == 2
    assert dict(reporte.frecuentes) == {"blablabla": 1, "otra cosa rara": 1}
    assert dict(reporte.por_curso) == {"(sin curso)": 4, "Excel básico": 1}


def test_markdown_en_espanol_y_escritura_en_runs(tmp_path):
    settings = _sembrar(tmp_path)
    reporte = generar(settings.db_path, HOY, HOY, catalogo=make_catalog())
    texto = markdown(reporte)
    for esperado in (
        "# Reporte del chatbot: 2026-12-21 a 2026-12-21",
        "| Mensajes que no se entendieron | 2 |",
        "## Casos a asesor por motivo",
        "## Envíos fallidos",
        "## Mensajes que no se entendieron (los más frecuentes)",
        "## Conversaciones por curso",
        "Excel básico",
    ):
        assert esperado in texto
    assert "## Modo sombra" not in texto  # sin sugerencias no hay sección
    destino = escribir(reporte, tmp_path / "runs")
    assert destino.name == "reporte-2026-12-21_a_2026-12-21.md" and destino.read_text(encoding="utf-8") == texto


def test_el_periodo_usa_dias_de_lima(tmp_path):
    settings = _sembrar(tmp_path)
    # El mensaje de F cae el 20 de diciembre (hora de Lima): fuera del 21.
    reporte_anterior = generar(settings.db_path, HOY - timedelta(days=1), HOY - timedelta(days=1))
    assert reporte_anterior.conversaciones == 1 and reporte_anterior.mensajes == 1
    rango = generar(settings.db_path, HOY - timedelta(days=1), HOY)
    assert rango.conversaciones == 6


def test_desde_mayor_que_hasta_se_rechaza(tmp_path):
    settings = _sembrar(tmp_path)
    with pytest.raises(ValueError):
        generar(settings.db_path, HOY, HOY - timedelta(days=1))


def test_seccion_sombra_aparece_con_sugerencias(tmp_path):
    settings = _sembrar(tmp_path)
    cola = ColaSombra(settings)
    sugerencia = cola.registrar_texto(OutboundText(A, "Propuesta", None), creado=DIA)
    cola.descartar(sugerencia)
    reporte = generar(settings.db_path, HOY, HOY, catalogo=make_catalog())
    assert reporte.sombra.descartadas == 1
    assert "## Modo sombra" in markdown(reporte)


def test_cli_escribe_el_reporte(tmp_path, capsys):
    settings = _sembrar(tmp_path)
    assert main(["--db", settings.db_path, "--desde", "2026-12-21", "--hasta", "2026-12-21"]) == 0
    salida = capsys.readouterr().out
    assert "Reporte escrito en" in salida and "Conversaciones: 5" in salida
    assert (tmp_path / "runs" / "reporte-2026-12-21_a_2026-12-21.md").exists()
    assert main(["--db", str(tmp_path / "no_existe.db"), "--desde", "2026-12-21", "--hasta", "2026-12-21"]) == 1
