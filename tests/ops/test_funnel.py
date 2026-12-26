"""Embudo por anuncio y curso (fase 6): brochure real, casos, inscritos a mano y fuentes del anuncio."""

from __future__ import annotations

from dataclasses import replace
from datetime import timedelta

import pytest

from chatbot.contracts import Handoff, OutboundFile
from chatbot.ops.funnel import desmarcar_inscrito, embudo, main, marcar_inscrito, markdown_embudo
from chatbot.ops.shadow import ColaSombra
from chatbot.store import Store

from fakes import FakeUploader, ScriptedFile, ScriptedText, make_catalog
from ops.ayudas import LUNES_10_LIMA, ajustes, lote, recibir

A, B, C, D = "51999000001", "51999000002", "51999000003", "51999000004"
DIA = LUNES_10_LIMA
DIA_ANTERIOR = DIA - timedelta(days=1)
EXCEL = "Curso de Excel básico"


def _sembrar(tmp_path):
    """A: anuncio de Excel y brochure enviado. B: mismo curso, pidió asesor, brochure pendiente.
    C: sin anuncio, curso de gestión. D: primer mensaje el día anterior (fuera del periodo)."""
    settings = ajustes(tmp_path)
    store = Store(settings.db_path)
    a1 = recibir(store, "a1", A, "info excel", at=DIA, headline=EXCEL)
    lote(store, A, [a1], ahora=DIA, outcome="respuesta", textos=("Ficha",), archivos=("brochure-excel",), curso="excel-basico")
    archivo_a = next(f for f in store.outbox_rows() if f["chat_id"] == A and f["kind"] == "file")
    store.mark_sent(archivo_a["id"], "wa-f-1", DIA)

    b1 = recibir(store, "b1", B, "asesor por favor", at=DIA)
    lote(store, B, [b1], ahora=DIA, outcome="handoff", textos=("Te comunico con un asesor",), archivos=("brochure-excel",),
         curso="excel-basico", casos=(Handoff(B, "pidio_asesor", "Motivo: pidio_asesor"),))

    c1 = recibir(store, "c1", C, "gestión de proyectos", at=DIA)
    lote(store, C, [c1], ahora=DIA, outcome="respuesta", textos=("Ficha",), curso="gestion-proyectos")

    d1 = recibir(store, "d1", D, "info", at=DIA_ANTERIOR, headline=EXCEL)
    lote(store, D, [d1], ahora=DIA_ANTERIOR, outcome="respuesta", textos=("Ficha",), curso="excel-basico")
    store.close()
    return settings


def _aprobar_brochure_de_c(settings):
    """El brochure de C salió de verdad: se registra en sombra y se aprueba con la cola en live (H-04)."""
    cola = ColaSombra(settings, text_sender=ScriptedText(), file_sender=ScriptedFile(), uploader=FakeUploader())
    sugerencia = cola.registrar_archivo(OutboundFile(C, "brochure-gestion", "Brochure", None), creado=DIA)
    viva = ColaSombra(replace(settings, mode="live"), text_sender=ScriptedText(), file_sender=ScriptedFile(),
                      uploader=FakeUploader())
    viva.aprobar(sugerencia)


def _referrals(settings, filas):
    """Anuncios como los guarda el pipeline (Store.record_referral)."""
    store = Store(settings.db_path)
    for chat, titular in filas:
        store.record_referral(chat, titular, None, DIA)
    store.close()


def _filas(settings, **periodo):
    return {(f.anuncio, f.curso): f for f in embudo(settings.db_path, catalogo=make_catalog(), **periodo)}


def test_embudo_con_tabla_referrals_y_brochure_real(tmp_path):
    settings = _sembrar(tmp_path)
    _referrals(settings, [(B, "Campaña Excel")])
    _aprobar_brochure_de_c(settings)
    marcar_inscrito(settings.db_path, A)
    filas = _filas(settings, desde=DIA.date(), hasta=DIA.date())

    # A: sin fila en referrals, así que sirve el titular de messages.
    excel = filas[(EXCEL, "Excel básico")]
    assert (excel.consultas, excel.brochure, excel.casos, excel.inscritos) == (1, 1, 0, 1)
    # B: referrals manda sobre messages. Su brochure quedó pendiente: no cuenta.
    campana = filas[("Campaña Excel", "Excel básico")]
    assert (campana.consultas, campana.brochure, campana.casos, campana.inscritos) == (1, 0, 1, 0)
    # C: sin anuncio; el brochure se aprobó y sí salió.
    gestion = filas[("(sin anuncio)", "Gestión de proyectos")]
    assert (gestion.consultas, gestion.brochure, gestion.casos) == (1, 1, 0)
    assert sum(f.consultas for f in filas.values()) == 3  # D queda fuera del periodo


def test_sin_filas_en_referrals_se_usa_el_titular_de_messages(tmp_path):
    settings = _sembrar(tmp_path)  # la tabla referrals ni siquiera existe todavía
    marcar_inscrito(settings.db_path, A)
    filas = _filas(settings)  # todo el historial
    excel = filas[(EXCEL, "Excel básico")]  # A y D llegaron con ese anuncio
    assert (excel.consultas, excel.brochure, excel.casos, excel.inscritos) == (2, 1, 0, 1)
    sin_anuncio = filas[("(sin anuncio)", "Excel básico")]  # B no trae titular
    assert (sin_anuncio.consultas, sin_anuncio.brochure, sin_anuncio.casos) == (1, 0, 1)
    assert filas[("(sin anuncio)", "Gestión de proyectos")].brochure == 0


def test_brochure_de_la_sombra_no_cuenta_como_enviado(tmp_path):
    settings = _sembrar(tmp_path)
    _referrals(settings, [(B, "Campaña Excel")])
    store = Store(settings.db_path)
    cola = ColaSombra(settings)
    from chatbot.ops.shadow import CapturaSombra

    CapturaSombra(store, cola, clock=lambda: DIA).capturar()  # el brochure de B queda como "sombra-N"
    store.close()
    filas = _filas(settings, desde=DIA.date(), hasta=DIA.date())
    assert filas[("Campaña Excel", "Excel básico")].brochure == 0


def test_marcar_y_desmarcar_inscrito(tmp_path):
    settings = _sembrar(tmp_path)
    assert "marcado como inscrito (curso: excel-basico)" in marcar_inscrito(settings.db_path, A)
    assert "ya estaba marcado" in marcar_inscrito(settings.db_path, A)
    with pytest.raises(ValueError):
        marcar_inscrito(settings.db_path, "51000000000")  # chat sin conversaciones
    assert desmarcar_inscrito(settings.db_path, A) is True
    assert desmarcar_inscrito(settings.db_path, A) is False


def test_markdown_con_total(tmp_path):
    settings = _sembrar(tmp_path)
    marcar_inscrito(settings.db_path, A)
    filas = embudo(settings.db_path, catalogo=make_catalog(), desde=DIA.date(), hasta=DIA.date())
    texto = markdown_embudo(filas, DIA.date(), DIA.date())
    assert "| Anuncio | Curso | Consultas | Brochure enviado | Caso a asesor | Inscritos | Inscritos / consultas |" in texto
    assert "| **Total** |" in texto
    vacio = markdown_embudo([], None, None)
    assert "Sin datos en el periodo" in vacio


def test_cli_marcar_inscrito_y_embudo(tmp_path, capsys):
    settings = _sembrar(tmp_path)
    assert main(["--db", settings.db_path, "marcar-inscrito", A]) == 0
    assert "marcado como inscrito" in capsys.readouterr().out
    assert main(["--db", settings.db_path, "marcar-inscrito", "51000000000"]) == 1
    assert main(["--db", settings.db_path, "--desde", "2026-12-21", "--hasta", "2026-12-21"]) == 0
    assert "# Embudo por anuncio y curso" in capsys.readouterr().out
