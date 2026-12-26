"""Composición de producción (fase 3b): modos off, shadow y live, credenciales, apagado y captura de fondo.

Ninguna prueba llama a Meta. Los remitentes son RemitenteSimulado, que solo registra lo que saldría.
"""

from __future__ import annotations

import asyncio
from pathlib import Path

import pytest

from chatbot import bot as bot_mod
from chatbot.bot import RemitenteSimulado, SubidorSimulado, build_bot
from chatbot.config import RAIZ
from chatbot.ops.shadow import ApagadoActivo, ColaSombra
from fakes import EN_HORARIO_UTC, msg
from integracion.ayudas import CHAT, correr, recibir

CATALOGO_DEMO = RAIZ / "config" / "cursos.demo.json"


def _fijar_reloj(bot) -> None:
    bot.reloj.fijar(EN_HORARIO_UTC)  # lunes 10:00 en Lima, dentro de horario


def test_off_no_decide_ni_envia_nada(ajustes_archivo):
    envio = RemitenteSimulado(None)
    bot = build_bot(ajustes_archivo(mode="off"), text_sender=envio, file_sender=envio, uploader=SubidorSimulado())
    _fijar_reloj(bot)

    async def escenario():
        await bot.start()
        try:
            assert await bot.receive(msg("o1", "hola")), "el mensaje se registra"
            await asyncio.sleep(0.3)
        finally:
            await bot.stop()

    try:
        correr(escenario)
        assert envio.textos == [] and envio.archivos == []
        assert bot.store.outbox_rows() == []
        assert bot.store.handoff_rows() == []
    finally:
        bot.close()


def test_shadow_con_credenciales_registra_las_respuestas_y_no_envia_nada(ajustes_archivo, entorno_meta):
    """Con credenciales de Meta pero sin CHATBOT_MODE=live, nada sale: las respuestas quedan para revisión."""
    cfg = ajustes_archivo(mode="shadow")
    envio = RemitenteSimulado(None)
    bot = build_bot(cfg, text_sender=envio, file_sender=envio, uploader=SubidorSimulado())
    _fijar_reloj(bot)

    async def escenario():
        await bot.start()
        try:
            await recibir(bot, "s1", "hola")
            await recibir(bot, "s2", "quiero info", titular="Excel básico")
        finally:
            await bot.stop()

    try:
        correr(escenario)
        assert envio.textos == [] and envio.archivos == [], "en shadow ningún remitente recibe nada"
        pendientes = ColaSombra(cfg).listar_pendientes()
        assert any(s.tipo == "texto" and "bienvenido" in s.contenido for s in pendientes)
        assert any(s.tipo == "archivo" and s.asset_key == "brochure-excel" for s in pendientes)
        filas = bot.store.outbox_rows()
        assert filas and all(f["status"] == "sent" and f["provider_message_id"].startswith("sombra-") for f in filas)
    finally:
        bot.close()


def test_la_captura_de_fondo_pasa_las_respuestas_a_la_cola_y_stop_la_detiene(ajustes_archivo, monkeypatch):
    monkeypatch.setattr(bot_mod, "INTERVALO_CAPTURA", 0.05)
    cfg = ajustes_archivo(mode="shadow")
    envio = RemitenteSimulado(None)
    bot = build_bot(cfg, text_sender=envio, file_sender=envio, uploader=SubidorSimulado())
    _fijar_reloj(bot)

    async def escenario():
        await bot.start()
        try:
            await bot.receive(msg("f1", "hola"))
            for _ in range(150):  # hasta 3 s; la captura de fondo debe actuar sin que nadie llame a esperar()
                if ColaSombra(cfg).listar_pendientes():
                    break
                await asyncio.sleep(0.02)
        finally:
            await asyncio.wait_for(bot.stop(), timeout=5)

    try:
        correr(escenario)
        assert ColaSombra(cfg).listar_pendientes(), "la captura de fondo llenó la cola de revisión"
        assert envio.textos == []
    finally:
        bot.close()


def test_shadow_no_puede_usar_una_base_en_memoria(ajustes_archivo):
    with pytest.raises(ValueError, match="base en archivo"):
        build_bot(ajustes_archivo(mode="shadow", db_path=":memory:"))


@pytest.mark.parametrize(
    "entorno, faltan",
    [
        ({}, ["CHATBOT_META_APP_SECRET", "CHATBOT_META_ACCESS_TOKEN"]),
        ({"CHATBOT_META_APP_SECRET": "secreto-de-prueba"}, ["CHATBOT_META_ACCESS_TOKEN"]),
        ({"CHATBOT_META_ACCESS_TOKEN": "acceso-de-prueba"}, ["CHATBOT_META_APP_SECRET"]),
    ],
)
def test_live_sin_secreto_o_sin_token_no_arranca_y_no_abre_la_base(ajustes_archivo, entorno_limpio, tmp_path, entorno, faltan):
    for nombre, valor in entorno.items():
        entorno_limpio.setenv(nombre, valor)
    envio = RemitenteSimulado(None)
    with pytest.raises(ValueError, match="CHATBOT_MODE=live no arranca") as error:
        build_bot(ajustes_archivo(mode="live"), text_sender=envio, file_sender=envio, uploader=SubidorSimulado())
    for nombre in faltan:
        assert nombre in str(error.value)
    assert not (tmp_path / "runs" / "chatbot.db").exists(), "falla antes de abrir la base"


def test_live_sin_remitentes_de_meta_no_arranca(ajustes_archivo, entorno_meta):
    with pytest.raises(ValueError, match="remitentes de Meta"):
        build_bot(ajustes_archivo(mode="live"))


def test_live_con_credenciales_y_remitentes_envia_por_el_remitente(ajustes_archivo, entorno_meta):
    envio = RemitenteSimulado(None)
    bot = build_bot(ajustes_archivo(mode="live"), text_sender=envio, file_sender=envio, uploader=SubidorSimulado())
    _fijar_reloj(bot)

    async def escenario():
        await bot.start()
        try:
            await recibir(bot, "l1", "hola")
        finally:
            await bot.stop()

    try:
        correr(escenario)
        assert envio.textos, "en live la respuesta sale por el remitente de Meta"
        assert all(f["status"] == "sent" for f in bot.store.outbox_rows())
    finally:
        bot.close()


def test_simulado_en_live_solo_imprime_lo_que_saldria(ajustes_archivo, capsys):
    """La demo y las pruebas usan simulado=True: remitente simulado, sin credenciales y sin red."""
    bot = build_bot(ajustes_archivo(mode="live"), simulado=True)
    _fijar_reloj(bot)

    async def escenario():
        await bot.start()
        try:
            await recibir(bot, "x1", "hola")
        finally:
            await bot.stop()

    try:
        correr(escenario)
        assert f"bot -> {CHAT}:" in capsys.readouterr().out
    finally:
        bot.close()


@pytest.mark.parametrize("forma", ["variable", "archivo"])
def test_apagado_retiene_el_envio_en_live_y_stop_no_se_cuelga(ajustes_archivo, entorno_meta, tmp_path, forma):
    if forma == "variable":
        entorno_meta.setenv("CHATBOT_APAGADO", "1")
    else:
        (tmp_path / "runs").mkdir(parents=True, exist_ok=True)
        (tmp_path / "runs" / "APAGADO").write_text("", encoding="utf-8")
    envio = RemitenteSimulado(None)
    bot = build_bot(ajustes_archivo(mode="live"), text_sender=envio, file_sender=envio, uploader=SubidorSimulado())
    _fijar_reloj(bot)

    async def escenario():
        await bot.start()
        try:
            await bot.receive(msg("a1", "hola"))
            assert await bot.esperar(["a1"], timeout=1.0) is False, "con el apagado activo el envío espera"
            assert bot.apagado_activo()
        finally:
            await asyncio.wait_for(bot.stop(), timeout=5)

    try:
        correr(escenario)
        assert envio.textos == []
        filas = bot.store.outbox_rows()
        assert filas and all(f["status"] == "pending" for f in filas), "queda pendiente, no fallido"
        assert bot.store.handoff_rows() == [], "el apagado no abre casos de envío fallido"
    finally:
        bot.close()


def test_al_quitar_el_apagado_el_envio_pendiente_sale_tras_reiniciar(ajustes_archivo, entorno_meta):
    entorno_meta.setenv("CHATBOT_APAGADO", "1")
    cfg = ajustes_archivo(mode="live")
    primero = RemitenteSimulado(None)
    bot1 = build_bot(cfg, text_sender=primero, file_sender=primero, uploader=SubidorSimulado())
    _fijar_reloj(bot1)

    async def primera_puesta():
        await bot1.start()
        try:
            await bot1.receive(msg("r1", "hola"))
            await asyncio.sleep(0.3)
        finally:
            await asyncio.wait_for(bot1.stop(), timeout=5)

    correr(primera_puesta)
    bot1.close()
    assert primero.textos == []

    entorno_meta.delenv("CHATBOT_APAGADO")
    segundo = RemitenteSimulado(None)
    bot2 = build_bot(cfg, text_sender=segundo, file_sender=segundo, uploader=SubidorSimulado())
    _fijar_reloj(bot2)

    async def segunda_puesta():
        await bot2.start()
        try:
            assert await bot2.esperar([], timeout=5), "la cola se vacía al quitar el apagado"
        finally:
            await bot2.stop()

    try:
        correr(segunda_puesta)
        assert segundo.textos, "el envío que esperaba sale al quitar el apagado"
        assert all(f["status"] == "sent" for f in bot2.store.outbox_rows())
    finally:
        bot2.close()


def test_el_apagado_bloquea_la_aprobacion_en_shadow_y_la_sugerencia_sigue_pendiente(ajustes_archivo, entorno_meta, tmp_path):
    cfg = ajustes_archivo(mode="shadow")
    envio = RemitenteSimulado(None)
    bot = build_bot(cfg, text_sender=envio, file_sender=envio, uploader=SubidorSimulado())
    _fijar_reloj(bot)

    async def escenario():
        await bot.start()
        try:
            await recibir(bot, "p1", "hola")
        finally:
            await bot.stop()

    correr(escenario)
    bot.close()
    cola = ColaSombra(cfg, text_sender=envio, file_sender=envio, uploader=SubidorSimulado())
    sugerencia = cola.listar_pendientes()[0]
    (tmp_path / "runs" / "APAGADO").write_text("", encoding="utf-8")
    with pytest.raises(ApagadoActivo):
        cola.aprobar(sugerencia.id)
    assert envio.textos == []
    assert cola.ver(sugerencia.id).estado == "pendiente"


def test_live_rechaza_un_curso_aprobado_con_material_de_prueba(ajustes_archivo, entorno_meta):
    entorno_meta.setenv("CHATBOT_META_MATERIALES_DIR", str(RAIZ / "materiales"))
    envio = RemitenteSimulado(None)
    with pytest.raises(ValueError, match="material de PRUEBA"):
        build_bot(
            ajustes_archivo(mode="live", catalog_path=str(CATALOGO_DEMO)),
            text_sender=envio,
            file_sender=envio,
            uploader=SubidorSimulado(),
        )
    # En shadow el material de prueba sí se permite: nada sale.
    bot = build_bot(ajustes_archivo(mode="shadow", catalog_path=str(CATALOGO_DEMO)), text_sender=envio, file_sender=envio, uploader=SubidorSimulado())
    bot.close()


def test_live_acepta_material_real_en_lugar_de_material_de_prueba(ajustes_archivo, entorno_meta, tmp_path: Path):
    materiales = tmp_path / "materiales"
    materiales.mkdir()
    (materiales / "brochure-excel.pdf").write_bytes(b"%PDF-1.4 material real de ejemplo")
    envio = RemitenteSimulado(None)
    bot = build_bot(ajustes_archivo(mode="live"), text_sender=envio, file_sender=envio, uploader=SubidorSimulado())
    try:
        assert bot.settings.mode == "live"
        _fijar_reloj(bot)

        async def escenario():
            await bot.start()
            try:
                await recibir(bot, "m1", "quiero info", titular="Excel básico")
            finally:
                await bot.stop()

        correr(escenario)
        assert [archivo.asset_key for archivo, _ in envio.archivos] == ["brochure-excel"], "sale el brochure real"
        assert any("Excel básico" in texto.body for texto in envio.textos), "sale la ficha del curso"
    finally:
        bot.close()
