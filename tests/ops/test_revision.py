"""Revisión semanal (fase 6): una fila por conversación con todos sus motivos."""

from __future__ import annotations

from dataclasses import replace
from datetime import date, timedelta

from chatbot.contracts import Handoff, OutboundText
from chatbot.ops import consultas
from chatbot.ops.revision import escribir, main, revisar
from chatbot.ops.shadow import ColaSombra
from chatbot.store import Store

from fakes import FakeUploader, ScriptedFile, ScriptedText
from ops.ayudas import LUNES_10_LIMA, ajustes, lote, recibir

A, B, C, D, E, F = (f"5199900000{n}" for n in range(1, 7))
DIA = LUNES_10_LIMA
HOY = date(2026, 12, 21)
MARCA = consultas.marcas_no_entendido()[0]


def _sembrar(tmp_path):
    settings = ajustes(tmp_path)
    store = Store(settings.db_path)
    a1 = recibir(store, "a1", A, "quiero un asesor", at=DIA)
    lote(store, A, [a1], ahora=DIA, outcome="handoff", textos=("Te comunico",),
         casos=(Handoff(A, "pidio_asesor", "Motivo: pidio_asesor"),))
    # B: no entendido y además un envío que falla.
    b1 = recibir(store, "b1", B, "blablabla", at=DIA)
    lote(store, B, [b1], ahora=DIA, outcome="respuesta", textos=(MARCA,))
    texto_b = next(f for f in store.outbox_rows() if f["chat_id"] == B)
    store.mark_failed(texto_b["id"], "red caída (simulado)")
    # C: una respuesta que el validador de cifras descartó.
    c1 = recibir(store, "c1", C, "precio 260", at=DIA)
    lote(store, C, [c1], ahora=DIA, outcome="handoff", textos=("Te comunico",),
         casos=(Handoff(C, "cifra_no_verificada", "Respuesta descartada: S/ 260"),))
    # D: dos no entendidos seguidos; el segundo pasa a asesor.
    d1 = recibir(store, "d1", D, "rara", at=DIA)
    lote(store, D, [d1], ahora=DIA, outcome="respuesta", textos=(MARCA,))
    minuto_5 = DIA + timedelta(minutes=5)
    d2 = recibir(store, "d2", D, "otra rara", at=minuto_5)
    lote(store, D, [d2], ahora=minuto_5, outcome="handoff", textos=("Te comunico",),
         casos=(Handoff(D, "sin_respuesta", "Dos seguidos"),))
    store.close()

    # E y F: sugerencias del modo sombra que el asesor corrigió y descartó ese día.
    cola = ColaSombra(settings, text_sender=ScriptedText(), file_sender=ScriptedFile(), uploader=FakeUploader(),
                      clock=lambda: DIA)
    id_e = cola.registrar_texto(OutboundText(E, "Precio: S/ 350", None), creado=DIA)
    # Editar envía: solo con CHATBOT_MODE=live (H-04). Se registra en shadow y se corrige en live.
    viva = ColaSombra(replace(settings, mode="live"), text_sender=ScriptedText(), file_sender=ScriptedFile(),
                      uploader=FakeUploader(), clock=lambda: DIA)
    viva.editar(id_e, "Precio: S/ 350 al contado")
    id_f = cola.registrar_texto(OutboundText(F, "Propuesta F", None), creado=DIA)
    cola.descartar(id_f)
    return settings


def test_una_fila_por_conversacion_con_todos_sus_motivos(tmp_path):
    settings = _sembrar(tmp_path)
    casos = revisar(settings.db_path, HOY, HOY, marcas=consultas.marcas_no_entendido())
    assert [c.chat_id for c in casos] == [B, D, A, C, E, F]  # más motivos primero, luego por chat
    motivos = {c.chat_id: c.motivos for c in casos}
    assert len(motivos[B]) == 2
    assert any("no entendido" in linea for linea in motivos[B])
    assert any("Envío fallido" in linea for linea in motivos[B])
    assert len(motivos[D]) == 2
    assert any("pasó a asesor tras no entender" in linea for linea in motivos[D])
    assert any("pidio_asesor" in linea for linea in motivos[A])
    assert any("cifras no verificadas" in linea for linea in motivos[C])
    assert any("corrigió" in linea for linea in motivos[E])
    assert any("descartó" in linea for linea in motivos[F])


def test_escribe_el_markdown_en_runs(tmp_path):
    settings = _sembrar(tmp_path)
    casos = revisar(settings.db_path, HOY, HOY)
    destino = escribir(casos, tmp_path / "runs", HOY, HOY, "2026-12-21 10:00:00")
    assert destino.name == "revision-semanal-2026-12-21.md"
    texto = destino.read_text(encoding="utf-8")
    assert f"## {B} (2 motivo(s))" in texto
    assert "Conversaciones a revisar: 6" in texto


def test_periodo_vacio_no_inventa_casos(tmp_path):
    settings = _sembrar(tmp_path)
    assert revisar(settings.db_path, HOY - timedelta(days=10), HOY - timedelta(days=9)) == []


def test_cli_con_dias_y_hasta(tmp_path, capsys):
    settings = _sembrar(tmp_path)
    assert main(["--db", settings.db_path, "--dias", "1", "--hasta", "2026-12-21"]) == 0
    assert "Conversaciones a revisar: 6" in capsys.readouterr().out
    assert (tmp_path / "runs" / "revision-semanal-2026-12-21.md").exists()
    assert main(["--db", settings.db_path, "--dias", "0"]) == 1
